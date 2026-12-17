"""回答当前问题的跨册推导；复用已查证事实，不修改参数提取或参数库。"""

import re
from decimal import Decimal
from typing import Literal

from pydantic import Field

from datasheet_agent.agent.review_models import Item, ReviewModel
from datasheet_agent.agent.review_planning import ComparisonTask


class BoundOperand(ReviewModel):
    item_id: str
    value: str = Field(pattern=r"^-?\d+(?:\.\d+)?$")
    quote: str = Field(
        min_length=1, description="从该查询项fact/conclusion/conditions连续复制的原文"
    )


class IntervalOperand(ReviewModel):
    lower: BoundOperand
    upper: BoundOperand
    unit: str = Field(min_length=1)
    scope: str = Field(min_length=1, description="一致的物理含义及可比较条件，不能混用额定和极限")


class DerivedFinding(ReviewModel):
    task_id: str
    status: Literal["supported", "ambiguous", "failed"]
    operation: Literal["qualitative", "interval_intersection"]
    source_item_ids: list[str] = Field(min_length=1)
    conclusion: str
    conditions: list[str]
    intervals: list[IntervalOperand] = Field(default_factory=list)


class DerivedAssessment(ReviewModel):
    items: list[DerivedFinding] = Field(min_length=1, max_length=8)


DERIVATION_PROMPT = (
    "回答输入中明确要求的跨册推导任务，提交DerivedAssessment，每个task_id恰好一次。"
    "只能使用该任务allowed_item_ids内已查证事实，source_item_ids保留全部必要前提。"
    "模型不得检索、补充器件常识或改变型号/条件。未证实前提不能产生supported结论。"
    "区间交集必须选interval_intersection，用intervals提供各型号的上下限操作数。"
    "每个操作数的quote必须从对应输入项fact/conclusion/conditions连续复制，包含数值；"
    "value使用原单位小数值，不作单位换算。scope写范围的相同物理含义和可比较工况。"
    "quote只复制定位该界限所需的最短连续片段，不重复整段事实；其他条件由来源项保留。"
    "同型号多个供电端分别提供区间。原题明确各端共用同一电压时，"
    "若一端上界是另一供电端的变量，可用同手册该供电端已查证的数值上界，"
    "同时保留同压及端间大小约束；不得跨手册借界或自行猜测变量值。"
    "条件不兼容、推荐工作与绝对最大额定混杂时标ambiguous，说明为什么不能比较。"
    "交集由程序计算，conclusion不自行写交集数值。"
    "定性区别/是否可替代等使用qualitative，直接回答用户要求并注明必要条件。"
    "不要重复所有逐册数据，不写泛泛风险提示，只说明影响本题结论的缺口。"
)


def _rating_kind(text: str) -> str | None:
    # 只判断明确写出的范围类别；“not/exclude absolute maximum”等否定短语不能反被识别为
    # 绝对额定值；真正同时引用两类（无否定前缀）的仍必须是 mixed 并拒绝直接求交。
    text = re.sub(
        r"\b(?:not|rather than|exclude[sd]?|excluding|other than|instead of)\s+"
        r"absolute maximum(?: ratings?)?"
        r"|非绝对最大(?:额定)?(?:值)?"
        r"|(?:排除|剔除)(?:的)?绝对最大(?:额定)?(?:值)?",
        "",
        text,
        flags=re.I,
    )
    absolute = bool(re.search(r"absolute maximum|绝对最大|绝对极限", text, re.I))
    operating = bool(re.search(r"\brecommended\b|\boperating\b|\bworking\b|推荐|工作", text, re.I))
    return (
        "mixed"
        if absolute and operating
        else "absolute"
        if absolute
        else ("operating" if operating else None)
    )


