"""Unit coverage for the weight sweep orchestration and cross-profile summary."""

from __future__ import annotations

import json
import os
import signal
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from datasheet_agent.adapters.elasticsearch import ElasticsearchError
from datasheet_agent.evaluation.models import (
    AtomicCaseOutcome,
    AtomicRetrievalMetrics,
    RetrievalExperimentConfig,
)
from datasheet_agent.evaluation.runner import (
    AtomicOnlineCaseResult,
    AtomicOnlineEvaluationReport,
    AtomicRerankComparison,
    AtomicStageMetrics,
    CaseFailure,
    EvaluationCandidate,
    OnlineRunConfig,
)
from datasheet_agent.evaluation.weight_sweep import (
    AUTO_PORT_RANGE,
    CANONICAL_PROFILES,
    DEFAULT_BASELINE_LABEL,
    ProfileRunOutcome,
    ServiceProcess,
    TimingEvaluationGateway,
    WeightSweepProfile,
    _build_stage_leaderboard,
    _delta_vs_baseline,
    build_summary,
    expected_service_settings,
    experiment_config_from_probe,
    index_version_from_probe,
    port_is_available,
    probe_service_settings,
    probed_index_settings,
    profile_service_env,
    run,
    run_profile,
    select_free_port,
    verify_alias_readonly,
    verify_service_settings,
    write_sweep_summary,
)
from datasheet_agent.retrieval import RetrievalMode

# ---------------------------------------------------------------------------
# Profile matrix and environment construction.
# ---------------------------------------------------------------------------


def test_canonical_profile_matrix_matches_the_experiment_plan() -> None:
    by_label = {profile.label: profile for profile in CANONICAL_PROFILES}

    assert list(by_label) == [
        "bm25-only",
        "hybrid-50-50",
        "hybrid-70-30",
        "hybrid-80-20",
        "hybrid-90-10",
    ]
    assert by_label["bm25-only"].modes == (RetrievalMode.BM25,)
    for label, (bm25_weight, vector_weight) in {
        "hybrid-50-50": (1.0, 1.0),
        "hybrid-70-30": (7.0, 3.0),
        "hybrid-80-20": (8.0, 2.0),
        "hybrid-90-10": (9.0, 1.0),
    }.items():
        assert by_label[label].modes == (RetrievalMode.HYBRID,)
        assert by_label[label].requested_bm25_weight == bm25_weight
        assert by_label[label].requested_vector_weight == vector_weight
    # The baseline must exist in the canonical matrix.
    assert DEFAULT_BASELINE_LABEL in by_label


def test_profile_env_pins_weights_port_and_frozen_parameters() -> None:
    profile = next(item for item in CANONICAL_PROFILES if item.label == "hybrid-70-30")

    env = profile_service_env(profile, port=8011, base_env={"PATH": "/bin", "USER": "u"})

    assert env["PATH"] == "/bin"
    assert env["USER"] == "u"
    assert env["DATASHEET_PORT"] == "8011"
    assert env["DATASHEET_RETRIEVAL_BM25_RRF_WEIGHT"] == "7.0"
    assert env["DATASHEET_RETRIEVAL_VECTOR_RRF_WEIGHT"] == "3.0"
    assert env["DATASHEET_ENVIRONMENT"] == "production"
    assert env["DATASHEET_RETRIEVAL_BM25_TOP_K"] == "50"
    assert env["DATASHEET_RETRIEVAL_VECTOR_TOP_K"] == "50"
    assert env["DATASHEET_RETRIEVAL_NUM_CANDIDATES"] == "300"
    assert env["DATASHEET_RETRIEVAL_RRF_WINDOW"] == "60"
    assert env["DATASHEET_RETRIEVAL_RRF_RANK_CONSTANT"] == "60"
    assert env["DATASHEET_RERANK_TOP_N"] == "50"
    assert env["DATASHEET_RERANK_RAW_RANK_WEIGHT"] == "0.4"


def test_expected_settings_and_env_stay_consistent() -> None:
    """Every frozen setting must map onto an env var actually set for the child."""

    for profile in CANONICAL_PROFILES:
        env = profile_service_env(profile, port=8020, base_env={})
        expected = expected_service_settings(profile, port=8020)
        for name, value in expected.items():
            assert env[f"DATASHEET_{name.upper()}"] == str(value), (profile.label, name)


def test_verify_service_settings_reports_field_level_mismatches() -> None:
    profile = next(item for item in CANONICAL_PROFILES if item.label == "hybrid-70-30")
    good = expected_service_settings(profile, port=8011)
    verify_service_settings(good, good)

    bad = {**good, "retrieval_bm25_rrf_weight": 1.0, "rerank_top_n": 10}
    with pytest.raises(ValueError) as excinfo:
        verify_service_settings(bad, good)
    message = str(excinfo.value)
    assert "retrieval_bm25_rrf_weight: expected 7.0, service resolved 1.0" in message
    assert "rerank_top_n: expected 50, service resolved 10" in message


