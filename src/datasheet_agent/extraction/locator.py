"""Semantic domain classification and dual-path candidate recall (Reading + Retrieval)."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

from llama_index.core.schema import NodeWithScore

from datasheet_agent.domain import ElementType
from datasheet_agent.extraction.models import ParameterSpec, SectionDomain
from datasheet_agent.reading.catalog import SectionRecord
from datasheet_agent.reading.service import ReadingService, section_title_for
from datasheet_agent.retrieval.hybrid import RetrievalMode
from datasheet_agent.retrieval.service import SearchBatchQuery

logger = logging.getLogger(__name__)

_DOMAIN_RULES: list[tuple[SectionDomain, re.Pattern[str]]] = [
    (
        SectionDomain.ABSOLUTE_MAX_RATINGS,
        re.compile(
            r"absolute\s+max|maximum\s+ratings?|limiting\s+values?|stress\s+ratings?|"
            r"绝对最大额定|极限参数|最大额定值",
            re.IGNORECASE,
        ),
    ),
    (
        SectionDomain.RECOMMENDED_OPERATING,
        re.compile(
            r"recommended\s+operating|operating\s+conditions?|operating\s+range|"
            r"推荐工作条件|建议工作条件|工作条件",
            re.IGNORECASE,
        ),
    ),
    (
        SectionDomain.SWITCHING_TIMING,
        re.compile(
            r"switching\s+characteristics?|timing\s+requirements?|timing\s+characteristics?|"
            r"ac\s+electrical|dynamic\s+characteristics?|gate\s+charge|"
            r"时序特性|开关特性|动态特性",
            re.IGNORECASE,
        ),
    ),
    (
        SectionDomain.ELECTRICAL_CHARACTERISTICS,
        re.compile(
            r"electrical\s+characteristics?|dc\s+characteristics?|dc\s+electrical|"
            r"static\s+characteristics?|static\s+parameters?|on\s+characteristics?|"
            r"off\s+characteristics?|electrical\s+specifications?|specifications?|"
            r"electrical\s+parameters?|drain-source\s+diode|"
            r"电气特性|电性能|电气参数|规格参数|技术指标|直流参数",
            re.IGNORECASE,
        ),
    ),
    (
        SectionDomain.THERMAL_CHARACTERISTICS,
        re.compile(
            r"thermal\s+information|thermal\s+characteristics?|thermal\s+resistance|"
            r"thermal\s+metrics?|thermal\s+data|thermal\s+parameters?|package\s+thermal|"
            r"热特性|热阻|热信息|热参数",
            re.IGNORECASE,
        ),
    ),
    (
        SectionDomain.PIN_FUNCTIONS,
        re.compile(
            r"pin\s+config|pin\s+functions?|pin\s+description|pin\s+assignment|pinout|"
            r"terminal\s+functions?|引脚定义|管脚定义|引脚功能|引脚说明",
            re.IGNORECASE,
        ),
    ),
    (
        SectionDomain.PACKAGE_ORDERING,
        re.compile(
            r"ordering\s+information|package\s+information|package\s+outline|"
            r"package\s+mechanical|mechanical\s+data|mechanical\s+drawings?|"
            r"mechanical\s+specifications?|outline\s+dimensions?|package\s+dimensions?|"
            r"dimensions|封装信息|封装尺寸|封装外形|订购信息|订货信息|外形尺寸|机械尺寸|材质",
            re.IGNORECASE,
        ),
    ),
    (
        SectionDomain.APPLICATION_NOTES,
        re.compile(
            r"application|design\s+requirements?|capacitor\s+selection|layout\s+guidelines?|"
            r"functional\s+description|detailed\s+description|features|"
            r"(?:input\s+and\s+output\s+)?capacitor\s+requirements?|"
            r"应用说明|应用信息|电容选择|电容要求",
            re.IGNORECASE,
        ),
    ),
]

_ELEC_HEADER_HINTS = {
    "min",
    "typ",
    "max",
    "unit",
    "units",
    "test conditions",
    "conditions",
    "condition",
    "parameter",
    "symbol",
}
_ELEC_VALUE_HINTS = {"min", "typ", "max", "unit", "units"}
_ABS_MAX_HEADER_HINTS = {"limit", "limits", "rating", "ratings", "max rating"}
_HEADER_PUNCT_RE = re.compile(r"^[\s.,:;*()\[\]°℃]+|[\s.,:;*()\[\]°℃0-9]+$")


class RetrievalGateway(Protocol):
    async def search_batch(
        self,
        document_id: str,
        queries: list[SearchBatchQuery],
        *,
        mode: RetrievalMode = RetrievalMode.HYBRID,
        rerank: bool = True,
    ) -> list[list[NodeWithScore]]: ...


@dataclass(frozen=True)
class CandidateBlock:
    """One evidence-addressable chunk prepared for structured extraction."""

    chunk_id: str
    page: int | None
    section_id: str | None
    section_title: str | None
    section_domain: SectionDomain
    element_type: str
    text: str
    table_title: str | None = None
    column_headers: tuple[str, ...] = ()
    footnotes: tuple[str, ...] = ()
    source_path: str = "table_traversal"
    sequence: int = 0


@dataclass(frozen=True)
class CandidateBatch:
    """Token-bounded batch of candidate blocks belonging to one semantic domain."""

    section_domain: SectionDomain
    blocks: tuple[CandidateBlock, ...]
    target_parameter_keys: tuple[str, ...] = field(default_factory=tuple)


def _normalize_header_token(header: str) -> str:
    """Strip whitespace and trailing punctuation/footnote digits (e.g. 'MIN.' -> 'min')."""
    cleaned = _HEADER_PUNCT_RE.sub("", header.strip().lower())
    return re.sub(r"\s+", " ", cleaned)


def _match_domain_text(text: str) -> SectionDomain | None:
    if not text.strip():
        return None
    for domain, pattern in _DOMAIN_RULES:
        if pattern.search(text):
            return domain
    return None


def classify_section_domain(
    heading_path: Sequence[str],
    table_title: str | None = None,
    column_headers: Sequence[str] = (),
) -> SectionDomain:
    """Classify a section or table into a canonical datasheet semantic domain."""
    lower_headers = {
        token for header in column_headers if (token := _normalize_header_token(header))
    }

    # 1. Explicit table title always has highest authority.
    title_domain = _match_domain_text(table_title or "")
    if title_domain is not None:
        return title_domain

    # 2. Heading path rules (leaf heading first, then full path).
    heading_domain = _match_domain_text(heading_path[-1] if heading_path else "") or (
        _match_domain_text(" > ".join(heading_path))
    )

    # Rescue cross-page Electrical Characteristics tables mistakenly nested under an earlier
    # Absolute Maximum Ratings heading (Abs Max tables rarely have a 'Typ' column) or under
    # Recommended Operating Conditions (only when electrical 'Test Conditions' + 'Typ' appear
    # without an ROC 'Nom' column, avoiding misclassifying true ROC tables).
    if (
        heading_domain is SectionDomain.ABSOLUTE_MAX_RATINGS
        and "typ" in lower_headers
        and bool(lower_headers & {"min", "max"})
    ):
        return SectionDomain.ELECTRICAL_CHARACTERISTICS
    if (
        heading_domain is SectionDomain.RECOMMENDED_OPERATING
        and "typ" in lower_headers
        and "nom" not in lower_headers
        and bool(lower_headers & {"min", "max"})
        and bool(lower_headers & {"test conditions", "test condition", "conditions", "condition"})
    ):
        return SectionDomain.ELECTRICAL_CHARACTERISTICS

    if heading_domain is not None:
        return heading_domain

    # 3. Secondary heuristic from normalized table column headers (handles 'MIN.'/'TYP.'/'MAX.').
    if any("thermal" in h for h in lower_headers):
        return SectionDomain.THERMAL_CHARACTERISTICS
    if len(lower_headers & _ELEC_HEADER_HINTS) >= 2 and bool(lower_headers & _ELEC_VALUE_HINTS):
        return SectionDomain.ELECTRICAL_CHARACTERISTICS
    if bool(lower_headers & _ABS_MAX_HEADER_HINTS) and bool(
        lower_headers & {"symbol", "parameter", "unit", "units"}
    ):
        return SectionDomain.ABSOLUTE_MAX_RATINGS
    return SectionDomain.OTHER


_LATEX_CMD_RE = re.compile(r"\\(?:mathrm|text|mathbf|mathit|operatorname|rm)\b", re.IGNORECASE)
_LATEX_DECOR_RE = re.compile(r"[{}$\\`~]")
_COMPACT_STRIP_RE = re.compile(r"[\s_()\-{}~`$\\]+")
_SUBSCRIPT_UNDERSCORE_RE = re.compile(r"(?<=[a-z0-9])_(?=[a-z0-9(])")


def _clean_latex_for_matching(text: str) -> str:
    """Strip LaTeX formatting commands and braces while preserving word boundaries."""
    cleaned = _LATEX_CMD_RE.sub("", text.lower())
    cleaned = _LATEX_DECOR_RE.sub("", cleaned)
    return _SUBSCRIPT_UNDERSCORE_RE.sub("", cleaned)


def _spec_search_terms(specs: Sequence[ParameterSpec]) -> tuple[str, ...]:
    terms: list[str] = []
    for spec in specs:
        for symbol in spec.symbols:
            cleaned = symbol.strip().lower()
            if len(cleaned) >= 2:
                terms.append(cleaned)
        for alias in spec.aliases:
            cleaned = alias.strip().lower()
            if len(cleaned) >= 2:
                terms.append(cleaned)
        display = spec.display_name.strip().lower()
        if len(display) >= 2:
            terms.append(display)
    return tuple(dict.fromkeys(terms))


def _block_matches_terms(block: CandidateBlock, terms: Sequence[str]) -> bool:
    if not terms:
        return True
    haystack = " ".join(
        part
        for part in (
            block.text,
            block.table_title or "",
            block.section_title or "",
            " ".join(block.column_headers),
        )
        if part
    )
    cleaned_haystack = _clean_latex_for_matching(haystack)
    compact = _COMPACT_STRIP_RE.sub("", cleaned_haystack)
    for term in terms:
        cleaned_term = _clean_latex_for_matching(term)
        if not cleaned_term:
            continue
        if len(cleaned_term) >= 3 and cleaned_term in cleaned_haystack:
            return True
        compact_term = _COMPACT_STRIP_RE.sub("", cleaned_term)
        if len(compact_term) >= 3 and compact_term in compact:
            return True
        if len(compact_term) == 2 and re.search(
            rf"(?<![a-z0-9]){re.escape(compact_term)}(?![a-z0-9])", cleaned_haystack
        ):
            return True
    return False


class CandidateLocator:
    """Dual-path candidate collector: structured table/section traversal + hybrid retrieval."""

    def __init__(
        self,
        reading: ReadingService,
        retrieval: RetrievalGateway | None = None,
        *,
        batch_max_chars: int = 8_000,
        retrieval_limit_per_query: int = 8,
        max_sections_per_traversal: int = 40,
    ) -> None:
        self.reading = reading
        self.retrieval = retrieval
        self.batch_max_chars = batch_max_chars
        self.retrieval_limit_per_query = retrieval_limit_per_query
        self.max_sections_per_traversal = max_sections_per_traversal

    async def locate(
        self,
        document_id: str,
        specs: Sequence[ParameterSpec],
    ) -> list[CandidateBatch]:
        """Collect, enrich, deduplicate, and batch candidate blocks for target specs."""
        sections = await asyncio.to_thread(self._load_all_sections, document_id)
        blocks_by_id: dict[str, CandidateBlock] = {}

        # Path A: Structured section & table traversal via ReadingService.
        traversed = await asyncio.to_thread(self._traverse_sections, document_id, sections, specs)
        for block in traversed:
            blocks_by_id[block.chunk_id] = block

        # Path B: Hybrid retrieval supplement via RetrievalService (optional).
        if self.retrieval is not None:
            retrieved = await self._retrieve_supplement(document_id, specs)
            for block in retrieved:
                if block.chunk_id not in blocks_by_id:
                    blocks_by_id[block.chunk_id] = block

        # Fallback: if neither path matched anything (e.g. non-standard headings + no ES),
        # read leading table/text sections so extraction still sees the document.
        if not blocks_by_id and sections:
            fallback = await asyncio.to_thread(
                self._read_fallback_sections, document_id, sections[:12]
            )
            for block in fallback:
                blocks_by_id[block.chunk_id] = block

        ordered = sorted(blocks_by_id.values(), key=lambda item: (item.page or 0, item.sequence))
        return self._build_batches(ordered, specs)

    def _load_all_sections(self, document_id: str) -> list[SectionRecord]:
        sections: list[SectionRecord] = []
        cursor: str | None = None
        while True:
            page = self.reading.get_outline(document_id, cursor=cursor, limit=200)
            sections.extend(page.sections)
            if not page.truncated or page.next_cursor is None:
                break
            cursor = page.next_cursor
        return sections

    def _soft_row_matches(
        self,
        block: CandidateBlock,
        terms: Sequence[str],
        unrestricted_terms: Sequence[str],
        unrestricted_allows_abs_max: bool,
    ) -> bool:
        if block.element_type != ElementType.TABLE_ROW.value:
            return False
        if block.section_domain is SectionDomain.ABSOLUTE_MAX_RATINGS:
            return unrestricted_allows_abs_max and _block_matches_terms(block, unrestricted_terms)
        return _block_matches_terms(block, terms)

    def _traverse_sections(
        self,
        document_id: str,
        sections: Sequence[SectionRecord],
        specs: Sequence[ParameterSpec],
    ) -> list[CandidateBlock]:
        wanted_domains: set[SectionDomain] = set()
        unrestricted_specs: list[ParameterSpec] = []
        for spec in specs:
            if spec.allowed_domains:
                wanted_domains.update(spec.allowed_domains)
            else:
                unrestricted_specs.append(spec)
        any_unrestricted = bool(unrestricted_specs)
        unrestricted_allows_abs_max = any(
            SectionDomain.ABSOLUTE_MAX_RATINGS not in spec.excluded_domains
            for spec in unrestricted_specs
        )

        # Prioritize explicit domain matches and table-bearing OTHER sections before soft-table
        # rescue and prose-only OTHER sections so max_sections_per_traversal never starves spec
        # tables.
        primary: list[tuple[SectionRecord, SectionDomain, list[str], str]] = []
        secondary_other_tables: list[tuple[SectionRecord, SectionDomain, list[str], str]] = []
        secondary_soft_tables: list[tuple[SectionRecord, SectionDomain, list[str], str]] = []
        tertiary_other_prose: list[tuple[SectionRecord, SectionDomain, list[str], str]] = []

        other_wanted = SectionDomain.OTHER in wanted_domains
        for section in sections:
            domain = classify_section_domain(section.heading_path or (section.title,))
            has_tables = section.element_counts.get("table", 0) > 0
            text_count = section.element_counts.get("text", 0)

            if domain is not SectionDomain.OTHER and domain in wanted_domains:
                if domain in {
                    SectionDomain.APPLICATION_NOTES,
                    SectionDomain.PIN_FUNCTIONS,
                    SectionDomain.PACKAGE_ORDERING,
                    SectionDomain.THERMAL_CHARACTERISTICS,
                }:
                    el_types = ["table", "text"]
                else:
                    el_types = ["table", "text"] if text_count <= 20 else ["table"]
                primary.append((section, domain, el_types, "normal"))
            elif domain is SectionDomain.OTHER and has_tables:
                # Always inspect table-bearing OTHER sections so tables under non-standard headings
                # (e.g. 'P-Channel 30-V MOSFET', 'Notes') can be re-classified by headers/symbols.
                el_types = ["table", "text"] if (other_wanted and text_count <= 20) else ["table"]
                secondary_other_tables.append((section, domain, el_types, "normal"))
                if other_wanted and text_count > 20:
                    tertiary_other_prose.append((section, domain, ["text"], "keyword_only"))
            elif (
                has_tables
                and (domain is not SectionDomain.APPLICATION_NOTES or any_unrestricted)
                and any(domain not in spec.excluded_domains for spec in specs)
            ):
                # Soft preference for table-bearing sections outside wanted_domains (including
                # tables scanned on behalf of unrestricted free-form parameters by keyword hits).
                secondary_soft_tables.append((section, domain, ["table"], "soft_table"))
            elif domain is SectionDomain.OTHER and other_wanted:
                # Keep existing full-section pass for short OTHER sections (<= 15 text blocks),
                # and scan longer OTHER prose (e.g. Overview/Features) strictly by target keywords.
                mode = "normal" if text_count <= 15 else "keyword_only"
                tertiary_other_prose.append((section, domain, ["text"], mode))

        selected = (
            primary + secondary_other_tables + secondary_soft_tables + tertiary_other_prose
        )[: self.max_sections_per_traversal]
        terms = _spec_search_terms(specs)
        unrestricted_terms = _spec_search_terms(unrestricted_specs)
        blocks: list[CandidateBlock] = []
        for section, sec_domain, element_types, mode in selected:
            raw_blocks = self._read_section_blocks(document_id, section, sec_domain, element_types)
            if mode == "soft_table":
                # Keep blocks re-classified into a wanted domain, plus keyword-matched table rows
                # with +/-2 same-section neighbor context for multi-condition continuations.
                keep_indices: set[int] = set()
                for idx, block in enumerate(raw_blocks):
                    if block.section_domain in wanted_domains:
                        keep_indices.add(idx)
                    elif self._soft_row_matches(
                        block, terms, unrestricted_terms, unrestricted_allows_abs_max
                    ):
                        for neighbor in range(max(0, idx - 2), min(len(raw_blocks), idx + 3)):
                            if raw_blocks[neighbor].section_id == block.section_id:
                                keep_indices.add(neighbor)
                for idx in sorted(keep_indices):
                    blocks.append(raw_blocks[idx])
                continue
            if mode == "keyword_only":
                for block in raw_blocks:
                    if _block_matches_terms(block, terms):
                        blocks.append(block)
                continue
            keep_normal: set[int] = set()
            for idx, block in enumerate(raw_blocks):
                # Keep blocks in wanted domains; for blocks remaining in OTHER, filter by target
                # symbols/aliases unless belonging to a small OTHER-allowed spec section. For
                # unrestricted-only reclassified tables outside wanted_domains, filter by keyword.
                if block.section_domain is SectionDomain.OTHER:
                    if other_wanted and len(raw_blocks) <= 30 or _block_matches_terms(block, terms):
                        keep_normal.add(idx)
                elif block.section_domain in wanted_domains or not any_unrestricted:
                    keep_normal.add(idx)
                elif self._soft_row_matches(
                    block, terms, unrestricted_terms, unrestricted_allows_abs_max
                ):
                    for neighbor in range(max(0, idx - 2), min(len(raw_blocks), idx + 3)):
                        if raw_blocks[neighbor].section_id == block.section_id:
                            keep_normal.add(neighbor)
            for idx in sorted(keep_normal):
                blocks.append(raw_blocks[idx])
        return blocks

    async def locate_fallback(
        self,
        document_id: str,
        specs: Sequence[ParameterSpec],
        *,
        exclude_chunk_ids: set[str] | None = None,
    ) -> list[CandidateBatch]:
        """Stage-2 on-demand fallback scanning APPLICATION_NOTES / OTHER for unresolved specs."""
        if not specs:
            return []
        excluded = exclude_chunk_ids or set()
        sections = await asyncio.to_thread(self._load_all_sections, document_id)
        blocks_by_id: dict[str, CandidateBlock] = {}

        fallback_blocks = await asyncio.to_thread(
            self._traverse_fallback_sections, document_id, sections, specs, excluded
        )
        for block in fallback_blocks:
            blocks_by_id[block.chunk_id] = block

        if self.retrieval is not None:
            retrieved = await self._retrieve_supplement(document_id, specs)
            for block in retrieved:
                if block.chunk_id not in excluded and block.chunk_id not in blocks_by_id:
                    blocks_by_id[block.chunk_id] = block

        if not blocks_by_id:
            return []
        ordered = sorted(blocks_by_id.values(), key=lambda item: (item.page or 0, item.sequence))
        return self._build_batches(ordered, specs, allow_fallback_domains=True)

    def _traverse_fallback_sections(
        self,
        document_id: str,
        sections: Sequence[SectionRecord],
        specs: Sequence[ParameterSpec],
        exclude_chunk_ids: set[str],
    ) -> list[CandidateBlock]:
        """Scan APPLICATION_NOTES / OTHER / unvisited tables strictly around symbol/alias hits."""
        terms = _spec_search_terms(specs)
        any_unrestricted = any(not spec.allowed_domains for spec in specs)
        unrestricted_allows_abs_max = any(
            not spec.allowed_domains
            and SectionDomain.ABSOLUTE_MAX_RATINGS not in spec.excluded_domains
            for spec in specs
        )
        fallback_sections: list[tuple[SectionRecord, SectionDomain]] = []
        for section in sections:
            domain = classify_section_domain(section.heading_path or (section.title,))
            if (
                domain is SectionDomain.ABSOLUTE_MAX_RATINGS
                and not unrestricted_allows_abs_max
                and not any(domain in spec.allowed_domains for spec in specs)
            ):
                continue
            if all(domain in spec.excluded_domains for spec in specs):
                continue
            if domain in {
                SectionDomain.APPLICATION_NOTES,
                SectionDomain.OTHER,
                SectionDomain.PACKAGE_ORDERING,
                SectionDomain.RECOMMENDED_OPERATING,
            } or section.element_counts.get("table", 0) > 0:
                fallback_sections.append((section, domain))

        keep_whole_domains = {SectionDomain.APPLICATION_NOTES, SectionDomain.OTHER}
        if any_unrestricted:
            keep_whole_domains.update(
                {
                    SectionDomain.ELECTRICAL_CHARACTERISTICS,
                    SectionDomain.RECOMMENDED_OPERATING,
                    SectionDomain.THERMAL_CHARACTERISTICS,
                    SectionDomain.ABSOLUTE_MAX_RATINGS,
                }
            )

        blocks: list[CandidateBlock] = []
        for section, sec_domain in fallback_sections[: self.max_sections_per_traversal]:
            raw_blocks = self._read_section_blocks(
                document_id, section, sec_domain, ["table", "text"]
            )
            unseen_table_indices = [
                idx
                for idx, b in enumerate(raw_blocks)
                if b.chunk_id not in exclude_chunk_ids
                and b.element_type == ElementType.TABLE_ROW.value
            ]
            # Keep compact misfiled spec tables (<= 40 rows) under APPLICATION_NOTES / OTHER
            # whole, and for still-unresolved unrestricted specs also rescue compact core tables.
            keep_indices: set[int] = set()
            if sec_domain in keep_whole_domains and 1 <= len(unseen_table_indices) <= 40:
                keep_indices.update(unseen_table_indices)

            for idx, block in enumerate(raw_blocks):
                if block.chunk_id in exclude_chunk_ids:
                    continue
                if _block_matches_terms(block, terms):
                    for neighbor in range(max(0, idx - 2), min(len(raw_blocks), idx + 3)):
                        if (
                            raw_blocks[neighbor].section_id == block.section_id
                            and raw_blocks[neighbor].chunk_id not in exclude_chunk_ids
                        ):
                            keep_indices.add(neighbor)
            for idx in sorted(keep_indices):
                blocks.append(raw_blocks[idx])
        return blocks

    def _read_fallback_sections(
        self, document_id: str, sections: Sequence[SectionRecord]
    ) -> list[CandidateBlock]:
        blocks: list[CandidateBlock] = []
        for section in sections:
            domain = classify_section_domain(section.heading_path or (section.title,))
            blocks.extend(
                self._read_section_blocks(document_id, section, domain, ["table", "text"])
            )
        return blocks

    def _read_section_blocks(
        self,
        document_id: str,
        section: SectionRecord,
        section_domain: SectionDomain,
        element_types: list[str] | None,
    ) -> list[CandidateBlock]:
        blocks: list[CandidateBlock] = []
        cursor: str | None = None
        while True:
            page = self.reading.read_sections(
                document_id,
                section_ids=[section.section_id],
                element_types=element_types,
                cursor=cursor,
                limit=100,
            )
            for item in page.blocks:
                chunk = item.chunk
                refined_domain = classify_section_domain(
                    chunk.heading_path or section.heading_path,
                    table_title=chunk.table_title,
                    column_headers=chunk.column_headers,
                )
                effective_domain = (
                    refined_domain if refined_domain is not SectionDomain.OTHER else section_domain
                )
                blocks.append(
                    CandidateBlock(
                        chunk_id=chunk.chunk_id,
                        page=chunk.page,
                        section_id=section.section_id,
                        section_title=section_title_for(section),
                        section_domain=effective_domain,
                        element_type=chunk.element_type.value,
                        text=chunk.row_text or chunk.text,
                        table_title=chunk.table_title,
                        column_headers=tuple(chunk.column_headers),
                        footnotes=tuple(chunk.footnotes),
                        source_path="table_traversal",
                        sequence=item.entry.seq,
                    )
                )
            if not page.truncated or page.next_cursor is None:
                break
            cursor = page.next_cursor
        return blocks

    async def _retrieve_supplement(
        self,
        document_id: str,
        specs: Sequence[ParameterSpec],
    ) -> list[CandidateBlock]:
        assert self.retrieval is not None
        queries: list[SearchBatchQuery] = []
        for spec in specs:
            terms = [spec.display_name, *spec.symbols[:3], *spec.aliases[:3]]
            query_text = " ".join(dict.fromkeys(term.strip() for term in terms if term.strip()))
            queries.append(
                SearchBatchQuery(
                    query_id=spec.key,
                    question=query_text or spec.key,
                    limit=self.retrieval_limit_per_query,
                )
            )

        collected_chunk_ids: list[str] = []
        # RetrievalService.search_batch accepts batches cleanly; keep <= 8 per batch.
        for offset in range(0, len(queries), 8):
            chunk_queries = queries[offset : offset + 8]
            try:
                results = await self.retrieval.search_batch(
                    document_id,
                    chunk_queries,
                    mode=RetrievalMode.HYBRID,
                    rerank=True,
                )
            except Exception:
                logger.warning(
                    "hybrid retrieval supplement failed; continuing with table traversal only",
                    extra={"document_id": document_id},
                    exc_info=True,
                )
                break
            for nodes in results:
                for node in nodes:
                    collected_chunk_ids.append(node.node.node_id)

        unique_ids = list(dict.fromkeys(collected_chunk_ids))
        if not unique_ids:
            return []
        return await asyncio.to_thread(self._enrich_retrieved_chunks, document_id, unique_ids)

    def _enrich_retrieved_chunks(
        self, document_id: str, chunk_ids: Sequence[str]
    ) -> list[CandidateBlock]:
        blocks: list[CandidateBlock] = []
        for chunk_id in chunk_ids:
            try:
                detail = self.reading.get_evidence(chunk_id, expected_document_id=document_id)
            except Exception:
                continue
            chunk = detail.chunk
            headers = (
                tuple(detail.table.column_headers)
                if detail.table is not None
                else tuple(chunk.column_headers)
            )
            table_title = (
                detail.table.table_title if detail.table is not None else chunk.table_title
            )
            footnotes = (
                tuple(detail.table.footnotes)
                if detail.table is not None
                else tuple(chunk.footnotes)
            )
            domain = classify_section_domain(
                chunk.heading_path or (detail.section.heading_path if detail.section else ()),
                table_title=table_title,
                column_headers=headers,
            )
            blocks.append(
                CandidateBlock(
                    chunk_id=chunk.chunk_id,
                    page=chunk.page,
                    section_id=detail.section.section_id if detail.section else None,
                    section_title=section_title_for(detail.section),
                    section_domain=domain,
                    element_type=chunk.element_type.value,
                    text=chunk.row_text or chunk.text
                    if chunk.element_type is ElementType.TABLE_ROW
                    else chunk.text,
                    table_title=table_title,
                    column_headers=headers,
                    footnotes=footnotes,
                    source_path="hybrid_retrieval",
                    sequence=detail.entry.seq,
                )
            )
        return blocks

    def _prune_oversized_domain_blocks(
        self,
        domain_blocks: Sequence[CandidateBlock],
        eligible_specs: Sequence[ParameterSpec],
    ) -> list[CandidateBlock]:
        """When a domain exceeds one batch budget, keep symbol/alias hits plus +/-2 row context."""
        total_chars = sum(
            len(b.text) + sum(len(h) for h in b.column_headers) + 120 for b in domain_blocks
        )
        if total_chars <= self.batch_max_chars:
            return list(domain_blocks)
        terms = _spec_search_terms(eligible_specs)
        if not terms:
            pruned = list(domain_blocks)
        else:
            keep_indices: set[int] = set()
            for idx, block in enumerate(domain_blocks):
                if block.source_path == "hybrid_retrieval" or _block_matches_terms(block, terms):
                    for neighbor in range(max(0, idx - 2), min(len(domain_blocks), idx + 3)):
                        if domain_blocks[neighbor].section_id == block.section_id:
                            keep_indices.add(neighbor)
            pruned = [domain_blocks[idx] for idx in sorted(keep_indices)] if keep_indices else list(
                domain_blocks
            )

        # Hard cap APPLICATION_NOTES prose to at most 2 batches so dense mentions of common terms
        # (e.g. COUT/CIN across 20 pages of layout/design text) never explode LLM latency.
        max_app_chars = self.batch_max_chars * 2
        if (
            pruned
            and pruned[0].section_domain is SectionDomain.APPLICATION_NOTES
            and sum(len(b.text) + sum(len(h) for h in b.column_headers) + 120 for b in pruned)
            > max_app_chars
        ):
            scored: list[tuple[int, int, int]] = []
            for idx, block in enumerate(pruned):
                block_chars = len(block.text) + sum(len(h) for h in block.column_headers) + 120
                if block.element_type == ElementType.TABLE_ROW.value:
                    tier = 0
                elif block.source_path == "hybrid_retrieval":
                    tier = 1
                else:
                    title_block = CandidateBlock(
                        chunk_id=block.chunk_id,
                        page=block.page,
                        section_id=block.section_id,
                        section_title=block.section_title,
                        section_domain=block.section_domain,
                        element_type=block.element_type,
                        text=block.section_title or "",
                    )
                    direct_hit = _block_matches_terms(block, terms)
                    if direct_hit and _block_matches_terms(title_block, terms):
                        tier = 2
                    elif direct_hit:
                        tier = 3
                    else:
                        tier = 4
                scored.append((tier, idx, block_chars))
            scored.sort(key=lambda item: (item[0], item[1]))
            selected_indices: list[int] = []
            used_chars = 0
            for _, idx, block_chars in scored:
                if selected_indices and used_chars + block_chars > max_app_chars:
                    continue
                selected_indices.append(idx)
                used_chars += block_chars
            return [pruned[idx] for idx in sorted(selected_indices)]
        return pruned

    def _build_batches(
        self,
        blocks: Sequence[CandidateBlock],
        specs: Sequence[ParameterSpec],
        *,
        allow_fallback_domains: bool = False,
    ) -> list[CandidateBatch]:
        by_domain: dict[SectionDomain, list[CandidateBlock]] = {}
        for block in blocks:
            by_domain.setdefault(block.section_domain, []).append(block)

        batches: list[CandidateBatch] = []
        for domain, domain_blocks in by_domain.items():
            # Directly eligible parameters permitted in this semantic domain.
            direct_specs = [
                spec
                for spec in specs
                if domain not in spec.excluded_domains
                and (
                    not spec.allowed_domains
                    or domain in spec.allowed_domains
                    or domain is SectionDomain.OTHER
                    or (
                        allow_fallback_domains
                        and domain is not SectionDomain.ABSOLUTE_MAX_RATINGS
                    )
                )
            ]
            direct_keys = {spec.key for spec in direct_specs}

            # Table-block soft preference: if a non-excluded, non-AbsMax table row matches a
            # parameter's symbols/aliases (e.g. MinerU missed an Electrical heading under ROC),
            # include that parameter as a soft candidate instead of hard-dropping the table.
            soft_specs: list[ParameterSpec] = []
            if domain is not SectionDomain.ABSOLUTE_MAX_RATINGS and not allow_fallback_domains:
                table_blocks = [
                    b for b in domain_blocks if b.element_type == ElementType.TABLE_ROW.value
                ]
                if table_blocks:
                    for spec in specs:
                        if spec.key in direct_keys or domain in spec.excluded_domains:
                            continue
                        spec_terms = _spec_search_terms([spec])
                        if any(_block_matches_terms(b, spec_terms) for b in table_blocks):
                            soft_specs.append(spec)

            eligible_specs = [*direct_specs, *soft_specs]
            if not eligible_specs:
                continue

            working_blocks: Sequence[CandidateBlock] = domain_blocks
            if not direct_specs and soft_specs:
                soft_terms = _spec_search_terms(soft_specs)
                keep_indices: set[int] = set()
                for idx, block in enumerate(domain_blocks):
                    if block.element_type == ElementType.TABLE_ROW.value and _block_matches_terms(
                        block, soft_terms
                    ):
                        for neighbor in range(max(0, idx - 2), min(len(domain_blocks), idx + 3)):
                            if domain_blocks[neighbor].section_id == block.section_id:
                                keep_indices.add(neighbor)
                if not keep_indices:
                    continue
                working_blocks = [domain_blocks[idx] for idx in sorted(keep_indices)]

            eligible_keys = tuple(spec.key for spec in eligible_specs)
            filtered_blocks = self._prune_oversized_domain_blocks(working_blocks, eligible_specs)

            current: list[CandidateBlock] = []
            current_chars = 0
            for block in filtered_blocks:
                block_chars = len(block.text) + sum(len(h) for h in block.column_headers) + 120
                if current and current_chars + block_chars > self.batch_max_chars:
                    batches.append(
                        CandidateBatch(
                            section_domain=domain,
                            blocks=tuple(current),
                            target_parameter_keys=eligible_keys,
                        )
                    )
                    current = []
                    current_chars = 0
                current.append(block)
                current_chars += block_chars
            if current:
                batches.append(
                    CandidateBatch(
                        section_domain=domain,
                        blocks=tuple(current),
                        target_parameter_keys=eligible_keys,
                    )
                )
        return batches
