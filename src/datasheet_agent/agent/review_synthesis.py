"""Render ready review results into an evidence-backed comparison."""

import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from typing import Any

from datasheet_agent.agent.compare_key import comparison_key, layout_candidate
from datasheet_agent.agent.review_models import Evidence, Item

_PARAMETER = re.compile(r"(?<![A-Za-z0-9_])(VIH|VIL|VOH|VOL)(?![A-Za-z0-9_])", re.I)
_TOPICS = re.compile(
    r"电平转[换移]|电平移动|开漏|open[- ]drain|(?<![A-Za-z])OD(?![A-Za-z])|方向|\bDIR\b|引脚|管脚",
    re.I,
)
_STATUS = {
    "not_found": "本轮未查到，暂无法比较",
    "not_applicable": "不适用",
    "ambiguous": "待确认",
    "failed": "查证失败",
}

ANSWER_FORMAT_PROMPT = (
    "多手册回答遵循共同结论、差异项、不可直接比较、未完成项的顺序，仅显示有内容的部分。"
    "共同参数值只说一次；差异明确对应厂家和完整型号，保留单位、Min/Typ/Max和工况。"
    "只使用本次来源给出的厂家和型号；缺失时注明厂家未注明或型号未确认，不从文件名猜型号。"
    "条件、单位或数值属性不同不能直接判相同或不同；缺项、歧义与执行失败分别保留，不填0。"
    "引用可用页码和真实来源ID，不编页码，不省略原有chunk_id引用协议。单册简单问题直接回答。"
    "该规则约束最终展示，内部计划/查证/合成工具仍按原Schema提交，不为排版增加查询项。"
)


def target_names(
    items: Iterable[Item], documents: Iterable[Mapping[str, Any]] = ()
) -> tuple[str, str]:
    """展示身份来自元数据；不修改Item.target或依赖/推导所用的原始型号。"""
    by_doc = {d["document_id"]: d for d in documents}
    labels: dict[str, None] = {}
    unknown: dict[str, None] = {}
    for item in items:
        for model in item.target.split("、"):
            brands = dict.fromkeys(
                source["brand_name"].strip()
                for doc_id in item.document_ids
                for source in by_doc.get(doc_id, {}).get("sources", [])
                if source.get("brand_style") == model and source.get("brand_name", "").strip()
            )
            if not brands:
                brands.update(
                    {
                        by_doc[doc_id]["manufacturer"]: None
                        for doc_id in item.document_ids
                        if by_doc.get(doc_id, {}).get("manufacturer")
                        and model in by_doc[doc_id].get("mpn", [])
                    }
                )
            if brands:
                labels.update({f"{brand} {model}": None for brand in brands})
            else:
                file_only = any(
                    by_doc.get(d, {}).get("file_name") == model for d in item.document_ids
                )
                labels[f"型号未确认（文件 {model}）" if file_only else model] = None
                unknown[model] = None
    note = "厂家未注明" if unknown else ""
    return "、".join(labels), note


def reference_locations(items: Iterable[Item], evidence: dict[str, Evidence]) -> list[str]:
    locations: dict[tuple[str, str], None] = {}
    for item in items:
        for ref in item.evidence_ids:
            entry = evidence[ref]
            location = entry.file_name
            if entry.page is not None:
                location += f"，第 {entry.page} 页"
            elif entry.section:
                location += f"，{entry.section}"
            if entry.page is None:
                location += f"，{entry.chunk_id}"
            locations[(entry.document_id, location)] = None
    # 同名文件同页可能属于不同文档，只有显示冲突时补真实文档ID，避免合并丢来源。
    owners: dict[str, set[str]] = defaultdict(set)
    for doc_id, location in locations:
        owners[location].add(doc_id)
    return [
        f"{location}（{doc_id}）" if len(owners[location]) > 1 else location
        for doc_id, location in locations
    ]