TEST_INDEX_NAME = "datasheet-agent-chunks-test"
TEST_INDEX_ALIAS = "datasheet-agent-chunks-test-current"


def _probed_with_index(probed: dict[str, object]) -> dict[str, object]:
    """Add the index identity a real probe reads from the service settings."""

    return {
        **probed,
        "elasticsearch_index_name": TEST_INDEX_NAME,
        "elasticsearch_index_alias": TEST_INDEX_ALIAS,
    }


def test_experiment_config_from_probe_applies_weights_for_hybrid() -> None:
    profile = next(item for item in CANONICAL_PROFILES if item.label == "hybrid-70-30")
    probed = _probed_with_index(expected_service_settings(profile, port=8011))

    experiment = experiment_config_from_probe(profile, probed)

    assert experiment.label == "hybrid-70-30"
    assert experiment.weights_status == "applied"
    assert experiment.requested_bm25_rrf_weight == pytest.approx(7.0)
    assert experiment.requested_vector_rrf_weight == pytest.approx(3.0)
    assert experiment.effective_bm25_rrf_weight == pytest.approx(1.4)
    assert experiment.effective_vector_rrf_weight == pytest.approx(0.6)
    assert experiment.rerank_raw_rank_weight == pytest.approx(0.40)
    assert experiment.elasticsearch_index_name == "datasheet-agent-chunks-test"
    assert experiment.elasticsearch_index_alias == "datasheet-agent-chunks-test-current"


def test_experiment_config_from_probe_marks_single_channel_ignored() -> None:
    profile = next(item for item in CANONICAL_PROFILES if item.label == "bm25-only")
    probed = _probed_with_index(expected_service_settings(profile, port=8011))

    experiment = experiment_config_from_probe(profile, probed)

    assert experiment.weights_status == "ignored_single_channel"
    assert experiment.requested_bm25_rrf_weight == pytest.approx(1.0)
    assert experiment.effective_bm25_rrf_weight is None
    assert experiment.effective_vector_rrf_weight is None
    # bm25-only records the physical index identity exactly like hybrid runs.
    assert experiment.elasticsearch_index_name == "datasheet-agent-chunks-test"
    assert experiment.elasticsearch_index_alias == "datasheet-agent-chunks-test-current"


def test_probed_index_settings_rejects_unusable_values() -> None:
    good = {"elasticsearch_index_name": "idx", "elasticsearch_index_alias": "alias"}
    assert probed_index_settings(good) == ("idx", "alias")

    for bad in (
        {},
        {"elasticsearch_index_name": "idx"},  # alias missing
        {"elasticsearch_index_name": "idx", "elasticsearch_index_alias": ""},
        {"elasticsearch_index_name": "  ", "elasticsearch_index_alias": "alias"},
        {"elasticsearch_index_name": 7, "elasticsearch_index_alias": "alias"},
        {"elasticsearch_index_name": None, "elasticsearch_index_alias": "alias"},
    ):
        with pytest.raises(ValueError, match="elasticsearch_index"):
            probed_index_settings(bad)


def test_index_version_from_probe_joins_name_and_alias() -> None:
    probed = _probed_with_index({})

    assert index_version_from_probe(probed) == (f"{TEST_INDEX_NAME}@{TEST_INDEX_ALIAS}")

    with pytest.raises(ValueError, match="unusable"):
        index_version_from_probe({"elasticsearch_index_name": "", "elasticsearch_index_alias": "a"})


def test_probe_resolves_settings_from_child_env() -> None:
    """End-to-end env naming check: the child env resolves to the profile."""

    profile = next(item for item in CANONICAL_PROFILES if item.label == "hybrid-80-20")
    env = profile_service_env(profile, port=8019, base_env=dict(os.environ))

    probed = probe_service_settings(env, cwd=Path.cwd())

    verify_service_settings(probed, expected_service_settings(profile, port=8019))
    assert probed["retrieval_bm25_rrf_weight"] == pytest.approx(8.0)
    assert probed["retrieval_vector_rrf_weight"] == pytest.approx(2.0)
    # The probe also reads back the physical index identity the service would
    # use; the sweep refuses to run against an unusable (missing/blank) value.
    index_name, index_alias = probed_index_settings(probed)
    assert index_name
    assert index_alias
    assert index_version_from_probe(probed) == f"{index_name}@{index_alias}"


# ---------------------------------------------------------------------------
# Service process lifecycle and gateway instrumentation.
# ---------------------------------------------------------------------------


def test_service_process_stop_is_graceful_and_idempotent(tmp_path: Path) -> None:
    process = ServiceProcess(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        env=dict(os.environ),
        cwd=Path.cwd(),
        log_path=tmp_path / "sleep.log",
        stop_timeout_seconds=10.0,
    )
    process.start()
    assert process.is_running()

    code = process.stop()

    assert code is not None
    assert not process.is_running()
    assert process.stop() is None
    assert (tmp_path / "sleep.log").exists()


