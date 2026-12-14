"""Deterministic multi-datasheet comparison: same-component verify & cross-device matrix."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from datasheet_agent.domain import Document
from datasheet_agent.extraction.models import (
    AlignmentStatus,
    ComparisonCell,
    ComparisonDocumentMeta,
    ComparisonMode,
    ConflictDetail,
    DocumentExtractionResult,
    ExtractedParameterFact,
    ExtractionStatus,
    ParameterAlignmentRow,
    ParameterComparisonResult,
    ParameterSpec,
)
from datasheet_agent.extraction.normalizer import (
    _values_equivalent,
    comparison_condition_key,
    comparison_condition_map,
)

# Primary electrical / pin-side condition keys used for compatible-scope fallback alignment
# when secondary keys (e.g. TA vs TJ or omitted temperature) differ slightly across vendors.
_PRIMARY_SCOPE_KEYS = frozenset({"SIDE", "ID", "VGS", "IOUT", "IOH", "IOL", "V_SUPPLY", "VIN"})


def _format_fact_summary(fact: ExtractedParameterFact) -> str:
    if fact.status is not ExtractionStatus.FOUND:
        return str(fact.status.value)
    nv = fact.normalized_values
    parts: list[str] = []
    for label, num_attr, expr_attr in (
        ("min", "min", "expression_min"),
        ("typ", "typ", "expression_typ"),
        ("max", "max", "expression_max"),
        ("nom", "nominal", "expression_nominal"),
    ):
        num = getattr(nv, num_attr, None)
        expr = getattr(nv, expr_attr, None)
        assert num is None or isinstance(num, (int, float))
        expr_text = expr if isinstance(expr, str) else None
        if num is not None:
            parts.append(f"{label}={num:g}")
        elif expr_text:
            parts.append(f"{label}={expr_text}")
    value_str = ", ".join(parts) if parts else "-"
    unit = nv.unit or fact.raw_values.unit or ""
    if unit:
        value_str = f"{value_str} {unit}"
    if fact.conditions:
        cond = ", ".join(f"{k}={v}" for k, v in fact.conditions.items())
        return f"{value_str} ({cond})"
    if fact.raw_condition_text:
        return f"{value_str} ({fact.raw_condition_text})"
    return value_str


def _facts_differ_in_bucket(doc_map: dict[str, list[ExtractedParameterFact]]) -> bool:
    doc_ids = list(doc_map)
    baseline_facts = doc_map[doc_ids[0]]
    for other_doc in doc_ids[1:]:
        other_facts = doc_map[other_doc]
        if not any(
            _values_equivalent(
                base.normalized_values, candidate.normalized_values, alias_power_rails=True
            )
            for base in baseline_facts
            for candidate in other_facts
        ):
            return True
    return False


def _make_conflict_detail(
    *,
    spec: ParameterSpec,
    cond_key: str,
    doc_map: dict[str, list[ExtractedParameterFact]],
) -> ConflictDetail:
    doc_values = {
        did: " ; ".join(_format_fact_summary(f) for f in fs) for did, fs in doc_map.items()
    }
    ev_chunks = {
        did: list(dict.fromkeys(ev.chunk_id for f in fs for ev in f.evidence))
        for did, fs in doc_map.items()
    }
    return ConflictDetail(
        parameter_key=spec.key,
        condition_key=cond_key,
        description=f"参数 {spec.key} 在等价条件 ({cond_key}) 下多份手册数值不一致",
        document_values=doc_values,
        evidence_chunk_ids=ev_chunks,
    )


class ComparisonService:
    """Pure deterministic aggregator for multi-document parameter verification and matrices."""

    def compare(
        self,
        *,
        mode: ComparisonMode,
        specs: Sequence[ParameterSpec],
        documents: Sequence[Document],
        extraction_results: Sequence[DocumentExtractionResult],
        profile_id: str | None = None,
    ) -> ParameterComparisonResult:
        doc_by_id = {doc.document_id: doc for doc in documents}
        result_by_doc = {res.document_id: res for res in extraction_results}

        doc_metas = [
            ComparisonDocumentMeta(
                document_id=res.document_id,
                source_name=res.source_name
                or (doc_by_id[res.document_id].source_name if res.document_id in doc_by_id else ""),
                component_code=res.component_code
                or (
                    doc_by_id[res.document_id].component_code
                    if res.document_id in doc_by_id
                    else None
                ),
                revision=res.revision
                or (doc_by_id[res.document_id].revision if res.document_id in doc_by_id else None),
                artifact_version=res.artifact_version,
                manufacturer=(
                    doc_by_id[res.document_id].manufacturer
                    if res.document_id in doc_by_id
                    else None
                ),
                mpn=list(doc_by_id[res.document_id].mpn) if res.document_id in doc_by_id else [],
            )
            for res in extraction_results
        ]

        rows: list[ParameterAlignmentRow] = []
        all_conflicts: list[ConflictDetail] = []
        warnings: list[str] = []

        for res in extraction_results:
            if res.error:
                warnings.append(f"document {res.document_id} extraction error: {res.error}")

        for spec in specs:
            cells: list[ComparisonCell] = []
            missing_docs: list[str] = []
            found_by_doc: dict[str, list[ExtractedParameterFact]] = {}

            for meta in doc_metas:
                res = result_by_doc[meta.document_id]
                param_facts = [fact for fact in res.facts if fact.parameter_key == spec.key]
                found_facts = [
                    fact for fact in param_facts if fact.status is ExtractionStatus.FOUND
                ]
                if found_facts:
                    found_by_doc[meta.document_id] = found_facts
                    cell_status = ExtractionStatus.FOUND
                    summary = " ; ".join(_format_fact_summary(fact) for fact in found_facts)
                else:
                    missing_docs.append(meta.document_id)
                    cell_status = (
                        param_facts[0].status if param_facts else ExtractionStatus.NOT_FOUND
                    )
                    summary = cell_status.value
                cells.append(
                    ComparisonCell(
                        document_id=meta.document_id,
                        source_name=meta.source_name,
                        status=cell_status,
                        facts=param_facts,
                        summary_text=summary,
                    )
                )

            alignment_status, row_conflicts, row_summary = self._evaluate_alignment(
                spec=spec,
                found_by_doc=found_by_doc,
                total_docs=len(doc_metas),
                mode=mode,
            )
            all_conflicts.extend(row_conflicts)
            stats = self._compute_stats(
                spec=spec, found_by_doc=found_by_doc, total_docs=len(doc_metas)
            )
            rows.append(
                ParameterAlignmentRow(
                    parameter_key=spec.key,
                    parameter_name=spec.display_name,
                    canonical_unit=spec.canonical_unit,
                    alignment_status=alignment_status,
                    summary=row_summary,
                    cells=cells,
                    conflicts=row_conflicts,
                    missing_document_ids=missing_docs,
                    stats=stats,
                )
            )

        return ParameterComparisonResult(
            mode=mode,
            profile_id=profile_id,
            parameter_keys=[spec.key for spec in specs],
            documents=doc_metas,
            rows=rows,
            conflicts=all_conflicts,
            warnings=warnings,
        )

    def _evaluate_alignment(
        self,
        *,
        spec: ParameterSpec,
        found_by_doc: dict[str, list[ExtractedParameterFact]],
        total_docs: int,
        mode: ComparisonMode,
    ) -> tuple[AlignmentStatus, list[ConflictDetail], str]:
        if not found_by_doc:
            return AlignmentStatus.ALL_MISSING, [], "所有对比手册均未找到该参数。"

        # Pass 1: Bucket found facts by canonical key-condition map (ignoring irrelevant noise).
        by_condition: dict[str, dict[str, list[ExtractedParameterFact]]] = {}
        cond_maps: dict[str, list[tuple[ExtractedParameterFact, dict[str, str]]]] = {}
        for doc_id, facts in found_by_doc.items():
            pairs: list[tuple[ExtractedParameterFact, dict[str, str]]] = []
            for fact in facts:
                cmap = comparison_condition_map(spec, fact.conditions, fact.raw_condition_text)
                cond_key = comparison_condition_key(spec, fact.conditions, fact.raw_condition_text)
                by_condition.setdefault(cond_key, {}).setdefault(doc_id, []).append(fact)
                pairs.append((fact, cmap))
            cond_maps[doc_id] = pairs

        conflicts: list[ConflictDetail] = []
        shared_condition_matched = False

        for cond_key, doc_map in by_condition.items():
            if len(doc_map) < 2:
                continue
            shared_condition_matched = True
            if _facts_differ_in_bucket(doc_map):
                conflicts.append(
                    _make_conflict_detail(spec=spec, cond_key=cond_key, doc_map=doc_map)
                )

        # Pass 2: When exact key-condition buckets did not overlap (e.g. one vendor omits TA or
        # uses TJ=25C vs TA=25C under the same ID=250uA / SIDE=A), try primary-scope alignment
        # while NEVER merging facts whose overlapping condition keys disagree (e.g. 100mA vs 500mA).
        if not conflicts and len(found_by_doc) >= 2 and not shared_condition_matched:
            primary_buckets: dict[str, dict[str, list[ExtractedParameterFact]]] = {}
            for doc_id, pairs in cond_maps.items():
                for fact, cmap in pairs:
                    primary_items = [
                        (k, cmap[k]) for k in sorted(cmap) if k in _PRIMARY_SCOPE_KEYS
                    ]
                    if primary_items:
                        pkey = ";".join(f"{k}={v}" for k, v in primary_items)
                        primary_buckets.setdefault(pkey, {}).setdefault(doc_id, []).append(fact)

            for pkey, doc_map in primary_buckets.items():
                if len(doc_map) < 2:
                    continue
                shared_condition_matched = True
                if _facts_differ_in_bucket(doc_map):
                    conflicts.append(
                        _make_conflict_detail(spec=spec, cond_key=pkey, doc_map=doc_map)
                    )

        # Pass 3: Subset fallback when at least one doc has no key-conditions ("default") and
        # no conflicting overlapping key exists (e.g. crystal ESR where one vendor notes TA=25C).
        if not conflicts and len(found_by_doc) >= 2 and not shared_condition_matched:
            has_unscoped_doc = any(
                any(not cmap for _, cmap in pairs) for pairs in cond_maps.values()
            )
            if has_unscoped_doc:
                all_map = {doc_id: facts for doc_id, facts in found_by_doc.items()}
                shared_condition_matched = True
                if _facts_differ_in_bucket(all_map):
                    conflicts.append(
                        _make_conflict_detail(spec=spec, cond_key="default", doc_map=all_map)
                    )

        if conflicts:
            summary = (
                f"检测到 {len(conflicts)} 处同条件数值冲突。"
                if mode is ComparisonMode.SAME_COMPONENT_VERIFY
                else f"跨型号同条件存在 {len(conflicts)} 组数值差异。"
            )
            return AlignmentStatus.CONFLICT, conflicts, summary

        if len(found_by_doc) < total_docs:
            return (
                AlignmentStatus.PARTIAL_MISSING,
                [],
                f"{len(found_by_doc)}/{total_docs} 份手册提取到该参数，其余手册缺失。",
            )

        if len(found_by_doc) >= 2 and not shared_condition_matched:
            return (
                AlignmentStatus.CONDITIONAL_DIFFERENCE,
                [],
                "各手册均包含该参数，但测试条件不同，请结合条件分别对比。",
            )

        return AlignmentStatus.CONSISTENT, [], "各手册在等价条件下归一化数值一致。"

    @staticmethod
    def _compute_stats(
        *,
        spec: ParameterSpec,
        found_by_doc: dict[str, list[ExtractedParameterFact]],
        total_docs: int,
    ) -> dict[str, Any]:
        mins: list[float] = []
        typs: list[float] = []
        maxs: list[float] = []
        noms: list[float] = []
        for facts in found_by_doc.values():
            for fact in facts:
                nv = fact.normalized_values
                if nv.min is not None:
                    mins.append(nv.min)
                if nv.typ is not None:
                    typs.append(nv.typ)
                if nv.max is not None:
                    maxs.append(nv.max)
                if nv.nominal is not None:
                    noms.append(nv.nominal)
        stats: dict[str, Any] = {
            "covered_documents": len(found_by_doc),
            "total_documents": total_docs,
            "canonical_unit": spec.canonical_unit,
        }
        if mins:
            stats["min_lowest"] = min(mins)
            stats["min_highest"] = max(mins)
        if typs:
            stats["typ_lowest"] = min(typs)
            stats["typ_highest"] = max(typs)
        if maxs:
            stats["max_lowest"] = min(maxs)
            stats["max_highest"] = max(maxs)
        if noms:
            stats["nominal_lowest"] = min(noms)
            stats["nominal_highest"] = max(noms)
        return stats