def _topic(item: Item) -> str:
    # 主题只用于排列表格。电平数值、引脚、方向和测试条件全部沿用查证内容。
    parameters = dict.fromkeys(match.upper() for match in _PARAMETER.findall(item.question))
    if parameters:
        return " / ".join(parameters)
    match = _TOPICS.search(item.question)
    if not match:
        return item.question
    label = match.group()
    if label.startswith("电平"):
        return "电平转换"
    if label in {"引脚", "管脚"}:
        return "信号引脚"
    if label == "方向" or label.upper() == "DIR":
        return "方向控制"
    return "开漏输出"


def comparison_scope(item: Item) -> tuple[str, tuple[str, ...]]:
    return " ".join(item.question.split()), tuple(
        sorted(comparison_key(condition) for condition in item.conditions)
    )


def fact_identity(item: Item) -> tuple[str, str]:
    # 判等键不覆盖原始fact/conditions；完整型号和厂家永远不经过数值规范化。
    metadata = bool(re.search(r"型号|厂家|品牌|\bMPN\b|part number", item.question, re.I))
    key = (
        "raw:" + " ".join(item.fact.split())
        if metadata
        else comparison_key(item.fact, strip_role=True)
    )
    conclusion = (
        "raw:" + " ".join(item.conclusion.split()) if metadata else comparison_key(item.conclusion)
    )
    return key + repr(_attributes(item)[1]), conclusion


def can_merge(items: list[Item]) -> bool:
    pilot = items[0]
    scope = comparison_scope(pilot)
    facts = fact_identity(pilot)
    # 数字相同但缺少工况时仍分开列出。比较时保留单位大小写，不做单位猜测。
    if not scope[1] and any(re.search(r"\d", text) for text in facts):
        return False
    return all(comparison_scope(item) == scope and fact_identity(item) == facts for item in items)


def source_conflicts(
    items: list[Item], documents: Iterable[Mapping[str, Any]] = ()
) -> list[tuple[list[str], list[str]]]:
    """同型号、同问题、同工况出现不同取值时显式报冲突，而不是悄悄合并。

    计划路径与模型归纳路径共用：没有模型参与的程序合并也必须暴露矛盾，
    避免"只有模型归纳时才发现来源冲突"的双轨行为。
    不同型号给出不同值属于差异项，不是冲突；工况不同的记录也不算冲突。
    """
    conflicts: list[tuple[list[str], list[str]]] = []
    by_question: dict[str, list[Item]] = defaultdict(list)
    for item in items:
        if item.status == "supported":
            by_question[" ".join(item.question.split())].append(item)
    documents = list(documents)
    for topic_items in by_question.values():
        by_owner: dict[tuple[str, tuple[str, ...]], list[Item]] = defaultdict(list)
        for item in topic_items:
            # comparison_scope 已含归一化问题；此处再按型号分组。
            by_owner[(item.target, comparison_scope(item)[1])].append(item)
        for owner_records in by_owner.values():
            if len({fact_identity(item) for item in owner_records}) < 2:
                continue
            facts = [item.fact or item.conclusion for item in owner_records]
            if all(facts):
                targets, _ = target_names(owner_records, documents)
                conflicts.append((targets, facts))
    return conflicts


def _format(
    items: list[Item],
    evidence: dict[str, Evidence],
    documents: Iterable[Mapping[str, Any]],
    text_overrides: dict[frozenset[str], str],
) -> str:
    first = items[0]
    targets, identity_note = target_names(items, documents)
    override = text_overrides.get(frozenset(item.id for item in items))
    qualifiers = [
        x.rstrip("。；")
        for x in dict.fromkeys((override,) if override else (first.fact, first.conclusion))
        if x
    ]
    if identity_note:
        qualifiers.append(identity_note)
    if first.status != "supported":
        qualifiers.insert(0, _STATUS[first.status])
    remaining_conditions = [
        condition for condition in first.conditions if condition not in "；".join(qualifiers)
    ]
    if remaining_conditions:
        qualifiers.append(f"条件 {'；'.join(remaining_conditions)}")
    references = reference_locations(items, evidence)
    if references:
        qualifiers.append(f"来源 {'；'.join(references)}")
    return f"- **{targets} · {first.question}** {'；'.join(qualifiers)}"