def test_service_process_escalates_to_kill_when_sigterm_ignored(tmp_path: Path) -> None:
    process = ServiceProcess(
        [
            sys.executable,
            "-c",
            "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(30)",
        ],
        env=dict(os.environ),
        cwd=Path.cwd(),
        log_path=tmp_path / "stubborn.log",
        stop_timeout_seconds=1.0,
    )
    process.start()
    time.sleep(0.5)

    code = process.stop()

    assert code == -signal.SIGKILL


class FakeSearchGateway(TimingEvaluationGateway):
    """Gateway that short-circuits HTTP and returns a fixed candidate list."""

    async def retrieve(
        self,
        *,
        document_id: str,
        question: str,
        mode: RetrievalMode,
        limit: int,
    ) -> list[EvaluationCandidate]:
        del question, limit
        results = [
            EvaluationCandidate(chunk_id="own", document_id=document_id, score=0.9),
            EvaluationCandidate(chunk_id="foreign", document_id="legacy:other", score=0.1),
        ]
        self._record(mode.value, 1.0)
        self._count_isolation(document_id, results)
        return results

    async def rerank(
        self,
        *,
        document_id: str,
        question: str,
        mode: RetrievalMode,
        candidates: list[EvaluationCandidate],
        limit: int,
    ) -> list[EvaluationCandidate]:
        del question, limit
        results = list(candidates)
        self._record(f"{mode.value}+rerank", 2.0)
        self._count_isolation(document_id, results)
        return results


async def test_timing_gateway_records_latency_and_isolation() -> None:
    gateway = FakeSearchGateway("http://127.0.0.1:9")

    await gateway.retrieve(
        document_id="legacy:manual-a", question="q", mode=RetrievalMode.HYBRID, limit=50
    )
    await gateway.rerank(
        document_id="legacy:manual-a",
        question="q",
        mode=RetrievalMode.HYBRID,
        candidates=[],
        limit=50,
    )
    await gateway.aclose()

    summary = gateway.latency_summary()
    assert summary["hybrid"]["count"] == 1.0
    assert summary["hybrid"]["p50_ms"] >= 0.0
    assert summary["hybrid+rerank"]["count"] == 1.0
    # Only the raw stage returned candidates: 2 total, 1 from another document.
    assert gateway.isolation_rate() == pytest.approx(0.5)


def test_isolation_rate_is_one_without_candidates() -> None:
    gateway = TimingEvaluationGateway("http://127.0.0.1:9")
    assert gateway.isolation_rate() == 1.0


# ---------------------------------------------------------------------------
# Synthetic cross-profile fixtures for summary and leaderboard tests.
# ---------------------------------------------------------------------------


def _metrics(
    *,
    evaluated: int = 3,
    eh10: float = 0.9,
    rs10: float = 0.8,
    ndcg: float = 0.7,
    mrr: float = 0.8,
) -> AtomicRetrievalMetrics:
    return AtomicRetrievalMetrics(
        evaluated_requirements=evaluated,
        evidence_hit_at_5=eh10 - 0.05,
        evidence_hit_at_10=eh10,
        evidence_hit_at_20=eh10,
        requirement_success_at_5=rs10 - 0.1,
        requirement_success_at_10=rs10,
        requirement_success_at_20=rs10,
        chunk_recall_at_5=eh10,
        chunk_recall_at_10=eh10,
        chunk_recall_at_20=eh10,
        mrr=mrr,
        ndcg_at_10=ndcg,
    )


def _experiment_for(profile: WeightSweepProfile) -> RetrievalExperimentConfig:
    return experiment_config_from_probe(
        profile, _probed_with_index(expected_service_settings(profile, port=8011))
    )


def _outcome(
    case_id: str,
    stage: str,
    *,
    rank: int | None = 1,
    eh10: float = 1.0,
    rs10: float = 1.0,
) -> AtomicCaseOutcome:
    return AtomicCaseOutcome(
        case_id=case_id,
        stage=stage,
        evidence_hit_at_10=eh10,
        requirement_success_at_10=rs10,
        first_relevant_rank=rank,
    )


def _pair_classifications(
    raw_outcomes: list[AtomicCaseOutcome], rerank_outcomes: list[AtomicCaseOutcome]
) -> list[tuple[AtomicCaseOutcome, str]]:
    rerank_by_case = {outcome.case_id: outcome for outcome in rerank_outcomes}
    pairs: list[tuple[AtomicCaseOutcome, str]] = []
    for raw_outcome in raw_outcomes:
        rerank_outcome = rerank_by_case.get(raw_outcome.case_id, raw_outcome)
        if rerank_outcome.requirement_success_at_10 > raw_outcome.requirement_success_at_10:
            classification: str = "improved"
        elif rerank_outcome.requirement_success_at_10 < raw_outcome.requirement_success_at_10:
            classification = "regressed"
        else:
            classification = "unchanged"
        pairs.append((raw_outcome, classification))
    return pairs


