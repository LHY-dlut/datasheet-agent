"""仅用于回答判等的无损键；不改展示值，不做单位换算、型号推断或自由文本语义归并。"""

import re
from decimal import Decimal

_NUMBER = r"[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?"
_UNIT = r"(?:°C|%|[pnumkMGT]?(?:V|A|F|H|Ω|Hz|s|B)|K|bits?|bytes?)"
_ROLE = r"(?:Min(?:imum)?|Typ(?:ical)?|Max(?:imum)?|最小值?|最大值?|典型值?)"
_WIDTH = str.maketrans({chr(i): chr(i - 0xFEE0) for i in range(0xFF01, 0xFF5F)})


def layout_candidate(text: str) -> str:
    # 不用全量NFKC：它会把上标10⁻³改成10−3，可能被误认为区间。
    value = text.translate(_WIDTH).replace("\u3000", " ")
    value = value.replace("℃", "°C").replace("−", "-").replace("+/-", "±")
    value = re.sub(r"[µμ](?=(?:V|A|F|H|Ω|Hz|s|m|g))", "u", value)
    return " ".join(value.split())


def _number_key(text: str) -> str:
    # Decimal.normalize()受context精度影响；直接修剪十进制元组，不舍入长数值。
    record = Decimal(text).as_tuple()
    digits = list(record.digits)
    exponent = int(record.exponent)
    if not any(digits):
        return "0"
    while len(digits) > 1 and digits[-1] == 0:
        digits.pop()
        exponent += 1
    return f"{record.sign}:{''.join(str(d) for d in digits)}:{exponent}"


def comparison_key(text: str, *, strip_role: bool = False) -> str:
    """只解析完整的标量/区间或已知工况赋值；其他内容保持原字面，仅折叠空白。"""
    raw = " ".join(text.split())
    candidate = layout_candidate(raw)
    assignment = re.fullmatch(r"(TA|TJ|VCC|VDD|VDS|VGS|ID|IDD|IOUT)\s*=\s*(.+)", candidate)
    if assignment:
        rhs = comparison_key(assignment[2])
        if not rhs.startswith("raw:"):
            return f"condition:{assignment[1]}={rhs}"
        return "raw:" + raw
    value = candidate
    # 仅在调用方另行校验属性时去标签；工况、补充结论不能丢掉Min/Typ/Max区别。
    if strip_role:
        value = re.sub(rf"^{_ROLE}\s*[:=]?\s*", "", value, flags=re.I)
        value = re.sub(rf"\s*\({_ROLE}\)\s*$", "", value, flags=re.I)
    interval = re.fullmatch(
        rf"({_NUMBER})\s*({_UNIT})?\s*(?:to|至|～|~|–|—|-)\s*({_NUMBER})\s*({_UNIT})",
        value,
    )
    if interval and (not interval[2] or interval[2] == interval[4]):
        return f"range:{_number_key(interval[1])}:{_number_key(interval[3])}:{interval[4]}"
    scalar = re.fullmatch(rf"(±)?\s*({_NUMBER})\s*({_UNIT})", value)
    if scalar and not (scalar[1] and scalar[2].startswith("-")):
        return f"{'tolerance' if scalar[1] else 'scalar'}:{_number_key(scalar[2])}:{scalar[3]}"
    return "raw:" + raw
