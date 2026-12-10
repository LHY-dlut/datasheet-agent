"""Render ready review results into an evidence-backed comparison."""

import re
from collections import defaultdict
from collections.abc import Iterable

from datasheet_agent.agent.review_models import Evidence, Item

_PARAMETER = re.compile(r"(?<![A-Za-z0-9_])(VIH|VIL|VOH|VOL)(?![A-Za-z0-9_])", re.I)
_TOPICS = re.compile(
    r"电平转[换移]|电平移动|开漏|open[- ]drain|(?<![A-Za-z])OD(?![A-Za-z])|方向|\bDIR\b|引脚|管脚",
    re.I,
)
_STATUS = {
    "not_found": "未找到足够证据",
    "not_applicable": "不适用",
    "ambiguous": "待确认",
    "failed": "查证失败",
}


def reference_locations(items: Iterable[Item], evidence: dict[str, Evidence]) -> list[str]:
    locations: dict[str, None] = {}
    for item in items:
        for ref in item.evidence_ids:
            entry = evidence[ref]
            location = entry.file_name
            if entry.page is not None:
                location += f"，第 {entry.page} 页"
            elif entry.section:
                location += f"，{entry.section}"
            locations[location] = None
    return list(locations)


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
        sorted(" ".join(condition.split()) for condition in item.conditions)
    )


def fact_identity(item: Item) -> tuple[str, str]:
    return " ".join(item.fact.split()), " ".join(item.conclusion.split())


def can_merge(items: list[Item]) -> bool:
    pilot = items[0]
    scope = comparison_scope(pilot)
    facts = fact_identity(pilot)
    # 数字相同但缺少工况时仍分开列出。比较时保留单位大小写，不做单位猜测。
    if not scope[1] and any(re.search(r"\d", text) for text in facts):
        return False
    return all(comparison_scope(item) == scope and fact_identity(item) == facts for item in items)


def _format(items: list[Item], evidence: dict[str, Evidence]) -> str:
    first = items[0]
    targets = "、".join(dict.fromkeys(item.target for item in items))
    qualifiers = [x.rstrip("。；") for x in dict.fromkeys((first.fact, first.conclusion)) if x]
    if first.status != "supported":
        qualifiers.insert(0, _STATUS[first.status])
    if first.conditions:
        qualifiers.append(f"条件 {'；'.join(first.conditions)}")
    references = reference_locations(items, evidence)
    if references:
        qualifiers.append(f"来源 {'；'.join(references)}")
    return f"- **{targets} · {first.question}** {'；'.join(qualifiers)}"


def render_comparison(items: list[Item], evidence: list[Evidence], warnings: list[str]) -> str:
    by_ref = {entry.id: entry for entry in evidence}
    by_topic: dict[str, list[Item]] = defaultdict(list)
    unresolved = []
    for item in items:
        if item.status == "supported":
            by_topic[_topic(item)].append(item)
        else:
            unresolved.append(item)

    sections = []
    for topic, topic_items in by_topic.items():
        by_fact: dict[tuple[object, ...], list[Item]] = defaultdict(list)
        for item in topic_items:
            identity = (comparison_scope(item), fact_identity(item))
            key = identity if can_merge([item]) else (item.id,)
            by_fact[key].append(item)
        lines = [f"### {topic}"]
        for records in by_fact.values():
            unique_docs = {doc for item in records for doc in item.document_ids}
            if len(unique_docs) > 1:
                lines.append(_format(records, by_ref))
            else:
                lines.extend(_format([item], by_ref) for item in records)
        sections.append("\n".join(lines))
    if unresolved:
        sections.append(
            "### 尚未核实或不适用\n" + "\n".join(_format([item], by_ref) for item in unresolved)
        )
    if warnings:
        sections.append(
            "### 覆盖及执行提示\n" + "\n".join(f"- {w}" for w in dict.fromkeys(warnings))
        )
    return "\n\n".join(sections)