def _atomic_report(
    profile: WeightSweepProfile,
    *,
    raw: AtomicRetrievalMetrics,
    rerank: AtomicRetrievalMetrics,
    raw_outcomes: list[AtomicCaseOutcome],
    rerank_outcomes: list[AtomicCaseOutcome],
    failures: int = 0,
) -> AtomicOnlineEvaluationReport:
    mode = profile.modes[0].value
    cases = [
        AtomicOnlineCaseResult(
            id=outcome.case_id,
            document_id="legacy:manual-a",
            query="q?",
            ranked_candidates={},
            failure=(
                CaseFailure(
                    stage=mode,
                    input={"document_id": "legacy:manual-a"},
                    candidates=[],
                    error="RuntimeError: offline",
                )
                if index < failures
                else None
            ),
        )
        for index, outcome in enumerate(raw_outcomes)
    ]
    rerank_by_case = {outcome.case_id: outcome for outcome in rerank_outcomes}
    comparisons = [
        AtomicRerankComparison(
            case_id=raw_outcome.case_id,
            mode=mode,
            classification=classification,
            raw=raw_outcome,
            rerank=rerank_by_case.get(raw_outcome.case_id, raw_outcome),
        )
        for raw_outcome, classification in _pair_classifications(raw_outcomes, rerank_outcomes)
    ]
    return AtomicOnlineEvaluationReport(
        generated_at=datetime.now(UTC),
        config=OnlineRunConfig(
            modes=list(profile.modes),
            rerank=True,
            candidate_limit=50,
            concurrency=1,
            experiment=_experiment_for(profile),
        ),
        source_versions={"index_version": "test"},
        mode_metrics=[
            AtomicStageMetrics(stage=mode, overall=raw),
            AtomicStageMetrics(stage=f"{mode}+rerank", overall=rerank),
        ],
        cases=cases,
        outcomes=[*raw_outcomes, *rerank_outcomes],
        comparisons=comparisons,
    )


def _profile_outcome(
    label: str,
    *,
    raw: AtomicRetrievalMetrics | None = None,
    rerank: AtomicRetrievalMetrics | None = None,
    raw_outcomes: list[AtomicCaseOutcome] | None = None,
    rerank_outcomes: list[AtomicCaseOutcome] | None = None,
    failures: int = 0,
    isolation: float = 1.0,
    tmp_path: Path | None = None,
) -> ProfileRunOutcome:
    profile = next(item for item in CANONICAL_PROFILES if item.label == label)
    mode = profile.modes[0].value
    cases = raw_outcomes or [
        _outcome("1:a", mode),
        _outcome("2:b", mode, rank=2, eh10=0.5, rs10=0.0),
        _outcome("3:c", mode),
    ]
    rerank_cases = rerank_outcomes or [
        _outcome("1:a", f"{mode}+rerank"),
        _outcome("2:b", f"{mode}+rerank", rank=1, eh10=1.0, rs10=1.0),
        _outcome("3:c", f"{mode}+rerank"),
    ]
    report = _atomic_report(
        profile,
        raw=raw or _metrics(),
        rerank=rerank or _metrics(),
        raw_outcomes=cases,
        rerank_outcomes=rerank_cases,
        failures=failures,
    )
    root = tmp_path or Path(".")
    return ProfileRunOutcome(
        profile=profile,
        port=8011,
        report=report,
        report_json=root / f"{label}.json",
        report_markdown=root / f"{label}.md",
        service_log=root / "logs" / f"{label}.log",
        latency_summary={
            mode: {"count": 3.0, "p50_ms": 100.0, "p95_ms": 200.0},
            f"{mode}+rerank": {"count": 3.0, "p50_ms": 300.0, "p95_ms": 400.0},
        },
        isolation_rate=isolation,
        service_wall_seconds=60.0,
        evaluation_wall_seconds=30.0,
    )


def _three_profiles(tmp_path: Path) -> list[ProfileRunOutcome]:
    baseline = _profile_outcome("hybrid-50-50", tmp_path=tmp_path)
    better = _profile_outcome(
        "hybrid-70-30",
        raw=_metrics(rs10=0.9, eh10=0.95),
        rerank=_metrics(rs10=0.9, eh10=0.95),
        tmp_path=tmp_path,
    )
    bm25 = _profile_outcome(
        "bm25-only",
        raw=_metrics(rs10=0.5, eh10=0.6),
        rerank=_metrics(rs10=0.5, eh10=0.6),
        tmp_path=tmp_path,
    )
    return [baseline, better, bm25]


