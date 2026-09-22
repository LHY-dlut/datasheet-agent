"""Repeatable BM25/vector RRF-weight × reranker joint ablation sweep.

Canonical entry point::

    uv run datasheet-agent-weight-sweep

For every profile the sweep:

1. builds the child-service environment from one frozen parameter block
   (weights, top_k, num_candidates, RRF window/rank constant, rerank settings);
2. resolves ``Settings`` in an identical subprocess (same env + same ``.env``)
   and aborts unless the resolved values match the profile — so the values in
   the final reports are read back from the actual service environment rather
   than retyped by hand. The probe also reads back the service's actual
   ``elasticsearch_index_name``/``alias``: both must be non-empty, they are
   recorded in every report's experiment audit block, and the evaluator's
   ``index_version`` is derived from them (``<index_name>@<index_alias>``),
   never typed by hand;
3. starts an isolated ``datasheet-agent`` service on a dedicated port
   (default 8011; the operator's own instance is never touched);
4. runs the existing atomic online evaluator in-process, which already keeps
   both the raw and the +rerank stage per mode in one report;
5. writes the per-profile JSON/Markdown report, then stops the service
   gracefully (SIGTERM, escalating to SIGKILL) in a ``finally`` block.

The cross-profile summary additionally refuses to be built unless every
profile was evaluated against the same Elasticsearch index/alias.

Before each profile's temporary service starts (and again after it exits) the
sweep runs a read-only ``GET /_alias/<alias>`` probe asserting the alias already
and uniquely points at the probed index.  Starting a service would otherwise
run ``ElasticsearchChunkStore.initialize -> _ensure_alias`` and switch the
alias; any configuration that would require switching the alias is refused.

The sweep never edits ``.env``, never reindexes, never switches the ES alias,
never calls ``/v1/ask``, and structurally cannot run the test split (the split
is fixed to ``tuning`` and not exposed as an option).
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import math
import os
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import Field

from datasheet_agent.adapters.elasticsearch import ElasticsearchError
from datasheet_agent.adapters.health import HealthProbe
from datasheet_agent.config import get_settings
from datasheet_agent.domain.models import StrictModel
from datasheet_agent.evaluation.atomic import (
    load_atomic_dataset,
    validate_atomic_artifacts,
    validate_atomic_dataset,
)
from datasheet_agent.evaluation.loader import load_golden_dataset
from datasheet_agent.evaluation.models import (
    AtomicRetrievalMetrics,
    RetrievalExperimentConfig,
)
from datasheet_agent.evaluation.runner import (
    AtomicOnlineEvaluationReport,
    EvaluationCandidate,
    HttpEvaluationGateway,
    OnlineRunConfig,
    _classify_rerank_change,
    _percentile,
    load_evidence_map,
    run_atomic_online_evaluation,
    write_atomic_online_report,
)
from datasheet_agent.retrieval import RetrievalMode, effective_rrf_weights

# The sweep always evaluates the tuning split; running test from here is a
# structural impossibility (no CLI flag exists to change it).
SWEEP_SPLIT = "tuning"
CANDIDATE_LIMIT = 50
CONCURRENCY = 1
DEFAULT_PORT = 8011
AUTO_PORT_RANGE = range(8011, 8031)
DEFAULT_BASELINE_LABEL = "hybrid-50-50"
DEFAULT_OUTPUT_DIR = Path("reports/atomic/weight-sweep")
# Dependencies the evaluated stages actually need; mineru/llm are irrelevant
# for atomic retrieval evaluation and may be unhealthy without blocking it.
REQUIRED_HEALTHY_SERVICES = ("elasticsearch", "embedding", "rerank")

# Frozen service settings applied to every profile's child service.  They are
# pinned via environment variables so the run cannot drift with ``.env`` edits;
# ``environment=production`` only disables the uvicorn reloader (single-process
# lifecycle) and the SRM SSO fallback, neither of which affects retrieval.
FROZEN_SERVICE_SETTINGS: Mapping[str, Any] = {
    "environment": "production",
    "retrieval_bm25_top_k": 50,
    "retrieval_vector_top_k": 50,
    "retrieval_num_candidates": 300,
    "retrieval_rrf_window": 60,
    "retrieval_rrf_rank_constant": 60,
    "rerank_top_n": 50,
    "rerank_raw_rank_weight": 0.40,
}


@dataclass(frozen=True)
class WeightSweepProfile:
    """One ablation cell: retrieval mode plus requested RRF channel weights."""

    label: str
    modes: tuple[RetrievalMode, ...]
    requested_bm25_weight: float
    requested_vector_weight: float


CANONICAL_PROFILES: tuple[WeightSweepProfile, ...] = (
    WeightSweepProfile("bm25-only", (RetrievalMode.BM25,), 1.0, 1.0),
    WeightSweepProfile("hybrid-50-50", (RetrievalMode.HYBRID,), 1.0, 1.0),
    WeightSweepProfile("hybrid-70-30", (RetrievalMode.HYBRID,), 7.0, 3.0),
    WeightSweepProfile("hybrid-80-20", (RetrievalMode.HYBRID,), 8.0, 2.0),
    WeightSweepProfile("hybrid-90-10", (RetrievalMode.HYBRID,), 9.0, 1.0),
)


def _env_var_for_setting(name: str) -> str:
    return "DATASHEET_" + name.upper()


def profile_service_env(
    profile: WeightSweepProfile, *, port: int, base_env: Mapping[str, str]
) -> dict[str, str]:
    """Compose the child-service environment: base env plus frozen overrides."""

    env = {key: value for key, value in base_env.items() if isinstance(value, str)}
    overrides: dict[str, Any] = {
        **FROZEN_SERVICE_SETTINGS,
        "port": port,
        "retrieval_bm25_rrf_weight": profile.requested_bm25_weight,
        "retrieval_vector_rrf_weight": profile.requested_vector_weight,
    }
    for name, value in overrides.items():
        env[_env_var_for_setting(name)] = str(value)
    return env


def expected_service_settings(profile: WeightSweepProfile, *, port: int) -> dict[str, Any]:
    """The settings the child service MUST resolve for this profile."""

    return {
        **FROZEN_SERVICE_SETTINGS,
        "port": port,
        "retrieval_bm25_rrf_weight": profile.requested_bm25_weight,
        "retrieval_vector_rrf_weight": profile.requested_vector_weight,
    }


_PROBE_SETTING_NAMES: tuple[str, ...] = (
    "environment",
    "port",
    "retrieval_bm25_rrf_weight",
    "retrieval_vector_rrf_weight",
    "retrieval_bm25_top_k",
    "retrieval_vector_top_k",
    "retrieval_num_candidates",
    "retrieval_rrf_window",
    "retrieval_rrf_rank_constant",
    "rerank_top_n",
    "rerank_raw_rank_weight",
    "elasticsearch_index_name",
    "elasticsearch_index_alias",
)

_PROBE_SCRIPT = (
    "import json\n"
    "from datasheet_agent.config import Settings\n"
    f"names = {list(_PROBE_SETTING_NAMES)!r}\n"
    "settings = Settings()\n"
    "print(json.dumps({name: getattr(settings, name) for name in names}))\n"
)


def probe_service_settings(env: Mapping[str, str], *, cwd: Path) -> dict[str, Any]:
    """Resolve ``Settings`` exactly like the child service would (env + ``.env``)."""

    completed = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [sys.executable, "-c", _PROBE_SCRIPT],
        env=dict(env),
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            "service settings probe failed "
            f"(exit={completed.returncode}):\n{completed.stderr.strip()[:2000]}"
        )
    try:
        probed = json.loads(completed.stdout.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError) as exc:
        raise RuntimeError(
            f"service settings probe returned invalid output: {completed.stdout!r}"
        ) from exc
    if not isinstance(probed, dict):
        raise RuntimeError("service settings probe output is not a JSON object")
    return probed


def verify_service_settings(probed: Mapping[str, Any], expected: Mapping[str, Any]) -> None:
    """Fail with a per-field diff when the resolved settings drift from the plan."""

    mismatches: list[str] = []
    for name, want in expected.items():
        got = probed.get(name)
        if isinstance(want, float):
            matches = (
                isinstance(got, (int, float))
                and not isinstance(got, bool)
                and math.isclose(float(got), want, rel_tol=1e-9)
            )
        else:
            matches = got == want
        if not matches:
            mismatches.append(f"{name}: expected {want!r}, service resolved {got!r}")
    if mismatches:
        raise ValueError(
            "service settings do not match the sweep profile:\n  " + "\n  ".join(mismatches)
        )


def probed_index_settings(probed: Mapping[str, Any]) -> tuple[str, str]:
    """Return the ``(index_name, index_alias)`` the service actually resolved.

    Unlike the frozen sweep parameters there is no expected value to compare
    against (the sweep must not hard-code an index name), but the read-back
    values are verified to be non-empty strings so results can never be
    attributed to an unknown physical index.
    """

    values: list[str] = []
    for name in ("elasticsearch_index_name", "elasticsearch_index_alias"):
        value = probed.get(name)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(
                f"service resolved an unusable {name}: {value!r} "
                "(the sweep cannot attribute results to an unknown index)"
            )
        values.append(value)
    return values[0], values[1]


async def verify_alias_readonly(
    alias: str,
    expected_index: str,
    *,
    base_url: str,
    username: str | None = None,
    password: str | None = None,
    timeout_seconds: float = 30.0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> None:
    """Read-only confirmation that ``alias`` currently and uniquely maps to ``expected_index``.

    This is the sweep's structural guarantee against a temporary service silently
    switching the Elasticsearch alias on startup (``ElasticsearchChunkStore.
    initialize`` -> ``_ensure_alias``).  It only ever issues ``GET /_alias/...``
    and never builds ``POST /_aliases`` actions.  Any failure --- a 404, an alias
    bound to multiple or a different index, another non-2xx status, invalid JSON,
    or a network error --- raises ``ElasticsearchError`` whose message reveals only
    the alias and the index, never the ES URL or credentials.
    """

    auth = (
        httpx.BasicAuth(username, password)
        if username is not None and password is not None
        else None
    )
    prefix = f"Elasticsearch alias preflight {alias} (must point only at {expected_index})"
    try:
        async with httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            auth=auth,
            timeout=httpx.Timeout(timeout_seconds),
            transport=transport,
        ) as client:
            response = await client.get(f"/_alias/{alias}")
    except httpx.HTTPError as exc:
        raise ElasticsearchError(f"{prefix}: network error ({type(exc).__name__})") from exc
    if response.status_code == 404:
        raise ElasticsearchError(f"{prefix}: alias does not exist (HTTP 404)")
    if response.status_code >= 400:
        raise ElasticsearchError(f"{prefix}: unexpected HTTP {response.status_code}")
    try:
        payload = response.json()
    except ValueError as exc:
        raise ElasticsearchError(f"{prefix}: invalid JSON response") from exc
    if not isinstance(payload, dict):
        raise ElasticsearchError(f"{prefix}: unexpected response payload")
    bound = list(payload)
    if bound != [expected_index]:
        raise ElasticsearchError(f"{prefix}: alias is bound to {bound if bound else 'no index'}")


def _verify_alias_readonly(probed: Mapping[str, Any]) -> None:
    """Run the read-only alias check from the probed service settings.

    The index-name/alias come back from the subprocess probe; the ES URL and
    credentials are read from the same ``Settings`` the temporary service
    resolves (the sweep's frozen overrides never touch the ES config, so the
    parent and child resolve identical values).  The check only issues a read-only
    ``GET /_alias/<alias>`` and never prints credentials.
    """

    index_name, index_alias = probed_index_settings(probed)
    settings = get_settings()
    url = settings.elasticsearch_url
    if url is None:
        raise ElasticsearchError(
            f"Elasticsearch alias preflight {index_alias} "
            f"(must point only at {index_name}): no elasticsearch_url configured"
        )
    password = (
        settings.elasticsearch_password.get_secret_value()
        if settings.elasticsearch_password is not None
        else None
    )
    asyncio.run(
        verify_alias_readonly(
            index_alias,
            index_name,
            base_url=str(url),
            username=settings.elasticsearch_username,
            password=password,
            timeout_seconds=settings.elasticsearch_request_timeout_seconds,
        )
    )


def index_version_from_probe(probed: Mapping[str, Any]) -> str:
    """Build the evaluator's ``index_version`` from probed service settings.

    Format: ``<index_name>@<index_alias>`` — derived from the service's own
    resolved settings, never typed by hand.
    """

    index_name, index_alias = probed_index_settings(probed)
    return f"{index_name}@{index_alias}"


def experiment_config_from_probe(
    profile: WeightSweepProfile, probed: Mapping[str, Any]
) -> RetrievalExperimentConfig:
    """Build the auditable experiment snapshot from probed service settings."""

    applies = RetrievalMode.HYBRID in profile.modes
    requested_bm25 = float(probed["retrieval_bm25_rrf_weight"])
    requested_vector = float(probed["retrieval_vector_rrf_weight"])
    effective_bm25: float | None = None
    effective_vector: float | None = None
    if applies:
        effective_bm25, effective_vector = effective_rrf_weights(requested_bm25, requested_vector)
    index_name, index_alias = probed_index_settings(probed)
    return RetrievalExperimentConfig(
        label=profile.label,
        modes=list(profile.modes),
        weights_status="applied" if applies else "ignored_single_channel",
        requested_bm25_rrf_weight=requested_bm25,
        requested_vector_rrf_weight=requested_vector,
        effective_bm25_rrf_weight=effective_bm25,
        effective_vector_rrf_weight=effective_vector,
        bm25_top_k=int(probed["retrieval_bm25_top_k"]),
        vector_top_k=int(probed["retrieval_vector_top_k"]),
        num_candidates=int(probed["retrieval_num_candidates"]),
        rrf_window=int(probed["retrieval_rrf_window"]),
        rrf_rank_constant=int(probed["retrieval_rrf_rank_constant"]),
        rerank_top_n=int(probed["rerank_top_n"]),
        rerank_raw_rank_weight=float(probed["rerank_raw_rank_weight"]),
        elasticsearch_index_name=index_name,
        elasticsearch_index_alias=index_alias,
    )


def port_is_available(host: str, port: int) -> bool:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((host, port))
        except OSError:
            return False
    return True


def select_free_port(host: str) -> int:
    for port in AUTO_PORT_RANGE:
        if port_is_available(host, port):
            return port
    raise RuntimeError(f"no free port in {AUTO_PORT_RANGE.start}..{AUTO_PORT_RANGE.stop - 1}")


class ServiceProcess:
    """Owns exactly one sweep-owned subprocess and guarantees cleanup."""

    def __init__(
        self,
        argv: Sequence[str],
        *,
        env: Mapping[str, str],
        cwd: Path,
        log_path: Path,
        stop_timeout_seconds: float = 30.0,
    ) -> None:
        self.argv = list(argv)
        self.env = dict(env)
        self.cwd = cwd
        self.log_path = log_path
        self.stop_timeout_seconds = stop_timeout_seconds
        self._process: subprocess.Popen[bytes] | None = None
        self._log: Any = None

    def start(self) -> None:
        if self._process is not None:
            raise RuntimeError("service process already started")
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        # The log stays open for the child's whole lifetime; stop() closes it.
        self._log = open(self.log_path, "wb")  # noqa: SIM115 - closed in stop()
        self._process = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
            self.argv,
            env=self.env,
            cwd=str(self.cwd),
            stdout=self._log,
            stderr=subprocess.STDOUT,
        )

    def is_running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    @property
    def returncode(self) -> int | None:
        return self._process.returncode if self._process is not None else None

    def stop(self) -> int | None:
        """Terminate gracefully (SIGTERM → SIGKILL), close logs; idempotent."""

        process = self._process
        log = self._log
        self._process = None
        self._log = None
        if process is None:
            return None
        code = process.poll()
        try:
            if code is None:
                with contextlib.suppress(ProcessLookupError):
                    process.terminate()
                try:
                    code = process.wait(timeout=self.stop_timeout_seconds)
                except subprocess.TimeoutExpired:
                    process.kill()
                    code = process.wait()
            return code
        finally:
            if log is not None:
                log.close()


def _unhealthy_required_services(payload: Any) -> list[str]:
    if not isinstance(payload, dict):
        return ["health payload is not an object"]
    services = payload.get("services")
    if not isinstance(services, dict):
        return ["health payload has no services section"]
    return [
        name
        for name in REQUIRED_HEALTHY_SERVICES
        if not isinstance(services.get(name), dict) or services[name].get("state") != "healthy"
    ]


async def wait_until_healthy(
    base_url: str,
    *,
    timeout_seconds: float = 180.0,
    interval_seconds: float = 1.0,
    liveness: Callable[[], bool] | None = None,
    log_hint: str = "",
) -> dict[str, Any]:
    """Poll ``/health`` until the required dependencies report healthy."""

    deadline = time.monotonic() + timeout_seconds
    last_error = "service never became reachable"
    async with httpx.AsyncClient(timeout=httpx.Timeout(10.0)) as client:
        while time.monotonic() < deadline:
            if liveness is not None and not liveness():
                raise RuntimeError(
                    "service process exited before becoming healthy"
                    + (f"; see {log_hint}" if log_hint else "")
                )
            try:
                response = await client.get(f"{base_url}/health")
                if response.is_success:
                    payload: dict[str, Any] = response.json()
                    unhealthy = _unhealthy_required_services(payload)
                    if not unhealthy:
                        return payload
                    last_error = "required dependencies not healthy: " + ", ".join(unhealthy)
                else:
                    last_error = f"/health returned HTTP {response.status_code}"
            except (httpx.HTTPError, ValueError) as exc:
                last_error = f"{type(exc).__name__}: {exc}"
            await asyncio.sleep(interval_seconds)
    raise TimeoutError(
        f"service at {base_url} not healthy within {timeout_seconds:.0f}s: {last_error}"
    )


class TimingEvaluationGateway(HttpEvaluationGateway):
    """Evaluation gateway that also records per-stage latency and isolation."""

    def __init__(self, base_url: str, *, timeout_seconds: float = 180.0) -> None:
        super().__init__(base_url, timeout_seconds=timeout_seconds)
        self._stage_latencies: dict[str, list[float]] = {}
        self._candidate_count = 0
        self._foreign_candidate_count = 0

    async def retrieve(
        self,
        *,
        document_id: str,
        question: str,
        mode: RetrievalMode,
        limit: int,
    ) -> Sequence[EvaluationCandidate]:
        started = time.perf_counter()
        results = await super().retrieve(
            document_id=document_id, question=question, mode=mode, limit=limit
        )
        self._record(mode.value, time.perf_counter() - started)
        self._count_isolation(document_id, results)
        return results

    async def rerank(
        self,
        *,
        document_id: str,
        question: str,
        mode: RetrievalMode,
        candidates: Sequence[EvaluationCandidate],
        limit: int,
    ) -> Sequence[EvaluationCandidate]:
        started = time.perf_counter()
        results = await super().rerank(
            document_id=document_id,
            question=question,
            mode=mode,
            candidates=candidates,
            limit=limit,
        )
        self._record(f"{mode.value}+rerank", time.perf_counter() - started)
        self._count_isolation(document_id, results)
        return results

    def _record(self, stage: str, elapsed_seconds: float) -> None:
        self._stage_latencies.setdefault(stage, []).append(elapsed_seconds * 1000)

    def _count_isolation(self, document_id: str, results: Sequence[EvaluationCandidate]) -> None:
        self._candidate_count += len(results)
        self._foreign_candidate_count += sum(
            1 for item in results if item.document_id != document_id
        )

    def latency_summary(self) -> dict[str, dict[str, float]]:
        return {
            stage: {
                "count": float(len(values)),
                "p50_ms": _percentile(values, 0.50),
                "p95_ms": _percentile(values, 0.95),
            }
            for stage, values in self._stage_latencies.items()
        }

    def isolation_rate(self) -> float:
        """Fraction of returned candidates that belong to the requested document."""

        if self._candidate_count == 0:
            return 1.0
        return 1.0 - self._foreign_candidate_count / self._candidate_count


@dataclass
class ProfileRunOutcome:
    """Everything the summary needs from one executed profile."""

    profile: WeightSweepProfile
    port: int
    report: AtomicOnlineEvaluationReport
    report_json: Path
    report_markdown: Path
    service_log: Path
    latency_summary: dict[str, dict[str, float]]
    isolation_rate: float
    service_wall_seconds: float
    evaluation_wall_seconds: float


_SERVICE_ARGV = [sys.executable, "-c", "from datasheet_agent.main import run; run()"]


async def _evaluate_profile_online(
    base_url: str,
    atomic: Any,
    evidence_map: Any,
    config: OnlineRunConfig,
    *,
    startup_timeout_seconds: float,
    liveness: Callable[[], bool],
    log_hint: str,
) -> tuple[AtomicOnlineEvaluationReport, TimingEvaluationGateway, float]:
    from datasheet_agent.evaluation.models import EvaluationSplit

    gateway = TimingEvaluationGateway(base_url)
    started = time.perf_counter()
    try:
        await wait_until_healthy(
            base_url,
            timeout_seconds=startup_timeout_seconds,
            liveness=liveness,
            log_hint=log_hint,
        )
        report = await run_atomic_online_evaluation(
            atomic, evidence_map, gateway, config, EvaluationSplit.TUNING
        )
    finally:
        await gateway.aclose()
    return report, gateway, time.perf_counter() - started


def run_profile(
    profile: WeightSweepProfile,
    *,
    port: int,
    output_dir: Path,
    atomic_path: Path,
    evidence_map_path: Path,
    base_env: Mapping[str, str],
    cwd: Path,
    startup_timeout_seconds: float = 180.0,
    stop_timeout_seconds: float = 30.0,
) -> ProfileRunOutcome:
    """Start one isolated service for the profile, evaluate it, then stop it.

    ``index_version`` is not a parameter on purpose: it is derived from the
    probed ``elasticsearch_index_name``/``alias`` so every report pins the
    physical corpus the service actually resolved (never a hand-typed value,
    never ``unspecified``).
    """

    env = profile_service_env(profile, port=port, base_env=base_env)
    probed = probe_service_settings(env, cwd=cwd)
    verify_service_settings(probed, expected_service_settings(profile, port=port))
    index_version = index_version_from_probe(probed)
    experiment = experiment_config_from_probe(profile, probed)

    # Structural guarantee: never let the temporary service start unless the
    # alias already, uniquely points at the probed index.  Starting it would run
    # ElasticsearchChunkStore.initialize -> _ensure_alias and silently switch
    # the alias --- the sweep must never do that.
    _verify_alias_readonly(probed)

    atomic = load_atomic_dataset(atomic_path)
    evidence_map = load_evidence_map(evidence_map_path)
    config = OnlineRunConfig(
        modes=list(profile.modes),
        rerank=True,
        include_answers=False,
        candidate_limit=CANDIDATE_LIMIT,
        concurrency=CONCURRENCY,
        index_version=index_version,
        experiment=experiment,
    )
    service_log = output_dir / "logs" / f"{profile.label}.log"
    service = ServiceProcess(
        _SERVICE_ARGV,
        env=env,
        cwd=cwd,
        log_path=service_log,
        stop_timeout_seconds=stop_timeout_seconds,
    )
    base_url = f"http://127.0.0.1:{port}"
    service_started = time.perf_counter()
    service.start()
    run_error: BaseException | None = None
    report: AtomicOnlineEvaluationReport | None = None
    gateway: TimingEvaluationGateway | None = None
    evaluation_seconds = 0.0
    try:
        try:
            report, gateway, evaluation_seconds = asyncio.run(
                _evaluate_profile_online(
                    base_url,
                    atomic,
                    evidence_map,
                    config,
                    startup_timeout_seconds=startup_timeout_seconds,
                    liveness=service.is_running,
                    log_hint=str(service_log),
                )
            )
        except BaseException as exc:  # re-raised after the read-only seal
            run_error = exc
    finally:
        service.stop()
        # Read-only seal after the service exits: it must never have switched
        # the alias while it was up.  The error reveals only index/alias.
        try:
            _verify_alias_readonly(probed)
        except Exception as exc:  # noqa: BLE001 - chain, don't mask a run error
            if run_error is not None:
                raise run_error from exc
            raise
    if run_error is not None:
        raise run_error
    service_wall = time.perf_counter() - service_started

    assert report is not None
    assert gateway is not None
    report_json = output_dir / f"{profile.label}.json"
    report_markdown = output_dir / f"{profile.label}.md"
    write_atomic_online_report(report, report_json, report_markdown)
    return ProfileRunOutcome(
        profile=profile,
        port=port,
        report=report,
        report_json=report_json,
        report_markdown=report_markdown,
        service_log=service_log,
        latency_summary=gateway.latency_summary(),
        isolation_rate=gateway.isolation_rate(),
        service_wall_seconds=service_wall,
        evaluation_wall_seconds=evaluation_seconds,
    )


# ---------------------------------------------------------------------------
# Cross-profile summary, leaderboards and per-case deltas.
# ---------------------------------------------------------------------------


class StageLatencySummary(StrictModel):
    stage: str
    count: int
    p50_ms: float
    p95_ms: float


class ProfileStageSummary(StrictModel):
    stage: str
    metrics: AtomicRetrievalMetrics
    latency: StageLatencySummary | None = None


class ProfileSummary(StrictModel):
    label: str
    modes: list[str]
    weights_status: str
    requested_bm25_rrf_weight: float | None
    requested_vector_rrf_weight: float | None
    effective_bm25_rrf_weight: float | None
    effective_vector_rrf_weight: float | None
    elasticsearch_index_name: str = Field(min_length=1)
    elasticsearch_index_alias: str = Field(min_length=1)
    evaluated_requirements: int
    failures: int
    isolation_rate: float
    port: int
    service_wall_seconds: float
    evaluation_wall_seconds: float
    report_json: str
    report_markdown: str
    stages: dict[str, ProfileStageSummary]


class LeaderboardRow(StrictModel):
    label: str
    stage: str
    metrics: AtomicRetrievalMetrics
    latency_p50_ms: float
    failures: int
    isolation_rate: float
    new_requirement_failures_vs_baseline: int
    qualified: bool
    disqualifications: list[str] = Field(default_factory=list)
    rank: int | None = None


class StageLeaderboard(StrictModel):
    stage: Literal["raw", "rerank"]
    baseline_label: str
    rows: list[LeaderboardRow]
    leader_label: str
    leader_notes: list[str] = Field(default_factory=list)


class RerankEffectSummary(StrictModel):
    label: str
    improved: int
    regressed: int
    unchanged: int
    raw: AtomicRetrievalMetrics
    rerank: AtomicRetrievalMetrics


class CaseDelta(StrictModel):
    case_id: str
    classification: Literal["improved", "regressed", "unchanged"]
    baseline_first_relevant_rank: int | None
    candidate_first_relevant_rank: int | None
    baseline_evidence_hit_at_10: float
    candidate_evidence_hit_at_10: float
    baseline_requirement_success_at_10: float
    candidate_requirement_success_at_10: float


class ProfileDeltaVsBaseline(StrictModel):
    label: str
    stage: Literal["raw", "rerank"]
    improved: int
    regressed: int
    unchanged: int
    new_requirement_failures: list[str] = Field(default_factory=list)
    cases: list[CaseDelta] = Field(default_factory=list)


class WeightSweepSummary(StrictModel):
    """Cross-profile summary; the Elasticsearch index/alias is a shared source
    block because ``build_summary`` refuses to summarize profiles that were not
    all evaluated against the same physical index."""

    schema_version: Literal["1.1"] = "1.1"
    generated_at: datetime
    split: str
    baseline_label: str
    candidate_limit: int
    concurrency: int
    elasticsearch_index_name: str = Field(min_length=1)
    elasticsearch_index_alias: str = Field(min_length=1)
    profiles: list[ProfileSummary]
    leaderboards: list[StageLeaderboard]
    rerank_effect: list[RerankEffectSummary]
    deltas_vs_baseline: list[ProfileDeltaVsBaseline]


def _profile_stage_names(profile: WeightSweepProfile) -> dict[Literal["raw", "rerank"], str]:
    mode = profile.modes[0].value
    return {"raw": mode, "rerank": f"{mode}+rerank"}


def _stage_metrics(report: AtomicOnlineEvaluationReport, stage_name: str) -> AtomicRetrievalMetrics:
    for stage in report.mode_metrics:
        if stage.stage == stage_name:
            return stage.overall
    raise ValueError(f"report for {stage_name!r} has no such stage")


def _outcomes_by_case(report: AtomicOnlineEvaluationReport, stage_name: str) -> dict[str, Any]:
    return {outcome.case_id: outcome for outcome in report.outcomes if outcome.stage == stage_name}


def _empty_outcome(case_id: str, stage_name: str) -> Any:
    from datasheet_agent.evaluation.models import AtomicCaseOutcome

    return AtomicCaseOutcome(
        case_id=case_id,
        stage=stage_name,
        evidence_hit_at_10=0.0,
        requirement_success_at_10=0.0,
        first_relevant_rank=None,
        empty=True,
    )


def _profile_latency(outcome: ProfileRunOutcome, stage_name: str) -> StageLatencySummary | None:
    summary = outcome.latency_summary.get(stage_name)
    if summary is None:
        return None
    return StageLatencySummary(
        stage=stage_name,
        count=int(summary["count"]),
        p50_ms=summary["p50_ms"],
        p95_ms=summary["p95_ms"],
    )


def _failures(report: AtomicOnlineEvaluationReport) -> int:
    return sum(1 for case in report.cases if case.failure is not None)


def _new_requirement_failures(
    baseline_outcomes: Mapping[str, Any], candidate_outcomes: Mapping[str, Any]
) -> list[str]:
    """Cases the baseline satisfied at @10 but the candidate no longer does."""

    failed: list[str] = []
    for case_id, baseline in baseline_outcomes.items():
        candidate = candidate_outcomes.get(case_id)
        if candidate is None:
            candidate = _empty_outcome(case_id, baseline.stage)
        if baseline.requirement_success_at_10 >= 1.0 > candidate.requirement_success_at_10:
            failed.append(case_id)
    return sorted(failed)


def _guard_disqualifications(
    metrics: AtomicRetrievalMetrics,
    baseline_metrics: AtomicRetrievalMetrics,
    *,
    failures: int,
    isolation_rate: float,
    new_failures: int,
) -> list[str]:
    reasons: list[str] = []
    if failures:
        reasons.append(f"failures={failures} (must be 0)")
    if isolation_rate < 1.0:
        reasons.append(f"document isolation={isolation_rate:.4f} (must be 100%)")
    if metrics.evidence_hit_at_10 < baseline_metrics.evidence_hit_at_10:
        reasons.append(
            f"Evidence hit@10 {metrics.evidence_hit_at_10:.3f} < baseline "
            f"{baseline_metrics.evidence_hit_at_10:.3f}"
        )
    if metrics.requirement_success_at_10 < baseline_metrics.requirement_success_at_10:
        reasons.append(
            f"Requirement success@10 {metrics.requirement_success_at_10:.3f} < baseline "
            f"{baseline_metrics.requirement_success_at_10:.3f}"
        )
    if new_failures:
        reasons.append(f"{new_failures} new requirement failure(s) vs baseline")
    return reasons


def _leader_sort_key(row: LeaderboardRow) -> tuple[float, ...]:
    """RS@10 ↓, EH@10 ↓, nDCG@10 ↓, MRR ↓, EH@5 ↓, latency P50 ↑."""

    return (
        -row.metrics.requirement_success_at_10,
        -row.metrics.evidence_hit_at_10,
        -row.metrics.ndcg_at_10,
        -row.metrics.mrr,
        -row.metrics.evidence_hit_at_5,
        row.latency_p50_ms,
    )


def _build_stage_leaderboard(
    outcomes: Sequence[ProfileRunOutcome],
    *,
    stage: Literal["raw", "rerank"],
    baseline_label: str,
) -> StageLeaderboard:
    if not any(item.profile.label == baseline_label for item in outcomes):
        raise ValueError(f"baseline profile {baseline_label!r} missing from sweep results")
    collected: list[tuple[ProfileRunOutcome, str, AtomicRetrievalMetrics, dict[str, Any]]] = []
    for outcome in outcomes:
        stage_name = _profile_stage_names(outcome.profile)[stage]
        collected.append(
            (
                outcome,
                stage_name,
                _stage_metrics(outcome.report, stage_name),
                _outcomes_by_case(outcome.report, stage_name),
            )
        )
    baseline = next(item for item in collected if item[0].profile.label == baseline_label)
    baseline_metrics = baseline[2]
    baseline_outcomes = baseline[3]

    rows: list[LeaderboardRow] = []
    for outcome, stage_name, metrics, case_outcomes in collected:
        new_failures = _new_requirement_failures(baseline_outcomes, case_outcomes)
        latency = _profile_latency(outcome, stage_name)
        reasons = _guard_disqualifications(
            metrics,
            baseline_metrics,
            failures=_failures(outcome.report),
            isolation_rate=outcome.isolation_rate,
            new_failures=len(new_failures),
        )
        rows.append(
            LeaderboardRow(
                label=outcome.profile.label,
                stage=stage_name,
                metrics=metrics,
                latency_p50_ms=latency.p50_ms if latency else 0.0,
                failures=_failures(outcome.report),
                isolation_rate=outcome.isolation_rate,
                new_requirement_failures_vs_baseline=len(new_failures),
                qualified=not reasons,
                disqualifications=reasons,
            )
        )

    notes: list[str] = []
    qualified = [row for row in rows if row.qualified]
    if not qualified:
        raise ValueError(f"no profile qualified for the {stage} leaderboard")
    ordered = sorted(qualified, key=_leader_sort_key)
    leader = ordered[0]
    if leader.label != baseline_label:
        baseline_row = next(row for row in rows if row.label == baseline_label)
        if _leader_sort_key(leader) == _leader_sort_key(baseline_row):
            leader = baseline_row
            notes.append("top candidate tied the baseline on every sort key; baseline wins ties")
    ranked_rows: list[LeaderboardRow] = []
    for index, row in enumerate(ordered, start=1):
        ranked_rows.append(row.model_copy(update={"rank": index}))
    for row in rows:
        if not row.qualified:
            ranked_rows.append(row)
    for row in ranked_rows:
        if row.qualified and row.label != leader.label:
            notes.append(f"{row.label}: qualified (rank {row.rank})")
        elif not row.qualified:
            notes.append(f"{row.label}: disqualified — {'; '.join(row.disqualifications)}")
    return StageLeaderboard(
        stage=stage,
        baseline_label=baseline_label,
        rows=ranked_rows,
        leader_label=leader.label,
        leader_notes=notes,
    )


def _rerank_effect(outcome: ProfileRunOutcome) -> RerankEffectSummary:
    counts = {"improved": 0, "regressed": 0, "unchanged": 0}
    for comparison in outcome.report.comparisons:
        counts[comparison.classification] += 1
    stage_names = _profile_stage_names(outcome.profile)
    return RerankEffectSummary(
        label=outcome.profile.label,
        improved=counts["improved"],
        regressed=counts["regressed"],
        unchanged=counts["unchanged"],
        raw=_stage_metrics(outcome.report, stage_names["raw"]),
        rerank=_stage_metrics(outcome.report, stage_names["rerank"]),
    )


def _delta_vs_baseline(
    outcome: ProfileRunOutcome,
    baseline_outcome: ProfileRunOutcome,
    *,
    stage: Literal["raw", "rerank"],
) -> ProfileDeltaVsBaseline:
    stage_names = _profile_stage_names(outcome.profile)
    baseline_stage_names = _profile_stage_names(baseline_outcome.profile)
    candidate_outcomes = _outcomes_by_case(outcome.report, stage_names[stage])
    baseline_outcomes = _outcomes_by_case(baseline_outcome.report, baseline_stage_names[stage])
    cases: list[CaseDelta] = []
    counts = {"improved": 0, "regressed": 0, "unchanged": 0}
    for case_id in sorted(baseline_outcomes):
        baseline_case = baseline_outcomes[case_id]
        candidate_case = candidate_outcomes.get(case_id)
        if candidate_case is None:
            candidate_case = _empty_outcome(case_id, stage_names[stage])
        classification = _classify_rerank_change(baseline_case, candidate_case)
        counts[classification] += 1
        cases.append(
            CaseDelta(
                case_id=case_id,
                classification=classification,
                baseline_first_relevant_rank=baseline_case.first_relevant_rank,
                candidate_first_relevant_rank=candidate_case.first_relevant_rank,
                baseline_evidence_hit_at_10=baseline_case.evidence_hit_at_10,
                candidate_evidence_hit_at_10=candidate_case.evidence_hit_at_10,
                baseline_requirement_success_at_10=baseline_case.requirement_success_at_10,
                candidate_requirement_success_at_10=candidate_case.requirement_success_at_10,
            )
        )
    return ProfileDeltaVsBaseline(
        label=outcome.profile.label,
        stage=stage,
        improved=counts["improved"],
        regressed=counts["regressed"],
        unchanged=counts["unchanged"],
        new_requirement_failures=_new_requirement_failures(baseline_outcomes, candidate_outcomes),
        cases=cases,
    )


def build_summary(
    outcomes: Sequence[ProfileRunOutcome],
    *,
    baseline_label: str = DEFAULT_BASELINE_LABEL,
) -> WeightSweepSummary:
    """Assemble the cross-profile summary with both leaderboards and deltas."""

    if not outcomes:
        raise ValueError("no profile outcomes to summarize")
    baseline_outcome = next(
        (item for item in outcomes if item.profile.label == baseline_label), None
    )
    if baseline_outcome is None:
        raise ValueError(f"baseline profile {baseline_label!r} missing from sweep results")

    index_ids: dict[str, str] = {}
    for outcome in outcomes:
        experiment = outcome.report.config.experiment
        if experiment is None:
            raise ValueError(
                f"profile {outcome.profile.label!r} has no experiment snapshot; "
                "refusing to build a cross-profile summary"
            )
        index_ids[outcome.profile.label] = (
            f"{experiment.elasticsearch_index_name}@{experiment.elasticsearch_index_alias}"
        )
    if len(set(index_ids.values())) != 1:
        raise ValueError(
            "profiles were not all evaluated against the same Elasticsearch index/alias; "
            "refusing to build a cross-profile summary: "
            + "; ".join(f"{label}={index_id}" for label, index_id in index_ids.items())
        )
    # All profiles already share one (name, alias) pair; read the fields
    # directly instead of parsing the joined audit string back apart.
    reference_experiment = outcomes[0].report.config.experiment
    assert reference_experiment is not None
    index_name = reference_experiment.elasticsearch_index_name
    index_alias = reference_experiment.elasticsearch_index_alias

    profiles: list[ProfileSummary] = []
    for outcome in outcomes:
        experiment = outcome.report.config.experiment
        assert experiment is not None  # run_profile always sets one
        stage_names = _profile_stage_names(outcome.profile)
        stages: dict[str, ProfileStageSummary] = {}
        for logical_stage, stage_name in stage_names.items():
            stages[logical_stage] = ProfileStageSummary(
                stage=stage_name,
                metrics=_stage_metrics(outcome.report, stage_name),
                latency=_profile_latency(outcome, stage_name),
            )
        profiles.append(
            ProfileSummary(
                label=outcome.profile.label,
                modes=[mode.value for mode in outcome.profile.modes],
                weights_status=experiment.weights_status,
                requested_bm25_rrf_weight=experiment.requested_bm25_rrf_weight,
                requested_vector_rrf_weight=experiment.requested_vector_rrf_weight,
                effective_bm25_rrf_weight=experiment.effective_bm25_rrf_weight,
                effective_vector_rrf_weight=experiment.effective_vector_rrf_weight,
                elasticsearch_index_name=experiment.elasticsearch_index_name,
                elasticsearch_index_alias=experiment.elasticsearch_index_alias,
                evaluated_requirements=stages["raw"].metrics.evaluated_requirements,
                failures=_failures(outcome.report),
                isolation_rate=outcome.isolation_rate,
                port=outcome.port,
                service_wall_seconds=outcome.service_wall_seconds,
                evaluation_wall_seconds=outcome.evaluation_wall_seconds,
                report_json=str(outcome.report_json),
                report_markdown=str(outcome.report_markdown),
                stages=stages,
            )
        )

    leaderboards = [
        _build_stage_leaderboard(outcomes, stage="raw", baseline_label=baseline_label),
        _build_stage_leaderboard(outcomes, stage="rerank", baseline_label=baseline_label),
    ]
    rerank_effect = [_rerank_effect(outcome) for outcome in outcomes]
    delta_stages: tuple[Literal["raw", "rerank"], ...] = ("raw", "rerank")
    deltas = [
        _delta_vs_baseline(outcome, baseline_outcome, stage=stage)
        for outcome in outcomes
        if outcome.profile.label != baseline_label
        for stage in delta_stages
    ]
    return WeightSweepSummary(
        generated_at=datetime.now(UTC),
        split=SWEEP_SPLIT,
        baseline_label=baseline_label,
        candidate_limit=CANDIDATE_LIMIT,
        concurrency=CONCURRENCY,
        elasticsearch_index_name=index_name,
        elasticsearch_index_alias=index_alias,
        profiles=profiles,
        leaderboards=leaderboards,
        rerank_effect=rerank_effect,
        deltas_vs_baseline=deltas,
    )


def _weights_cell(profile: ProfileSummary) -> str:
    if profile.weights_status != "applied":
        return (
            f"{profile.requested_bm25_rrf_weight}:{profile.requested_vector_rrf_weight} "
            "(N/A — single channel)"
        )
    return (
        f"{profile.requested_bm25_rrf_weight}:{profile.requested_vector_rrf_weight} → "
        f"{profile.effective_bm25_rrf_weight:.2f}:"
        f"{profile.effective_vector_rrf_weight:.2f}"
    )


def _leaderboard_rows(leaderboard: StageLeaderboard) -> list[str]:
    rows = [
        f"### {leaderboard.stage} leaderboard (baseline: {leaderboard.baseline_label})",
        "",
        "| Rank | Label | EH@5 | EH@10 | EH@20 | RS@5 | RS@10 | RS@20 | "
        "CR@5 | CR@10 | CR@20 | MRR | nDCG@10 | Lat P50 ms | Failures | Isolation | "
        "New req failures | Qualified |",
        "| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | "
        "---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in leaderboard.rows:
        metrics = row.metrics
        rows.append(
            f"| {row.rank if row.rank is not None else '—'} | {row.label} | "
            f"{metrics.evidence_hit_at_5:.3f} | {metrics.evidence_hit_at_10:.3f} | "
            f"{metrics.evidence_hit_at_20:.3f} | "
            f"{metrics.requirement_success_at_5:.3f} | {metrics.requirement_success_at_10:.3f} | "
            f"{metrics.requirement_success_at_20:.3f} | "
            f"{metrics.chunk_recall_at_5:.3f} | {metrics.chunk_recall_at_10:.3f} | "
            f"{metrics.chunk_recall_at_20:.3f} | "
            f"{metrics.mrr:.3f} | {metrics.ndcg_at_10:.3f} | "
            f"{row.latency_p50_ms:.1f} | {row.failures} | {row.isolation_rate:.4f} | "
            f"{row.new_requirement_failures_vs_baseline} | {'yes' if row.qualified else 'no'} |"
        )
    rows.append("")
    rows.append(f"**{leaderboard.stage} leader: {leaderboard.leader_label}**")
    for note in leaderboard.leader_notes:
        rows.append(f"- {note}")
    rows.append("")
    return rows


def _delta_rows(delta: ProfileDeltaVsBaseline) -> list[str]:
    rows = [
        f"### {delta.label} — {delta.stage} vs baseline",
        "",
        f"Improved {delta.improved} / regressed {delta.regressed} / unchanged "
        f"{delta.unchanged}; new requirement failures: "
        + (", ".join(delta.new_requirement_failures) if delta.new_requirement_failures else "none"),
        "",
    ]
    changed = [case for case in delta.cases if case.classification != "unchanged"]
    if not changed:
        rows.append("No per-case changes vs baseline.")
        rows.append("")
        return rows
    rows.extend(
        [
            "| Case | Class | First rank base→cand | EH@10 base→cand | RS@10 base→cand |",
            "| --- | --- | --- | --- | --- |",
        ]
    )

    def _rank_cell(rank: int | None) -> str:
        return str(rank) if rank is not None else "—"

    for case in changed:
        rows.append(
            f"| `{case.case_id}` | {case.classification} | "
            f"{_rank_cell(case.baseline_first_relevant_rank)}"
            f"→{_rank_cell(case.candidate_first_relevant_rank)} | "
            f"{case.baseline_evidence_hit_at_10:.2f}→{case.candidate_evidence_hit_at_10:.2f} | "
            f"{case.baseline_requirement_success_at_10:.0f}→"
            f"{case.candidate_requirement_success_at_10:.0f} |"
        )
    rows.append("")
    return rows


def _summary_markdown(summary: WeightSweepSummary) -> str:
    rows = [
        "# BM25/Vector RRF Weight × Reranker Sweep",
        "",
        f"Generated: {summary.generated_at.isoformat()}",
        f"Split: {summary.split} (test split is never run by the sweep)",
        f"Baseline: {summary.baseline_label}",
        f"Candidate limit: {summary.candidate_limit}; concurrency: {summary.concurrency}",
        f"Elasticsearch index: {summary.elasticsearch_index_name} "
        f"(alias: {summary.elasticsearch_index_alias}) — identical for every profile",
        "",
        "## Profiles",
        "",
        "| Label | Modes | Requested B:V (effective) | ES index@alias | Reqs | Failures | "
        "Isolation | Eval wall s | Report |",
        "| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for profile in summary.profiles:
        rows.append(
            f"| {profile.label} | {', '.join(profile.modes)} | {_weights_cell(profile)} | "
            f"{profile.elasticsearch_index_name}@{profile.elasticsearch_index_alias} | "
            f"{profile.evaluated_requirements} | {profile.failures} | "
            f"{profile.isolation_rate:.4f} | {profile.evaluation_wall_seconds:.1f} | "
            f"`{profile.report_markdown}` |"
        )
    rows.append("")
    rows.append("## Leaderboards")
    for leaderboard in summary.leaderboards:
        rows.extend(_leaderboard_rows(leaderboard))
    rows.extend(["## Rerank effect per profile (same weights, raw → +rerank)", ""])
    rows.append(
        "| Label | Improved / regressed / unchanged | EH@10 raw→rerank | "
        "RS@10 raw→rerank | MRR raw→rerank | nDCG@10 raw→rerank |"
    )
    rows.append("| --- | --- | ---: | ---: | ---: | ---: |")
    for effect in summary.rerank_effect:
        rows.append(
            f"| {effect.label} | {effect.improved} / {effect.regressed} / {effect.unchanged} | "
            f"{effect.raw.evidence_hit_at_10:.3f}→{effect.rerank.evidence_hit_at_10:.3f} | "
            f"{effect.raw.requirement_success_at_10:.3f}→"
            f"{effect.rerank.requirement_success_at_10:.3f} | "
            f"{effect.raw.mrr:.3f}→{effect.rerank.mrr:.3f} | "
            f"{effect.raw.ndcg_at_10:.3f}→{effect.rerank.ndcg_at_10:.3f} |"
        )
    rows.append("")
    rows.extend(["## Per-case deltas vs baseline", ""])
    for delta in summary.deltas_vs_baseline:
        rows.extend(_delta_rows(delta))
    rows.extend(
        [
            "## Per-profile report paths",
            "",
            *[
                f"- {profile.label}: `{profile.report_json}` / `{profile.report_markdown}`"
                for profile in summary.profiles
            ],
            "",
            "Per-profile reports keep the category/format/scope group breakdowns and the "
            "per-case rerank comparison table; the summary only layers cross-profile views.",
        ]
    )
    return "\n".join(rows)


def write_sweep_summary(summary: WeightSweepSummary, json_path: Path, markdown_path: Path) -> None:
    json_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(
        json.dumps(summary.model_dump(mode="json"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    markdown_path.write_text(_summary_markdown(summary) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# CLI entry point.
# ---------------------------------------------------------------------------


async def _preflight_external_dependencies() -> None:
    report = await HealthProbe(get_settings()).probe_all()
    unhealthy = _unhealthy_required_services(
        {"services": {name: health.model_dump() for name, health in report.services.items()}}
    )
    if unhealthy:
        raise RuntimeError(
            "external dependencies not healthy, refusing to start the sweep: "
            + ", ".join(unhealthy)
        )


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the BM25/vector RRF weight × reranker ablation sweep on the "
        "atomic tuning benchmark (the test split is never run)"
    )
    parser.add_argument("--golden", type=Path, default=Path("dataset/golden/eval_golden.yaml"))
    parser.add_argument("--atomic", type=Path, default=Path("dataset/golden/atomic_retrieval.yaml"))
    parser.add_argument(
        "--evidence-map", type=Path, default=Path("dataset/golden/evidence_map.yaml")
    )
    parser.add_argument("--chunks-root", type=Path, default=Path("dataset/datasheets"))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help=f"dedicated port for the sweep services (default {DEFAULT_PORT})",
    )
    parser.add_argument(
        "--auto-port",
        action="store_true",
        help=f"scan {AUTO_PORT_RANGE.start}..{AUTO_PORT_RANGE.stop - 1} for a free port "
        "instead of failing when the requested port is busy",
    )
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument(
        "--profiles",
        default=",".join(profile.label for profile in CANONICAL_PROFILES),
        help="comma-separated subset of the canonical profile labels",
    )
    parser.add_argument("--baseline", default=DEFAULT_BASELINE_LABEL)
    # Deliberately no --index-version flag: the evaluator's index_version is
    # always derived from the probed elasticsearch_index_name/alias so it can
    # neither be forgotten (unspecified) nor hard-coded by hand.
    parser.add_argument("--startup-timeout-seconds", type=float, default=180.0)
    parser.add_argument("--stop-timeout-seconds", type=float, default=30.0)
    return parser.parse_args(argv)


def run(argv: Sequence[str] | None = None) -> None:
    args = _parse_args(argv)

    requested_labels = [label.strip() for label in args.profiles.split(",") if label.strip()]
    canonical_by_label = {profile.label: profile for profile in CANONICAL_PROFILES}
    unknown = [label for label in requested_labels if label not in canonical_by_label]
    if unknown:
        raise SystemExit(
            f"unknown profile label(s): {', '.join(unknown)}; "
            f"choose from {', '.join(canonical_by_label)}"
        )
    if args.baseline not in requested_labels:
        raise SystemExit(f"baseline profile {args.baseline!r} must be included in --profiles")
    profiles = [canonical_by_label[label] for label in requested_labels]

    golden = load_golden_dataset(args.golden)
    atomic = load_atomic_dataset(args.atomic)
    evidence_map = load_evidence_map(args.evidence_map)
    validate_atomic_dataset(golden, evidence_map, atomic, args.golden)
    validate_atomic_artifacts(atomic, evidence_map, args.chunks_root)
    asyncio.run(_preflight_external_dependencies())

    if args.auto_port:
        port = select_free_port(args.host)
    elif port_is_available(args.host, args.port):
        port = args.port
    else:
        raise SystemExit(
            f"port {args.port} on {args.host} is already in use; pass --port to pick "
            "another dedicated port or --auto-port to scan automatically"
        )

    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "logs").mkdir(parents=True, exist_ok=True)
    cwd = Path.cwd()
    base_env = dict(os.environ)

    outcomes: list[ProfileRunOutcome] = []
    for profile in profiles:
        print(f"[weight-sweep] profile {profile.label} on port {port}", flush=True)
        outcomes.append(
            run_profile(
                profile,
                port=port,
                output_dir=args.output_dir,
                atomic_path=args.atomic,
                evidence_map_path=args.evidence_map,
                base_env=base_env,
                cwd=cwd,
                startup_timeout_seconds=args.startup_timeout_seconds,
                stop_timeout_seconds=args.stop_timeout_seconds,
            )
        )

    summary = build_summary(outcomes, baseline_label=args.baseline)
    summary_json = args.output_dir / "summary.json"
    summary_markdown = args.output_dir / "summary.md"
    write_sweep_summary(summary, summary_json, summary_markdown)
    for leaderboard in summary.leaderboards:
        print(
            f"[weight-sweep] {leaderboard.stage} leader: {leaderboard.leader_label}",
            flush=True,
        )
    print(f"[weight-sweep] summary: {summary_json} / {summary_markdown}", flush=True)


if __name__ == "__main__":
    run()