def direct_intersection(task: ComparisonTask, sources: list[Item]) -> DerivedFinding | None:
    """明确的上下限直接作为操作数，避免简单交集还等待模型重新抄写数值。"""
    if not re.search(
        r"intersection|overlap|\bcommon\b.*(?:range|interval)|(?:range|interval).*\bcommon\b"
        r"|共同.{0,6}(?:范围|区间)|交集",
        task.question,
        re.I,
    ):
        return None
    unit_pattern = r"(?:mV|V|mA|A|GHz|MHz|kHz|Hz|°C|℃)"
    number = r"[−-]?\d+(?:\.\d+)?"
    groups: dict[str, dict[str, BoundOperand]] = {}
    units: set[str] = set()
    conditions: dict[str, set[str]] = {}
    for item in sources:
        if item.status != "supported" or len(item.document_ids) != 1:
            return None
        if _rating_kind(" ".join([item.question, item.fact, *item.conditions])) in {
            "absolute",
            "mixed",
        }:
            return None
        owner = item.document_ids[0]
        target = groups.setdefault(owner, {})
        label = (
            re.sub(
                r"absolute maximum ratings?|绝对最大(?:额定)?(?:值)?", "", item.question, flags=re.I
            )
            + " "
            + item.fact
        )
        if re.search(r"absolute maximum|绝对最大|绝对极限|±|dual.supply|双电源", item.fact, re.I):
            return None
        # 不把不同明确温度/偏置条件的数值直接相交；复杂条件留给有界语义查证。
        signatures = conditions.setdefault(owner, set())
        signatures.update(
            re.findall(
                rf"(?:VCC|VDD|VSS|TA|TJ)\s*=\s*{number}\s*{unit_pattern}|{number}\s*(?:°C|℃)",
                " ".join(item.conditions),
                re.I,
            )
        )
        interval = re.fullmatch(
            rf".*?(?<![\w.])({number})\s*({unit_pattern})?\s*(?:–|—|~|～|\bto\b|至|-)"
            rf"\s*({number})\s*({unit_pattern})(?:\s*\([^)]*\))?[.。]?",
            item.fact,
            re.I,
        )
        if interval:
            if interval[2] and interval[2] != interval[4]:
                return None
            units.add(interval[4])
            operands = [("lower", interval[1]), ("upper", interval[3])]
        else:
            values = list(
                re.finditer(rf"(?<![\w.])({number})\s*({unit_pattern})(?![A-Za-z])", item.fact)
            )
            lower = bool(re.search(r"\bmin(?:imum)?\b|最小|最低|下限", label, re.I))
            upper = bool(re.search(r"\bmax(?:imum)?\b|最大|最高|上限", label, re.I))
            if len(values) != 1 or lower == upper:
                return None
            units.add(values[0][2])
            operands = [("lower" if lower else "upper", values[0][1])]
        for role, value in operands:
            if role in target:
                return None
            target[role] = BoundOperand(
                item_id=item.id, value=value.replace("−", "-"), quote=item.fact
            )
    if (
        len(groups) < 2
        or len(units) != 1
        or any(set(g) != {"lower", "upper"} for g in groups.values())
    ):
        return None
    if len({tuple(sorted(values)) for values in conditions.values()}) != 1:
        return None
    unit = next(iter(units))
    return DerivedFinding(
        task_id=task.id,
        status="supported",
        operation="interval_intersection",
        source_item_ids=[item.id for item in sources],
        conclusion="",
        conditions=[],
        intervals=[
            IntervalOperand(
                lower=group["lower"],
                upper=group["upper"],
                unit=unit,
                scope="题设要求的显式工作范围",
            )
            for group in groups.values()
        ],
    )


def _bound(operand: BoundOperand, allowed: dict[str, Item]) -> Decimal:
    item = allowed.get(operand.item_id)
    if item is None or item.status != "supported":
        raise ValueError("操作数来源不是已查证任务")
    texts = [item.fact, item.conclusion, *item.conditions]
    if not any(operand.quote in text for text in texts):
        raise ValueError("操作数引文不在来源事实中")
    number = Decimal(operand.value)
    # 数值必须来自连续引文，不能只凭模型提交了合法ID就相信新数字。
    tokens = re.findall(r"(?<![\d.])[−-]?\d+(?:\.\d+)?(?![\d.])", operand.quote)
    if not any(Decimal(token.replace("−", "-")) == number for token in tokens):
        raise ValueError("操作数数值与引文不符")
    return number