# ---------------------------------------------------------------------------
# Leaderboard guards and leader selection.
# ---------------------------------------------------------------------------


def test_leaderboard_prefers_strictly_better_profile(tmp_path: Path) -> None:
    baseline, better, bm25 = _three_profiles(tmp_path)

    for stage in ("raw", "rerank"):
        leaderboard = _build_stage_leaderboard(
            [baseline, better, bm25], stage=stage, baseline_label=baseline.profile.label
        )
        assert leaderboard.leader_label == "hybrid-70-30"
        ranks = {row.label: row.rank for row in leaderboard.rows}
        assert ranks["hybrid-70-30"] == 1
        assert ranks["hybrid-50-50"] == 2
        # bm25-only is below the baseline on EH@10/RS@10 → disqualified.
        bm25_row = next(row for row in leaderboard.rows if row.label == "bm25-only")
        assert not bm25_row.qualified
        assert any("Evidence hit@10" in reason for reason in bm25_row.disqualifications)


def test_leaderboard_baseline_wins_exact_ties(tmp_path: Path) -> None:
    baseline = _profile_outcome("hybrid-50-50", tmp_path=tmp_path)
    tied = _profile_outcome("hybrid-70-30", tmp_path=tmp_path)

    # The non-baseline profile sorts first on the stable key; the tie rule must
    # still hand the leadership back to the baseline.
    leaderboard = _build_stage_leaderboard(
        [tied, baseline], stage="raw", baseline_label="hybrid-50-50"
    )

    assert leaderboard.leader_label == "hybrid-50-50"
    assert any("tied" in note for note in leaderboard.leader_notes)


def test_leaderboard_disqualifies_new_requirement_failures(tmp_path: Path) -> None:
    baseline = _profile_outcome("hybrid-50-50", tmp_path=tmp_path)
    # Same aggregate metrics, but case 3:c succeeded at baseline and fails now.
    drifted = _profile_outcome(
        "hybrid-70-30",
        raw_outcomes=[
            _outcome("1:a", "hybrid"),
            _outcome("2:b", "hybrid", rank=2, eh10=0.5, rs10=0.0),
            _outcome("3:c", "hybrid", rank=None, eh10=0.0, rs10=0.0),
        ],
        rerank_outcomes=[
            _outcome("1:a", "hybrid+rerank"),
            _outcome("2:b", "hybrid+rerank", rank=1, eh10=1.0, rs10=1.0),
            _outcome("3:c", "hybrid+rerank"),
        ],
        tmp_path=tmp_path,
    )

    leaderboard = _build_stage_leaderboard(
        [baseline, drifted], stage="raw", baseline_label="hybrid-50-50"
    )
    drifted_row = next(row for row in leaderboard.rows if row.label == "hybrid-70-30")

    assert not drifted_row.qualified
    assert drifted_row.new_requirement_failures_vs_baseline == 1
    assert any("new requirement failure" in reason for reason in drifted_row.disqualifications)
    assert leaderboard.leader_label == "hybrid-50-50"


def test_leaderboard_disqualifies_failures_and_isolation_breaks(tmp_path: Path) -> None:
    baseline = _profile_outcome("hybrid-50-50", tmp_path=tmp_path)
    failing = _profile_outcome("hybrid-70-30", failures=1, isolation=0.98, tmp_path=tmp_path)

    leaderboard = _build_stage_leaderboard(
        [baseline, failing], stage="rerank", baseline_label="hybrid-50-50"
    )
    row = next(row for row in leaderboard.rows if row.label == "hybrid-70-30")

    assert not row.qualified
    assert any("failures=1" in reason for reason in row.disqualifications)
    assert any("document isolation" in reason for reason in row.disqualifications)


# ---------------------------------------------------------------------------
# Deltas vs baseline and full summary.
# ---------------------------------------------------------------------------


def test_delta_vs_baseline_classifies_per_case_changes(tmp_path: Path) -> None:
    baseline = _profile_outcome("hybrid-50-50", tmp_path=tmp_path)
    candidate = _profile_outcome(
        "hybrid-90-10",
        raw_outcomes=[
            # rank 1 → 4: regressed.
            _outcome("1:a", "hybrid", rank=4, eh10=1.0, rs10=1.0),
            # rank 2 → 1 and success 0 → 1: improved.
            _outcome("2:b", "hybrid", rank=1, eh10=1.0, rs10=1.0),
            # success 1 → 0: new requirement failure + regressed.
            _outcome("3:c", "hybrid", rank=None, eh10=0.0, rs10=0.0),
        ],
        rerank_outcomes=[
            _outcome("1:a", "hybrid+rerank"),
            _outcome("2:b", "hybrid+rerank"),
            _outcome("3:c", "hybrid+rerank"),
        ],
        tmp_path=tmp_path,
    )

    delta = _delta_vs_baseline(candidate, baseline, stage="raw")

    assert delta.label == "hybrid-90-10"
    assert delta.improved == 1
    assert delta.regressed == 2
    assert delta.new_requirement_failures == ["3:c"]
    by_case = {case.case_id: case for case in delta.cases}
    assert by_case["1:a"].classification == "regressed"
    assert by_case["1:a"].baseline_first_relevant_rank == 1
    assert by_case["1:a"].candidate_first_relevant_rank == 4
    assert by_case["2:b"].classification == "improved"


