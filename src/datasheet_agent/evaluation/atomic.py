"""Atomic retrieval benchmark derivation, validation, and scoring."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Iterable
from pathlib import Path

import yaml

from datasheet_agent.evaluation.models import (
    AtomicRetrievalCase,
    AtomicRetrievalDataset,
    AtomicRetrievalMetrics,
    ChunkRetrievalPrediction,
    EvaluationSplit,
    EvidenceFormat,
    EvidenceMap,
    GoldenDataset,
)

# Evidence ``type`` values that originate from tabular source material.  Only
# these feed the table side of the format classification.  The set is closed
# and author-defined; everything else is treated as running text.
_TABLE_EVIDENCE_TYPES = frozenset({"row", "table", "cell", "table_row"})


def evidence_format(evidence_types: Iterable[str]) -> EvidenceFormat:
    """Classify one requirement from its golden evidence types, never the query."""
    kinds = {
        EvidenceFormat.TABLE
        if value.strip().lower() in _TABLE_EVIDENCE_TYPES
        else EvidenceFormat.TEXT
        for value in evidence_types
    }
    if not kinds:
        raise ValueError("cannot classify a requirement without evidence")
    if len(kinds) > 1:
        return EvidenceFormat.MIXED
    return kinds.pop()


def golden_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def derive_atomic_dataset(dataset: GoldenDataset, source_sha256: str) -> AtomicRetrievalDataset:
    """Derive a stable benchmark only from explicitly reviewed requirements."""
    cases: list[AtomicRetrievalCase] = []
    for case in dataset.cases:
        # Non-runnable cases still contribute requirements when those were
        # explicitly human-verified; only the requirement review status and the
        # evidence mapping rules decide what is derived.  A disabled case with
        # no reviewed requirements naturally yields nothing.
        evidence_types = {item.evidence_id: item.type for item in case.evidence}
        for requirement in case.retrieval_requirements:
            if requirement.review_status.value != "human_verified":
                continue
            cases.append(
                AtomicRetrievalCase(
                    id=f"{case.id}:{requirement.requirement_id}",
                    case_id=case.id,
                    requirement_id=requirement.requirement_id,
                    document_id=case.document_id,
                    split=case.split,
                    category=case.category,
                    scope=requirement.scope,
                    evidence_format=evidence_format(
                        evidence_types[item] for item in requirement.required_evidence_ids
                    ),
                    query=requirement.query,
                    required_evidence_ids=requirement.required_evidence_ids,
                )
            )
    return AtomicRetrievalDataset(
        schema_version="1.1", source_golden_sha256=source_sha256, cases=cases
    )


def write_atomic_dataset(
    dataset: GoldenDataset, golden_path: Path, output_path: Path
) -> AtomicRetrievalDataset:
    derived = derive_atomic_dataset(dataset, golden_sha256(golden_path))
    output_path.write_text(
        yaml.safe_dump(derived.model_dump(mode="json"), allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return derived


def load_atomic_dataset(path: Path) -> AtomicRetrievalDataset:
    return AtomicRetrievalDataset.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def validate_atomic_dataset(
    dataset: GoldenDataset,
    evidence_map: EvidenceMap,
    atomic: AtomicRetrievalDataset,
    golden_path: Path,
) -> None:
    expected = derive_atomic_dataset(dataset, golden_sha256(golden_path))
    if atomic != expected:
        raise ValueError("atomic_retrieval.yaml drifted from eval_golden.yaml; regenerate it")
    if atomic.schema_version != "1.1":
        raise ValueError("atomic_retrieval.yaml must use schema_version 1.1; regenerate it")
    evidence_by_id = {entry.evidence_id: entry for entry in evidence_map.evidence}
    docs = {case.document_id: case.split for case in dataset.cases}
    for sample in atomic.cases:
        if docs.get(sample.document_id) is not sample.split:
            raise ValueError(f"atomic sample {sample.id} has a split leak")
        for evidence_id in sample.required_evidence_ids:
            mapping = evidence_by_id.get(evidence_id)
            if (
                mapping is None
                or mapping.document_id != sample.document_id
                or not mapping.chunk_ids
            ):
                raise ValueError(f"atomic sample {sample.id} has unmapped evidence {evidence_id}")


def evaluate_atomic_retrieval(
    atomic: AtomicRetrievalDataset,
    evidence_map: EvidenceMap,
    predictions: list[ChunkRetrievalPrediction],
    split: EvaluationSplit | None = None,
) -> AtomicRetrievalMetrics:
    by_evidence = {entry.evidence_id: entry for entry in evidence_map.evidence}
    by_id = {str(item.id): item for item in predictions}
    selected = [item for item in atomic.cases if split is None or item.split is split]
    values: dict[str, dict[int, list[float]]] = {
        "evidence": {5: [], 10: [], 20: []},
        "success": {5: [], 10: [], 20: []},
        "chunks": {5: [], 10: [], 20: []},
    }
    reciprocal_ranks: list[float] = []
    ndcgs: list[float] = []
    for sample in selected:
        mappings = [by_evidence[evidence_id] for evidence_id in sample.required_evidence_ids]
        relevant = set().union(*(set(mapping.chunk_ids) for mapping in mappings))
        ranked = list(
            dict.fromkeys(by_id.get(sample.id, ChunkRetrievalPrediction(id=1)).ranked_chunk_ids)
        )
        for cutoff in (5, 10, 20):
            retrieved = set(ranked[:cutoff])
            evidence_coverage = [
                bool(retrieved.intersection(mapping.chunk_ids)) for mapping in mappings
            ]
            values["evidence"][cutoff].append(sum(evidence_coverage) / len(evidence_coverage))
            values["success"][cutoff].append(float(all(evidence_coverage)))
            values["chunks"][cutoff].append(len(retrieved.intersection(relevant)) / len(relevant))
        first = next(
            (rank for rank, chunk_id in enumerate(ranked, 1) if chunk_id in relevant), None
        )
        reciprocal_ranks.append(0 if first is None else 1 / first)
        dcg = sum(
            1 / math.log2(rank + 1)
            for rank, chunk_id in enumerate(ranked[:10], 1)
            if chunk_id in relevant
        )
        ideal = sum(1 / math.log2(rank + 1) for rank in range(1, min(len(relevant), 10) + 1))
        ndcgs.append(dcg / ideal if ideal else 0)
    return AtomicRetrievalMetrics(
        evaluated_requirements=len(selected),
        evidence_hit_at_5=_mean(values["evidence"][5]),
        evidence_hit_at_10=_mean(values["evidence"][10]),
        evidence_hit_at_20=_mean(values["evidence"][20]),
        requirement_success_at_5=_mean(values["success"][5]),
        requirement_success_at_10=_mean(values["success"][10]),
        requirement_success_at_20=_mean(values["success"][20]),
        chunk_recall_at_5=_mean(values["chunks"][5]),
        chunk_recall_at_10=_mean(values["chunks"][10]),
        chunk_recall_at_20=_mean(values["chunks"][20]),
        mrr=_mean(reciprocal_ranks),
        ndcg_at_10=_mean(ndcgs),
    )


def atomic_groups(
    atomic: AtomicRetrievalDataset,
    evidence_map: EvidenceMap,
    predictions: list[ChunkRetrievalPrediction],
    split: EvaluationSplit | None,
) -> dict[str, AtomicRetrievalMetrics]:
    selected = [item for item in atomic.cases if split is None or item.split is split]
    groups: dict[str, list[AtomicRetrievalCase]] = {"all": selected}
    # ``split`` partitions always exist on both keys so callers can compare
    # them side-by-side, even after a single-split filter narrows ``selected``.
    for name in EvaluationSplit:
        groups.setdefault(f"split:{name.value}", [])
    for item in selected:
        groups.setdefault(f"category:{item.category.value}", []).append(item)
        groups.setdefault(f"scope:{item.scope.value}", []).append(item)
        groups.setdefault(f"format:{item.evidence_format.value}", []).append(item)
        groups[f"split:{item.split.value}"].append(item)
    return {
        name: evaluate_atomic_retrieval(
            AtomicRetrievalDataset(
                schema_version="1.1",
                source_golden_sha256=atomic.source_golden_sha256,
                cases=items,
            ),
            evidence_map,
            predictions,
        )
        for name, items in groups.items()
    }


def _mean(items: Iterable[float]) -> float:
    values = list(items)
    return sum(values) / len(values) if values else 0.0


def validate_atomic_artifacts(
    atomic: AtomicRetrievalDataset, evidence_map: EvidenceMap, chunks_root: Path
) -> None:
    """Fail when a document referenced by the benchmark has missing or drifted chunks.

    Only documents actually cited by atomic samples are enforced, and within
    those documents only the evidence mappings that some atomic sample's
    ``required_evidence_ids`` references are checked.  Unreferenced legacy
    mappings stay untouched so historical gaps cannot block the build.

    For each referenced ``document_id`` the helper resolves
    ``dataset/datasheets/<name>/parse/chunks.jsonl`` and asserts:

    * the file exists;
    * ``evidence_map.documents[document_id].chunks_sha256`` is a non-empty string;
    * the recorded sha256 equals the raw bytes of ``chunks.jsonl``;
    * ``evidence_map.documents[document_id].chunk_count`` is a non-negative
      integer equal to the number of non-empty JSONL lines;
    * every chunk id referenced by an evidence mapping that the atomic
      benchmark actually uses is present in the JSONL.

    Failures name the offending ``evidence_id``, ``document_id`` and chunk id so
    authors can patch the right side without re-running the full validator.
    """
    referenced_documents = {sample.document_id for sample in atomic.cases}
    referenced_evidence_ids: set[str] = set()
    referenced_by_document: dict[str, set[str]] = {}
    for sample in atomic.cases:
        referenced_evidence_ids.update(sample.required_evidence_ids)
        referenced_by_document.setdefault(sample.document_id, set()).update(
            sample.required_evidence_ids
        )
    referenced_mappings: dict[str, dict[str, list[str]]] = {}
    for mapping in evidence_map.evidence:
        if (
            mapping.document_id in referenced_documents
            and mapping.evidence_id in referenced_evidence_ids
        ):
            referenced_mappings.setdefault(mapping.document_id, {})[mapping.evidence_id] = list(
                mapping.chunk_ids
            )
    for document_id in sorted(referenced_documents):
        name = document_id.removeprefix("legacy:")
        chunks_path = chunks_root / name / "parse" / "chunks.jsonl"
        if not chunks_path.is_file():
            raise ValueError(f"atomic document={document_id} has no chunks.jsonl at {chunks_path}")
        details = evidence_map.documents.get(document_id)
        recorded_hash = details.get("chunks_sha256") if isinstance(details, dict) else None
        if not isinstance(recorded_hash, str) or not recorded_hash:
            raise ValueError(f"atomic document={document_id} is missing chunks_sha256 metadata")
        actual_hash = hashlib.sha256(chunks_path.read_bytes()).hexdigest()
        if actual_hash != recorded_hash:
            raise ValueError(
                f"atomic document={document_id} chunks.jsonl drifted: "
                f"recorded={recorded_hash}, actual={actual_hash}"
            )
        recorded_count = details.get("chunk_count") if isinstance(details, dict) else None
        if (
            not isinstance(recorded_count, int)
            or isinstance(recorded_count, bool)
            or recorded_count < 0
        ):
            raise ValueError(f"atomic document={document_id} is missing chunk_count metadata")
        chunk_ids: set[str] = set()
        actual_count = 0
        for line in chunks_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            actual_count += 1
            chunk_ids.add(str(json.loads(line)["chunk_id"]))
        if recorded_count != actual_count:
            raise ValueError(
                f"atomic document={document_id} chunk_count drifted: "
                f"recorded={recorded_count}, actual={actual_count}"
            )
        failures: list[str] = []
        for evidence_id in sorted(referenced_by_document.get(document_id, set())):
            claimed = referenced_mappings.get(document_id, {}).get(evidence_id)
            if claimed is None:
                failures.append(f"evidence={evidence_id} document={document_id} missing_mapping")
                continue
            missing = [cid for cid in claimed if cid not in chunk_ids]
            if missing:
                failures.append(
                    f"evidence={evidence_id} document={document_id} missing_chunks={missing}"
                )
        if failures:
            raise ValueError("atomic chunk validation failed:\n  " + "\n  ".join(failures))