def _attributes(item: Item) -> tuple[tuple[str, ...], tuple[str, ...]]:
    # 仅对显式单位/数值属性作保守区分，不提取新参数、不换算单位或猜测等价表述。
    units = tuple(
        sorted(
            set(
                re.findall(
                    r"(?<![A-Za-z])(?:[µμunmkMG]?(?:V|A|Hz|F|Ω|s)|°C|℃|[KMGT]?B|bits?|bytes?)(?![A-Za-z])",
                    layout_candidate(item.fact),
                )
            )
        )
    )

    def qualifiers(text: str) -> tuple[str, ...]:
        return tuple(
            kind
            for kind, pattern in [
                ("min", r"\bmin(?:imum)?\b|最小|最低|下限"),
                ("typ", r"\btyp(?:ical)?\b|典型"),
                ("max", r"\bmax(?:imum)?\b|最大|最高|上限"),
            ]
            if re.search(pattern, text, re.I)
        )

    labels = qualifiers(item.fact) or qualifiers(item.question)
    return units, labels


def render_comparison(
    items: list[Item],
    evidence: list[Evidence],
    warnings: list[str],
    *,
    documents: Iterable[Mapping[str, Any]] = (),
    text_overrides: dict[frozenset[str], str] | None = None,
) -> str:
    by_ref = {entry.id: entry for entry in evidence}
    documents = list(documents)
    text_overrides = text_overrides or {}
    by_question: dict[str, list[Item]] = defaultdict(list)
    unresolved = []
    for item in items:
        if item.status == "supported":
            by_question[" ".join(item.question.split())].append(item)
        else:
            unresolved.append(item)

    categories: dict[str, list[str]] = {
        "共同结论": [],
        "差异项": [],
        "不可直接比较": [],
        "逐项结果": [],
    }
    for topic_items in by_question.values():
        owners = {(item.target, tuple(item.document_ids)) for item in topic_items}
        same_scope = len({comparison_scope(item) for item in topic_items}) == 1
        same_attributes = len({_attributes(item) for item in topic_items}) == 1
        same_facts = len({fact_identity(item) for item in topic_items}) == 1
        has_numeric_without_conditions = not topic_items[0].conditions and any(
            re.search(r"\d", item.fact + item.conclusion) for item in topic_items
        )
        if len(owners) < 2:
            category = "逐项结果"
        elif not same_scope or not same_attributes or has_numeric_without_conditions:
            category = "不可直接比较"
        else:
            category = "共同结论" if same_facts else "差异项"
        by_fact: dict[tuple[object, ...], list[Item]] = defaultdict(list)
        for item in topic_items:
            identity = (comparison_scope(item), fact_identity(item))
            key = identity if can_merge([item]) else (item.id,)
            by_fact[key].append(item)
        lines = [f"### {_topic(topic_items[0])}"]
        if category == "共同结论":
            lines.append("所列型号的本项参数一致：")
        elif category == "不可直接比较":
            lines.append("工况、单位、数值属性或可比条件未统一，分别列示：")
        for records in by_fact.values():
            unique_docs = {doc for item in records for doc in item.document_ids}
            if len(unique_docs) > 1:
                lines.append(_format(records, by_ref, documents, text_overrides))
            else:
                lines.extend(_format([item], by_ref, documents, text_overrides) for item in records)
        if category == "差异项":
            targets, _ = target_names(topic_items, documents)
            lines.append(
                f"**差异点：{targets}的{topic_items[0].question}记录不同，按上述型号分别保留。**"
            )
        categories[category].append("\n".join(lines))
    sections = [
        f"## {category}\n\n" + "\n\n".join(parts) for category, parts in categories.items() if parts
    ]
    if unresolved:
        sections.append(
            "## 未完成或不适用\n"
            + "\n".join(_format([item], by_ref, documents, text_overrides) for item in unresolved)
        )
    if warnings:
        sections.append(
            "### 覆盖及执行提示\n" + "\n".join(f"- {w}" for w in dict.fromkeys(warnings))
        )
    return "\n\n".join(sections)