def test_build_summary_and_write_outputs(tmp_path: Path) -> None:
    outcomes = _three_profiles(tmp_path)

    summary = build_summary(outcomes, baseline_label="hybrid-50-50")

    assert summary.split == "tuning"
    assert [profile.label for profile in summary.profiles] == [
        "hybrid-50-50",
        "hybrid-70-30",
        "bm25-only",
    ]
    assert [leaderboard.stage for leaderboard in summary.leaderboards] == ["raw", "rerank"]
    raw_leader = next(lb for lb in summary.leaderboards if lb.stage == "raw")
    rerank_leader = next(lb for lb in summary.leaderboards if lb.stage == "rerank")
    assert raw_leader.leader_label == "hybrid-70-30"
    assert rerank_leader.leader_label == "hybrid-70-30"
    # Deltas cover every non-baseline profile (incl. pure BM25) on both stages.
    assert {(delta.label, delta.stage) for delta in summary.deltas_vs_baseline} == {
        ("hybrid-70-30", "raw"),
        ("hybrid-70-30", "rerank"),
        ("bm25-only", "raw"),
        ("bm25-only", "rerank"),
    }
    # Rerank effect exists for every profile, baseline included; the default
    # synthetic fixtures improve exactly the "2:b" case under rerank.
    assert {effect.label for effect in summary.rerank_effect} == {
        "hybrid-50-50",
        "hybrid-70-30",
        "bm25-only",
    }
    assert all(
        (effect.improved, effect.regressed, effect.unchanged) == (1, 0, 2)
        for effect in summary.rerank_effect
    )
    baseline_profile = summary.profiles[0]
    assert baseline_profile.weights_status == "applied"
    assert baseline_profile.effective_bm25_rrf_weight == pytest.approx(1.0)
    bm25_profile = summary.profiles[2]
    assert bm25_profile.weights_status == "ignored_single_channel"
    assert bm25_profile.effective_bm25_rrf_weight is None
    # Every profile carries the shared index identity, and the summary pins it
    # once at the top level as the sweep's single source configuration.
    assert summary.elasticsearch_index_name == TEST_INDEX_NAME
    assert summary.elasticsearch_index_alias == TEST_INDEX_ALIAS
    assert all(
        profile.elasticsearch_index_name == TEST_INDEX_NAME
        and profile.elasticsearch_index_alias == TEST_INDEX_ALIAS
        for profile in summary.profiles
    )

    write_sweep_summary(summary, tmp_path / "summary.json", tmp_path / "summary.md")
    payload = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    assert payload["baseline_label"] == "hybrid-50-50"
    assert len(payload["leaderboards"]) == 2
    assert payload["elasticsearch_index_name"] == TEST_INDEX_NAME
    assert payload["elasticsearch_index_alias"] == TEST_INDEX_ALIAS
    assert all(
        profile["elasticsearch_index_name"] == TEST_INDEX_NAME
        and profile["elasticsearch_index_alias"] == TEST_INDEX_ALIAS
        for profile in payload["profiles"]
    )
    markdown = (tmp_path / "summary.md").read_text(encoding="utf-8")
    for section in (
        "## Profiles",
        "## Leaderboards",
        "### raw leaderboard (baseline: hybrid-50-50)",
        "### rerank leaderboard (baseline: hybrid-50-50)",
        "## Rerank effect per profile",
        "## Per-case deltas vs baseline",
        "bm25-only — raw vs baseline",
    ):
        assert section in markdown
    assert "raw leader: hybrid-70-30" in markdown
    assert "rerank leader: hybrid-70-30" in markdown
    assert f"Elasticsearch index: {TEST_INDEX_NAME} (alias: {TEST_INDEX_ALIAS})" in markdown
    assert f"{TEST_INDEX_NAME}@{TEST_INDEX_ALIAS}" in markdown


def test_build_summary_rejects_mixed_index_identities(tmp_path: Path) -> None:
    """Profiles evaluated against different indexes must never be summarized together."""

    outcomes = _three_profiles(tmp_path)
    drifted = outcomes[1].report.config.experiment
    assert drifted is not None
    outcomes[1].report.config.experiment = drifted.model_copy(
        update={"elasticsearch_index_name": "datasheet-agent-chunks-other"}
    )

    with pytest.raises(ValueError, match="same Elasticsearch index/alias"):
        build_summary(outcomes, baseline_label="hybrid-50-50")


