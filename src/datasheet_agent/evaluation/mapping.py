from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import yaml

from datasheet_agent.domain import Chunk
from datasheet_agent.evaluation.models import EvidenceMap, GoldenDataset
from datasheet_agent.ingestion.repository import DocumentRepository

MAPPING_SCHEMA_VERSION = "1.0"
NORMALIZER_VERSION = "datasheet-normalizer-v1"
_NUMBER = re.compile(r"(?<![a-z])(?:0x[0-9a-f]+|\d+(?:\.\d+)?)(?![a-z])", re.I)
_MARKUP = re.compile(r"<[^>]+>|[\\$`*_#{}|]")
_NON_WORD = re.compile(r"[^\w.µμ°±≤≥<>=-]+", re.UNICODE)


@dataclass(frozen=True)
class Candidate:
    chunk_id: str
    score: float
    numbers_complete: bool
    element_type: str
    page: int | None
    heading_path: list[str]
    text: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "score": self.score,
            "numbers_complete": self.numbers_complete,
            "element_type": self.element_type,
            "page": self.page,
            "heading_path": self.heading_path,
            "text": self.text,
        }


def canonicalize(value: str) -> str:
    text = unicodedata.normalize("NFKC", value).casefold()
    text = text.replace("µ", "μ").replace("–", "-").replace("—", "-")
    text = text.replace("\\_", "_").replace("\\times", "x")
    text = _MARKUP.sub("", text)
    return _NON_WORD.sub("", text)


def load_chunks(path: Path) -> list[Chunk]:
    chunks: list[Chunk] = []
    with path.open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            try:
                chunks.append(Chunk.model_validate_json(line))
            except ValueError as exc:
                raise ValueError(f"invalid chunk JSONL at {path}:{line_number}") from exc
    return chunks


def _ngrams(text: str, size: int = 3) -> set[str]:
    return {text[index : index + size] for index in range(max(0, len(text) - size + 1))}


def _score(quote: str, section: str, chunk: Chunk) -> tuple[float, bool]:
    query = canonicalize(quote)
    target = canonicalize(chunk.retrieval_text)
    query_numbers = set(_NUMBER.findall(query))
    target_numbers = set(_NUMBER.findall(target))
    numbers_complete = query_numbers <= target_numbers
    if query and (query in target or target in query):
        base = 1.0
    else:
        sequence = SequenceMatcher(None, query, target).ratio()
        left, right = _ngrams(query), _ngrams(target)
        ngram = len(left & right) / len(left) if left else 0.0
        base = 0.65 * sequence + 0.35 * ngram
    heading = canonicalize(" ".join(chunk.heading_path))
    section_score = SequenceMatcher(None, canonicalize(section), heading).ratio() if heading else 0
    score = min(1.0, base * 0.9 + section_score * 0.1)
    if query_numbers and not numbers_complete:
        score *= 0.65
    return score, numbers_complete


def generate_candidate_packet(
    dataset: GoldenDataset,
    repository: DocumentRepository,
    *,
    candidate_limit: int = 8,
) -> dict[str, Any]:
    documents: dict[str, dict[str, Any]] = {}
    evidence_rows: list[dict[str, Any]] = []
    chunks_by_document: dict[str, list[Chunk]] = {}

    for case in dataset.cases:
        if not case.runnable:
            continue
        if case.document_id not in chunks_by_document:
            document = repository.get_document(case.document_id)
            if (
                document is None
                or document.chunks_path is None
                or not document.chunks_path.is_file()
            ):
                raise ValueError(f"document is not indexed: {case.document_id}")
            chunks = load_chunks(document.chunks_path)
            chunks_by_document[case.document_id] = chunks
            content = document.chunks_path.read_bytes()
            documents[case.document_id] = {
                "source_sha256": document.sha256,
                "chunks_sha256": hashlib.sha256(content).hexdigest(),
                "chunk_count": len(chunks),
            }
        chunks = chunks_by_document[case.document_id]
        for evidence in case.evidence:
            candidates = sorted(
                (
                    Candidate(
                        chunk_id=chunk.chunk_id,
                        score=round(score, 6),
                        numbers_complete=numbers_complete,
                        element_type=chunk.element_type.value,
                        page=chunk.page,
                        heading_path=chunk.heading_path,
                        text=chunk.retrieval_text,
                    )
                    for chunk in chunks
                    for score, numbers_complete in [_score(evidence.quote, evidence.section, chunk)]
                ),
                key=lambda item: item.score,
                reverse=True,
            )[:candidate_limit]
            exact = [candidate for candidate in candidates if candidate.score >= 0.995]
            evidence_rows.append(
                {
                    "case_id": case.id,
                    "evidence_id": evidence.evidence_id,
                    "document_id": case.document_id,
                    "type": evidence.type,
                    "section": evidence.section,
                    "quote": evidence.quote,
                    "quote_sha256": hashlib.sha256(evidence.quote.encode()).hexdigest(),
                    "auto_status": "auto_exact" if len(exact) == 1 else "needs_review",
                    "auto_chunk_ids": [exact[0].chunk_id] if len(exact) == 1 else [],
                    "candidates": [candidate.as_dict() for candidate in candidates],
                }
            )
    return {
        "schema_version": MAPPING_SCHEMA_VERSION,
        "normalizer_version": NORMALIZER_VERSION,
        "documents": documents,
        "evidence": evidence_rows,
    }