def intersection(intervals: list[IntervalOperand], allowed: dict[str, Item]) -> str:
    if len(intervals) < 2:
        raise ValueError("交集需要至少两个区间")
    if len({r.unit for r in intervals}) != 1 or len({r.scope for r in intervals}) != 1:
        raise ValueError("区间单位或比较口径不一致")
    bounds = []
    kinds = {_rating_kind(interval.scope) for interval in intervals}
    for interval in intervals:
        lower = _bound(interval.lower, allowed)
        upper = _bound(interval.upper, allowed)
        endpoints = [allowed[operand.item_id] for operand in (interval.lower, interval.upper)]
        # 每个区间属于同一文档和目标型号；ID合法并不允许把A的下限与B的上限拼成区间。
        if (endpoints[0].target, sorted(endpoints[0].document_ids)) != (
            endpoints[1].target,
            sorted(endpoints[1].document_ids),
        ):
            raise ValueError("同一区间的上下限来自不同目标或手册")
        kinds.update(_rating_kind(" ".join([i.question, i.fact, *i.conditions])) for i in endpoints)
        if lower > upper:
            raise ValueError("来源区间上下限倒置")
        # 单位也要出现在对应事实里，禁止把mV静默当成V。
        for operand in (interval.lower, interval.upper):
            source = allowed[operand.item_id]
            text = " ".join([source.fact, source.conclusion, *source.conditions])
            if not re.search(rf"(?<![A-Za-z]){re.escape(interval.unit)}(?![A-Za-z])", text):
                raise ValueError("单位没有对应来源")
        bounds.append((lower, upper))
    if "mixed" in kinds or {"absolute", "operating"} <= kinds:
        raise ValueError("绝对最大额定值与推荐工作范围不能混合推导")
    low, high = max(r[0] for r in bounds), min(r[1] for r in bounds)
    if low > high:
        return "这些已查证范围没有共同交集。"
    return f"共同范围 / common range：{low:f}–{high:f} {intervals[0].unit}。"


def derived_item(task: ComparisonTask, sources: list[Item], finding: DerivedFinding | None) -> Item:
    by_id = {item.id: item for item in sources}
    target = "、".join(dict.fromkeys(item.target for item in sources))
    result = Item(
        id=f"derived:{task.id}",
        target=target or "跨册结论",
        document_ids=list(dict.fromkeys(d for i in sources for d in i.document_ids)),
        question=task.question,
        status="failed",
        conclusion="跨册推导未完成。",
    )
    if finding is None:
        return result
    if not finding.source_item_ids or set(finding.source_item_ids) - by_id.keys():
        result.conclusion = "跨册结论缺少指定范围内的前提引用。"
        return result
    selected = [by_id[key] for key in dict.fromkeys(finding.source_item_ids)]
    if finding.status != "supported" or any(i.status != "supported" for i in selected):
        result.status = "ambiguous"
        result.conclusion = finding.conclusion or "跨册比较的必要前提尚未确认。"
        return result

    # 低于下限即可判不满足，无须再引用无关上限。允许删去非决定性前提，
    # 但不能漏掉参与比较的文档/目标，也不能引用计划外事实；数值交集仍要求全部端点。
    def owners(records: list[Item]) -> set[tuple[str, tuple[str, ...]]]:
        return {(i.target, tuple(sorted(i.document_ids))) for i in records}

    if owners(selected) != owners(sources):
        result.status = "ambiguous"
        result.conclusion = "跨册结论没有覆盖全部参与比较的文档和目标。"
        return result
    try:
        if finding.operation == "interval_intersection":
            operands = {
                op.item_id
                for interval in finding.intervals
                for op in (interval.lower, interval.upper)
            }
            if operands != set(by_id) or set(finding.source_item_ids) != set(by_id):
                raise ValueError("交集未使用全部指定区间前提")
            conclusion = intersection(finding.intervals, by_id)
        else:
            conclusion = finding.conclusion.strip()
            if not conclusion:
                raise ValueError("跨册结论为空")
    except ValueError as exc:
        result.status = "ambiguous"
        result.conclusion = str(exc)
        return result
    result.status = "supported"
    result.conclusion = conclusion
    result.conditions = list(
        dict.fromkeys(
            [
                *finding.conditions,
                *(condition for item in selected for condition in item.conditions),
            ]
        )
    )
    result.evidence_ids = list(dict.fromkeys(ref for item in selected for ref in item.evidence_ids))
    return result