def test_build_summary_rejects_missing_experiment_snapshot(tmp_path: Path) -> None:
    outcomes = _three_profiles(tmp_path)
    outcomes[0].report.config.experiment = None

    with pytest.raises(ValueError, match="no experiment snapshot"):
        build_summary(outcomes, baseline_label="hybrid-50-50")


def test_build_summary_requires_baseline(tmp_path: Path) -> None:
    outcomes = [_profile_outcome("bm25-only", tmp_path=tmp_path)]
    with pytest.raises(ValueError, match="baseline"):
        build_summary(outcomes, baseline_label="hybrid-50-50")


# ---------------------------------------------------------------------------
# Port selection and CLI guards.
# ---------------------------------------------------------------------------


def test_port_availability_detection() -> None:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        busy_port = server.getsockname()[1]
        assert not port_is_available("127.0.0.1", busy_port)
    assert port_is_available("127.0.0.1", busy_port)


def test_select_free_port_scans_the_dedicated_range() -> None:
    port = select_free_port("127.0.0.1")
    assert port in AUTO_PORT_RANGE


def test_run_rejects_unknown_profile_labels() -> None:
    with pytest.raises(SystemExit, match="unknown profile label"):
        run(["--profiles", "hybrid-50-50,nope"])


def test_run_requires_baseline_in_selected_profiles() -> None:
    with pytest.raises(SystemExit, match="baseline profile"):
        run(["--profiles", "bm25-only"])


def test_run_has_no_split_option_and_never_runs_test() -> None:
    with pytest.raises(SystemExit):  # argparse rejects the unknown --split flag.
        run(["--split", "test"])


def test_run_has_no_index_version_option() -> None:
    """index_version must come from the probe, never from a hand-typed flag."""

    with pytest.raises(SystemExit):  # argparse rejects the unknown flag.
        run(["--index-version", "hand-typed-v2"])