def build_reviewed_evidence_map(
    dataset: GoldenDataset,
    repository: DocumentRepository,
    review: dict[str, Any],
) -> EvidenceMap:
    """Validate reviewed IDs against current artifacts and bind their fingerprints."""
    raw_decisions = review.get("decisions")
    if not isinstance(raw_decisions, dict):
        raise ValueError("review decisions must be an evidence_id-keyed mapping")
    expected = {
        evidence.evidence_id: (case.document_id, evidence.quote)
        for case in dataset.cases
        if case.runnable
        for evidence in case.evidence
    }
    missing = sorted(set(expected) - set(raw_decisions))
    unexpected = sorted(set(raw_decisions) - set(expected))
    if missing or unexpected:
        raise ValueError(f"review coverage mismatch: missing={missing}, unexpected={unexpected}")

    documents: dict[str, dict[str, Any]] = {}
    chunk_ids_by_document: dict[str, set[str]] = {}
    for document_id, _ in expected.values():
        if document_id in documents:
            continue
        document = repository.get_document(document_id)
        if document is None or document.chunks_path is None or not document.chunks_path.is_file():
            raise ValueError(f"document is not indexed: {document_id}")
        content = document.chunks_path.read_bytes()
        chunks = load_chunks(document.chunks_path)
        chunk_ids_by_document[document_id] = {chunk.chunk_id for chunk in chunks}
        documents[document_id] = {
            "source_sha256": document.sha256,
            "chunks_sha256": hashlib.sha256(content).hexdigest(),
            "chunk_count": len(chunks),
            "normalizer_version": NORMALIZER_VERSION,
        }

    entries: list[dict[str, Any]] = []
    reviewer = str(review.get("reviewer") or "AI review")
    status = str(review.get("status") or "ai_verified")
    for evidence_id, (document_id, quote) in expected.items():
        raw_chunk_ids = raw_decisions[evidence_id]
        if not isinstance(raw_chunk_ids, list) or not raw_chunk_ids:
            raise ValueError(f"review decision requires chunk IDs: {evidence_id}")
        chunk_ids = [str(chunk_id) for chunk_id in raw_chunk_ids]
        unknown = sorted(set(chunk_ids) - chunk_ids_by_document[document_id])
        if unknown:
            raise ValueError(f"unknown chunks for {evidence_id}: {unknown}")
        entries.append(
            {
                "evidence_id": evidence_id,
                "document_id": document_id,
                "chunk_ids": chunk_ids,
                "status": status,
                "method": "ai_reviewed_source_match",
                "quote_sha256": hashlib.sha256(quote.encode()).hexdigest(),
                "reviewer": reviewer,
            }
        )
    return EvidenceMap.model_validate(
        {"schema_version": "1.0", "documents": documents, "evidence": entries}
    )


def write_yaml(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        yaml.safe_dump(payload, allow_unicode=True, sort_keys=False, width=120),
        encoding="utf-8",
    )
    temporary.replace(path)


def load_mapping(path: Path) -> dict[str, Any]:
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("schema_version") != MAPPING_SCHEMA_VERSION:
        raise ValueError("unsupported evidence mapping schema")
    return payload


def mapping_fingerprint(payload: dict[str, Any]) -> str:
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode()).hexdigest()