def _isolate_cli_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the CLI guards from touching datasets or external dependencies."""

    import datasheet_agent.evaluation.weight_sweep as weight_sweep

    monkeypatch.setattr(weight_sweep, "load_golden_dataset", lambda path: object())
    monkeypatch.setattr(weight_sweep, "load_atomic_dataset", lambda path: object())
    monkeypatch.setattr(weight_sweep, "load_evidence_map", lambda path: object())
    monkeypatch.setattr(weight_sweep, "validate_atomic_dataset", lambda *a, **k: None)
    monkeypatch.setattr(weight_sweep, "validate_atomic_artifacts", lambda *a, **k: None)

    async def fake_preflight() -> None:
        return None

    monkeypatch.setattr(weight_sweep, "_preflight_external_dependencies", fake_preflight)
    monkeypatch.setattr(
        weight_sweep, "run_profile", lambda *a, **k: pytest.fail("run_profile must not run")
    )


def test_run_fails_clearly_when_dedicated_port_is_busy(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import datasheet_agent.evaluation.weight_sweep as weight_sweep

    _isolate_cli_from_environment(monkeypatch)
    monkeypatch.setattr(weight_sweep, "port_is_available", lambda host, port: False)

    with pytest.raises(SystemExit, match="port 8011.*already in use"):
        run(["--port", "8011"])


def test_run_auto_port_scans_range_and_passes_one_port_to_all_profiles(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import datasheet_agent.evaluation.weight_sweep as weight_sweep

    _isolate_cli_from_environment(monkeypatch)
    availability = {8011: False, 8012: True}
    monkeypatch.setattr(
        weight_sweep, "port_is_available", lambda host, port: availability.get(port, True)
    )
    recorded: list[tuple[str, int]] = []

    def fake_run_profile(profile, *, port, **kwargs):
        del kwargs
        recorded.append((profile.label, port))
        return SimpleNamespace()

    fake_summary = SimpleNamespace(
        leaderboards=[
            SimpleNamespace(stage="raw", leader_label="hybrid-50-50"),
            SimpleNamespace(stage="rerank", leader_label="hybrid-50-50"),
        ]
    )
    written: list[Path] = []
    monkeypatch.setattr(weight_sweep, "run_profile", fake_run_profile)
    monkeypatch.setattr(weight_sweep, "build_summary", lambda *a, **k: fake_summary)
    monkeypatch.setattr(
        weight_sweep,
        "write_sweep_summary",
        lambda summary, json_path, markdown_path: written.extend([json_path, markdown_path]),
    )

    run(["--auto-port", "--output-dir", str(tmp_path)])

    # 8011 is busy → 8012 is chosen, and every profile reuses that one port.
    assert [label for label, _ in recorded] == [
        "bm25-only",
        "hybrid-50-50",
        "hybrid-70-30",
        "hybrid-80-20",
        "hybrid-90-10",
    ]
    assert {port for _, port in recorded} == {8012}
    assert written == [tmp_path / "summary.json", tmp_path / "summary.md"]


# ---------------------------------------------------------------------------
# Read-only Elasticsearch alias preflight and post-run seal.
# ---------------------------------------------------------------------------


async def test_verify_alias_readonly_ok_when_aliased_and_unique() -> None:
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json={"datasheet-agent-chunks-v2": {"aliases": {"current": {}}}},
        )
    )
    await verify_alias_readonly(
        "current",
        "datasheet-agent-chunks-v2",
        base_url="http://es.example:9200",
        transport=transport,
    )


async def test_verify_alias_readonly_fails_on_404() -> None:
    transport = httpx.MockTransport(
        lambda request: httpx.Response(404, json={"error": {"reason": "missing"}})
    )
    with pytest.raises(ElasticsearchError, match="does not exist"):
        await verify_alias_readonly(
            "current",
            "datasheet-agent-chunks-v2",
            base_url="http://es.example:9200",
            transport=transport,
        )


async def test_verify_alias_readonly_fails_on_wrong_index() -> None:
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json={"other-index": {"aliases": {"current": {}}}})
    )
    with pytest.raises(ElasticsearchError, match="is bound to"):
        await verify_alias_readonly(
            "current",
            "datasheet-agent-chunks-v2",
            base_url="http://es.example:9200",
            transport=transport,
        )


async def test_verify_alias_readonly_fails_on_multiple_indices() -> None:
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json={
                "datasheet-agent-chunks-v2": {"aliases": {"current": {}}},
                "datasheet-agent-chunks-v1": {"aliases": {"current": {}}},
            },
        )
    )
    with pytest.raises(ElasticsearchError, match="is bound to"):
        await verify_alias_readonly(
            "current",
            "datasheet-agent-chunks-v2",
            base_url="http://es.example:9200",
            transport=transport,
        )


async def test_verify_alias_readonly_fails_on_http_error() -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(500, text="server error"))
    with pytest.raises(ElasticsearchError, match="HTTP 500"):
        await verify_alias_readonly(
            "current",
            "datasheet-agent-chunks-v2",
            base_url="http://es.example:9200",
            transport=transport,
        )


async def test_verify_alias_readonly_fails_on_invalid_json() -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text="not-json"))
    with pytest.raises(ElasticsearchError, match="invalid JSON"):
        await verify_alias_readonly(
            "current",
            "datasheet-agent-chunks-v2",
            base_url="http://es.example:9200",
            transport=transport,
        )


async def test_verify_alias_readonly_fails_on_network_error() -> None:
    def raise_connection(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    transport = httpx.MockTransport(raise_connection)
    with pytest.raises(ElasticsearchError, match="network error"):
        await verify_alias_readonly(
            "current",
            "datasheet-agent-chunks-v2",
            base_url="http://es.example:9200",
            transport=transport,
        )


async def test_verify_alias_readonly_error_hides_url_and_credentials() -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(500, text="boom"))
    with pytest.raises(ElasticsearchError) as excinfo:
        await verify_alias_readonly(
            "current",
            "datasheet-agent-chunks-v2",
            base_url="http://secret-host:9200",
            username="robot",
            password="hunter2",
            transport=transport,
        )
    message = str(excinfo.value)
    assert "current" in message
    assert "datasheet-agent-chunks-v2" in message
    assert "secret-host" not in message
    assert "hunter2" not in message
    assert "robot" not in message


def test_run_profile_preflight_failure_never_constructs_service(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import datasheet_agent.evaluation.weight_sweep as weight_sweep

    profile = next(item for item in CANONICAL_PROFILES if item.label == "hybrid-50-50")
    probed = _probed_with_index(expected_service_settings(profile, port=8011))
    monkeypatch.setattr(weight_sweep, "probe_service_settings", lambda env, *, cwd: probed)
    monkeypatch.setattr(weight_sweep, "verify_service_settings", lambda probed, expected: None)
    monkeypatch.setattr(weight_sweep, "load_atomic_dataset", lambda path: object())
    monkeypatch.setattr(weight_sweep, "load_evidence_map", lambda path: object())

    def _failing_preflight(_probed):
        raise ElasticsearchError("alias preflight failed")

    monkeypatch.setattr(weight_sweep, "_verify_alias_readonly", _failing_preflight)

    class _GuardServiceProcess:
        def __init__(self, *args, **kwargs):  # pragma: no cover - must not be used
            del args, kwargs
            pytest.fail("ServiceProcess must not be constructed when the alias preflight fails")

    monkeypatch.setattr(weight_sweep, "ServiceProcess", _GuardServiceProcess)

    with pytest.raises(ElasticsearchError, match="alias preflight failed"):
        run_profile(
            profile,
            port=8011,
            output_dir=tmp_path,
            atomic_path=tmp_path / "atomic.yaml",
            evidence_map_path=tmp_path / "evidence.yaml",
            base_env={},
            cwd=tmp_path,
        )
