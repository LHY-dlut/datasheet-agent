"""Deterministic calculation engine for the datasheet agent.

All numeric math is Decimal-driven and pure: no ``eval``, no network, no
clock. The formula evaluator walks a Python ``ast`` that is restricted to
numbers, named operands, parentheses and ``+ - * /`` with unary signs, so a
hostile expression can neither call anything nor read attributes. Every input
must carry provenance — an ``evidence_id`` from this run's evidence whitelist
or an explicit ``user_input`` marker — and every failure raises
:class:`CalculationError` with a stable :class:`CalculationErrorCode`.
"""

from __future__ import annotations

import ast
from collections.abc import Mapping, Sequence
from decimal import Decimal, DivisionByZero, InvalidOperation, localcontext
from enum import Enum

from .models import (
    CalculationErrorCode,
    CalculationInput,
    CalculationRecord,
    ExtractBitsCalculation,
    FormatBinaryCalculation,
    FormulaCalculation,
    ParseIntegerCalculation,
    RangeComparisonCalculation,
    UnitConversionCalculation,
)

_MAX_FORMULA_NODES = 128
_MAX_REGISTER_BITS = 64
_BASE_PREFIXES = {"0x": 16, "0X": 16, "0b": 2, "0B": 2, "0o": 8, "0O": 8}
_BASE_DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz"


class RangeRelation(str, Enum):
    """Outcome of a range comparison."""

    BELOW = "below"
    WITHIN = "within"
    ABOVE = "above"


class CalculationError(Exception):
    """A deterministic calculation failed with a stable machine-readable code."""

    def __init__(self, code: CalculationErrorCode, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(f"{code.value}: {message}")


# Unit conversion ----------------------------------------------------------------

UnitFactor = dict[str, Decimal]

_UNIT_FAMILIES: tuple[tuple[str, UnitFactor], ...] = (
    (
        "voltage",
        {
            "V": Decimal(1),
            "mV": Decimal("1e-3"),
            "uV": Decimal("1e-6"),
            "nV": Decimal("1e-9"),
            "kV": Decimal("1e3"),
            "MV": Decimal("1e6"),
        },
    ),
    (
        "current",
        {
            "A": Decimal(1),
            "mA": Decimal("1e-3"),
            "uA": Decimal("1e-6"),
            "nA": Decimal("1e-9"),
            "kA": Decimal("1e3"),
        },
    ),
    (
        "power",
        {
            "W": Decimal(1),
            "mW": Decimal("1e-3"),
            "uW": Decimal("1e-6"),
            "kW": Decimal("1e3"),
            "MW": Decimal("1e6"),
        },
    ),
    (
        "resistance",
        {
            "Ω": Decimal(1),
            "ohm": Decimal(1),
            "R": Decimal(1),
            "mΩ": Decimal("1e-3"),
            "mohm": Decimal("1e-3"),
            "kΩ": Decimal("1e3"),
            "kohm": Decimal("1e3"),
            "KΩ": Decimal("1e3"),
            "MΩ": Decimal("1e6"),
            "Mohm": Decimal("1e6"),
            "GΩ": Decimal("1e9"),
            "gohm": Decimal("1e9"),
        },
    ),
    (
        "frequency",
        {
            "Hz": Decimal(1),
            "mHz": Decimal("1e-3"),
            "kHz": Decimal("1e3"),
            "MHz": Decimal("1e6"),
            "GHz": Decimal("1e9"),
        },
    ),
    (
        "time",
        {
            "s": Decimal(1),
            "ms": Decimal("1e-3"),
            "us": Decimal("1e-6"),
            "ns": Decimal("1e-9"),
            "ps": Decimal("1e-12"),
        },
    ),
    (
        "capacitance",
        {
            "F": Decimal(1),
            "mF": Decimal("1e-3"),
            "uF": Decimal("1e-6"),
            "nF": Decimal("1e-9"),
            "pF": Decimal("1e-12"),
        },
    ),
    (
        "inductance",
        {
            "H": Decimal(1),
            "mH": Decimal("1e-3"),
            "uH": Decimal("1e-6"),
            "nH": Decimal("1e-9"),
            "pH": Decimal("1e-12"),
        },
    ),
)


def normalize_unit(unit: str) -> str:
    """Canonicalize a unit spelling: trim and fold micro-sign variants."""

    return unit.strip().replace("μ", "u").replace("µ", "u")


def _find_unit(unit: str) -> tuple[str, Decimal]:
    normalized = normalize_unit(unit)
    if not normalized:
        raise CalculationError(CalculationErrorCode.UNKNOWN_UNIT, "empty unit")
    for family, factors in _UNIT_FAMILIES:
        factor = factors.get(normalized)
        if factor is not None:
            return family, factor
    raise CalculationError(CalculationErrorCode.UNKNOWN_UNIT, f"unknown unit {unit!r}")


def convert_unit(value: Decimal, from_unit: str, to_unit: str) -> Decimal:
    """Convert ``value`` between two units of the same quantity family."""

    from_family, from_factor = _find_unit(from_unit)
    to_family, to_factor = _find_unit(to_unit)
    if from_family != to_family:
        raise CalculationError(
            CalculationErrorCode.INCOMPATIBLE_UNITS,
            f"cannot convert {from_unit!r} ({from_family}) to {to_unit!r} ({to_family})",
        )
    with localcontext() as context:
        context.prec = 50
        return value * from_factor / to_factor


# Numeric parsing ----------------------------------------------------------------


def parse_decimal(text: str) -> Decimal:
    """Parse a finite decimal literal such as ``1.2``, ``-3e-3`` or ``1_000``."""

    cleaned = text.strip().replace("_", "")
    if not cleaned:
        raise CalculationError(CalculationErrorCode.INVALID_NUMBER, "empty number")
    try:
        value = Decimal(cleaned)
    except InvalidOperation as exc:
        raise CalculationError(
            CalculationErrorCode.INVALID_NUMBER, f"invalid decimal {text!r}"
        ) from exc
    if not value.is_finite():
        raise CalculationError(CalculationErrorCode.INVALID_NUMBER, f"non-finite decimal {text!r}")
    return value


def parse_integer(text: str, base: int | None = None) -> int:
    """Parse an integer literal, detecting ``0x``/``0b``/``0o`` prefixes."""

    cleaned = text.strip().replace("_", "")
    sign = 1
    if cleaned.startswith(("-", "+")):
        sign = -1 if cleaned[0] == "-" else 1
        cleaned = cleaned[1:]
    if not cleaned:
        raise CalculationError(CalculationErrorCode.INVALID_NUMBER, f"invalid integer {text!r}")
    detected_base = 10
    for prefix, prefix_base in _BASE_PREFIXES.items():
        if cleaned.startswith(prefix):
            detected_base = prefix_base
            cleaned = cleaned[len(prefix) :]
            break
    resolved_base = base if base is not None else detected_base
    if not 2 <= resolved_base <= 36:
        raise CalculationError(
            CalculationErrorCode.INVALID_BASE, f"base must be 2..36, got {resolved_base}"
        )
    if base is not None and detected_base != 10 and detected_base != base:
        raise CalculationError(
            CalculationErrorCode.INVALID_BASE,
            f"literal prefix implies base {detected_base}, but base {base} was requested",
        )
    cleaned = cleaned.lower()
    valid_digits = _BASE_DIGITS[:resolved_base]
    if not cleaned or any(char not in valid_digits for char in cleaned):
        raise CalculationError(
            CalculationErrorCode.INVALID_NUMBER, f"invalid base-{resolved_base} integer {text!r}"
        )
    return sign * int(cleaned, resolved_base)


# Binary helpers -----------------------------------------------------------------


def format_binary(value: int, width: int | None = None) -> str:
    """Format ``value`` as ``0b...``; with ``width`` use two's complement."""

    if width is not None:
        if not 1 <= width <= _MAX_REGISTER_BITS:
            raise CalculationError(
                CalculationErrorCode.INVALID_BIT_RANGE,
                f"width must be 1..{_MAX_REGISTER_BITS}, got {width}",
            )
        if not -(2 ** (width - 1)) <= value <= 2**width - 1:
            raise CalculationError(
                CalculationErrorCode.INVALID_BIT_RANGE,
                f"value {value} does not fit a signed {width}-bit field",
            )
        return f"0b{value & (2**width - 1):0{width}b}"
    if value < 0:
        raise CalculationError(
            CalculationErrorCode.INVALID_BIT_RANGE,
            "negative values require an explicit width for two's complement",
        )
    return f"0b{value:b}"


def extract_bits(value: int, bit_offset: int, bit_width: int) -> tuple[int, str]:
    """Extract ``[bit_offset, bit_offset + bit_width)`` from a register value."""

    if value < 0:
        raise CalculationError(
            CalculationErrorCode.INVALID_BIT_RANGE, "register value must be non-negative"
        )
    if bit_offset < 0:
        raise CalculationError(CalculationErrorCode.INVALID_BIT_RANGE, "bit_offset must be >= 0")
    if bit_width < 1:
        raise CalculationError(CalculationErrorCode.INVALID_BIT_RANGE, "bit_width must be >= 1")
    if bit_offset + bit_width > _MAX_REGISTER_BITS:
        raise CalculationError(
            CalculationErrorCode.INVALID_BIT_RANGE,
            f"bit field [{bit_offset}:{bit_offset + bit_width}) exceeds "
            f"{_MAX_REGISTER_BITS}-bit registers",
        )
    field = (value >> bit_offset) & ((1 << bit_width) - 1)
    return field, format(field, f"0{bit_width}b")


# Range comparison ---------------------------------------------------------------


def compare_range(
    value: Decimal,
    lower: Decimal | None = None,
    upper: Decimal | None = None,
    *,
    lower_inclusive: bool = True,
    upper_inclusive: bool = True,
) -> RangeRelation:
    """Relate ``value`` to optional lower/upper bounds (at least one required)."""

    if lower is None and upper is None:
        raise CalculationError(
            CalculationErrorCode.INVALID_RANGE_BOUNDS, "at least one bound is required"
        )
    if lower is not None and upper is not None and lower > upper:
        raise CalculationError(
            CalculationErrorCode.INVALID_RANGE_BOUNDS,
            f"lower bound {lower} exceeds upper bound {upper}",
        )
    if lower is not None and (value < lower or (value == lower and not lower_inclusive)):
        return RangeRelation.BELOW
    if upper is not None and (value > upper or (value == upper and not upper_inclusive)):
        return RangeRelation.ABOVE
    return RangeRelation.WITHIN


# Safe formula evaluation ----------------------------------------------------------

_ALLOWED_BINOPS = (ast.Add, ast.Sub, ast.Mult, ast.Div)
_ALLOWED_UNARYOPS = (ast.UAdd, ast.USub)


def _eval_node(node: ast.AST, operands: Mapping[str, Decimal]) -> Decimal:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body, operands)
    if isinstance(node, ast.Constant):
        value = node.value
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise CalculationError(
                CalculationErrorCode.INVALID_EXPRESSION,
                f"only numeric literals are allowed, got {value!r}",
            )
        return Decimal(value) if isinstance(value, int) else Decimal(str(value))
    if isinstance(node, ast.Name):
        if node.id not in operands:
            raise CalculationError(
                CalculationErrorCode.UNKNOWN_OPERAND,
                f"operand {node.id!r} was not provided",
            )
        return operands[node.id]
    if isinstance(node, ast.BinOp) and isinstance(node.op, _ALLOWED_BINOPS):
        left = _eval_node(node.left, operands)
        right = _eval_node(node.right, operands)
        try:
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            return left / right
        except DivisionByZero as exc:
            raise CalculationError(
                CalculationErrorCode.DIVISION_BY_ZERO, f"division by zero in {left!r} / {right!r}"
            ) from exc
        except InvalidOperation as exc:
            raise CalculationError(
                CalculationErrorCode.INVALID_NUMBER, f"invalid arithmetic: {exc}"
            ) from exc
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, _ALLOWED_UNARYOPS):
        operand = _eval_node(node.operand, operands)
        return -operand if isinstance(node.op, ast.USub) else operand
    raise CalculationError(
        CalculationErrorCode.INVALID_EXPRESSION,
        f"expression only supports numbers, named operands, parentheses and + - * /, "
        f"got {type(node).__name__}",
    )


def evaluate_formula(expression: str, operands: Mapping[str, Decimal | int | str]) -> Decimal:
    """Evaluate an arithmetic formula over named operands without ``eval``."""

    if not expression or not expression.strip():
        raise CalculationError(CalculationErrorCode.INVALID_EXPRESSION, "empty expression")
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise CalculationError(
            CalculationErrorCode.INVALID_EXPRESSION, f"malformed expression: {exc.msg}"
        ) from exc
    if len(list(ast.walk(tree))) > _MAX_FORMULA_NODES:
        raise CalculationError(
            CalculationErrorCode.INVALID_EXPRESSION,
            f"expression exceeds {_MAX_FORMULA_NODES} AST nodes",
        )
    resolved = {
        name: value if isinstance(value, Decimal) else parse_decimal(str(value))
        for name, value in operands.items()
    }
    with localcontext() as context:
        context.prec = 50
        result = _eval_node(tree, resolved)
    if not result.is_finite():
        raise CalculationError(
            CalculationErrorCode.INVALID_NUMBER, "expression produced a non-finite value"
        )
    return result


# Input provenance and record execution --------------------------------------------


def validate_calculation_inputs(inputs: Sequence[CalculationInput]) -> None:
    """Enforce operand provenance and uniqueness before any math runs.

    Value parsing is deliberately left to the executing operation: decimal
    formulas reject ``0x`` literals while register/bitfield operations require
    them, so a shared numeric precheck here would reject legal inputs.
    """

    names: set[str] = set()
    for item in inputs:
        if item.source == "evidence" and not item.evidence_id:
            raise CalculationError(
                CalculationErrorCode.INVALID_INPUT_SOURCE,
                f"input {item.name!r} claims evidence source without evidence_id",
            )
        if item.source == "user_input" and item.evidence_id is not None:
            raise CalculationError(
                CalculationErrorCode.INVALID_INPUT_SOURCE,
                f"input {item.name!r} claims user_input source but carries evidence_id",
            )
        if item.name in names:
            raise CalculationError(
                CalculationErrorCode.DUPLICATE_OPERAND, f"duplicate operand name {item.name!r}"
            )
        names.add(item.name)


def _validate_single_input(item: CalculationInput) -> None:
    validate_calculation_inputs([item])


def format_decimal(value: Decimal) -> str:
    """Render a Decimal without exponent notation or trailing zero noise."""

    return format(value.normalize(), "f")


def execute_calculation(
    request: (
        ExtractBitsCalculation
        | FormulaCalculation
        | FormatBinaryCalculation
        | ParseIntegerCalculation
        | RangeComparisonCalculation
        | UnitConversionCalculation
    ),
    *,
    calculation_id: str,
) -> CalculationRecord:
    """Execute one validated calculation request into a traceable record."""

    if isinstance(request, FormulaCalculation):
        return _execute_formula(request, calculation_id)
    if isinstance(request, UnitConversionCalculation):
        return _execute_unit_conversion(request, calculation_id)
    if isinstance(request, RangeComparisonCalculation):
        return _execute_range_comparison(request, calculation_id)
    if isinstance(request, ParseIntegerCalculation):
        return _execute_parse_integer(request, calculation_id)
    if isinstance(request, FormatBinaryCalculation):
        return _execute_format_binary(request, calculation_id)
    if isinstance(request, ExtractBitsCalculation):
        return _execute_extract_bits(request, calculation_id)
    raise CalculationError(
        CalculationErrorCode.UNSUPPORTED_OPERATION,
        f"unsupported operation {request.operation!r}",
    )


def _execute_formula(request: FormulaCalculation, calculation_id: str) -> CalculationRecord:
    validate_calculation_inputs(request.inputs)
    operands = {item.name: parse_decimal(item.value) for item in request.inputs}
    result = evaluate_formula(request.expression, operands)
    return CalculationRecord(
        calculation_id=calculation_id,
        operation=request.operation,
        expression=request.expression,
        inputs=list(request.inputs),
        result=format_decimal(result),
        result_unit=request.result_unit,
        detail={"operands": {name: format_decimal(value) for name, value in operands.items()}},
    )


def _execute_unit_conversion(
    request: UnitConversionCalculation, calculation_id: str
) -> CalculationRecord:
    _validate_single_input(request.input)
    value = parse_decimal(request.input.value)
    result = convert_unit(value, request.from_unit, request.to_unit)
    return CalculationRecord(
        calculation_id=calculation_id,
        operation=request.operation,
        expression=f"{request.input.value} {request.from_unit} -> {request.to_unit}",
        inputs=[request.input],
        result=format_decimal(result),
        result_unit=normalize_unit(request.to_unit),
        detail={
            "from_family_unit": normalize_unit(request.from_unit),
            "to_unit": normalize_unit(request.to_unit),
        },
    )


def _execute_range_comparison(
    request: RangeComparisonCalculation, calculation_id: str
) -> CalculationRecord:
    _validate_single_input(request.input)
    value = parse_decimal(request.input.value)
    lower = parse_decimal(request.lower) if request.lower is not None else None
    upper = parse_decimal(request.upper) if request.upper is not None else None
    relation = compare_range(
        value,
        lower,
        upper,
        lower_inclusive=request.lower_inclusive,
        upper_inclusive=request.upper_inclusive,
    )
    return CalculationRecord(
        calculation_id=calculation_id,
        operation=request.operation,
        expression=(
            f"{request.input.value} in "
            f"{'[' if request.lower_inclusive else '('}{request.lower or '-inf'}, "
            f"{request.upper or 'inf'}{']' if request.upper_inclusive else ')'}"
        ),
        inputs=[request.input],
        result=relation.value,
        detail={
            "lower": format_decimal(lower) if lower is not None else None,
            "upper": format_decimal(upper) if upper is not None else None,
        },
    )


def _execute_parse_integer(
    request: ParseIntegerCalculation, calculation_id: str
) -> CalculationRecord:
    _validate_single_input(request.input)
    value = parse_integer(request.input.value, request.base)
    return CalculationRecord(
        calculation_id=calculation_id,
        operation=request.operation,
        expression=f"parse_integer({request.input.value}, base={request.base or 'auto'})",
        inputs=[request.input],
        result=str(value),
        detail={
            "base": (
                request.base if request.base is not None else _detected_base(request.input.value)
            ),
            "hex": f"0x{value:x}" if value >= 0 else f"-0x{-value:x}",
            "binary": f"0b{value:b}" if value >= 0 else None,
        },
    )


def _execute_format_binary(
    request: FormatBinaryCalculation, calculation_id: str
) -> CalculationRecord:
    _validate_single_input(request.input)
    value = parse_integer(request.input.value)
    result = format_binary(value, request.width)
    return CalculationRecord(
        calculation_id=calculation_id,
        operation=request.operation,
        expression=f"format_binary({request.input.value}, width={request.width})",
        inputs=[request.input],
        result=result,
        detail={"decimal": str(value), "width": request.width},
    )


def _execute_extract_bits(
    request: ExtractBitsCalculation, calculation_id: str
) -> CalculationRecord:
    _validate_single_input(request.input)
    register = parse_integer(request.input.value)
    field, binary = extract_bits(register, request.bit_offset, request.bit_width)
    return CalculationRecord(
        calculation_id=calculation_id,
        operation=request.operation,
        expression=(
            f"bits[{request.bit_offset}:{request.bit_offset + request.bit_width}] "
            f"of {request.input.value}"
        ),
        inputs=[request.input],
        result=str(field),
        detail={
            "binary": f"0b{binary}",
            "bit_offset": request.bit_offset,
            "bit_width": request.bit_width,
            "register": request.input.value,
        },
    )


def _detected_base(text: str) -> int:
    cleaned = text.strip().replace("_", "")
    for prefix, prefix_base in _BASE_PREFIXES.items():
        if cleaned.startswith(prefix):
            return prefix_base
    return 10


__all__ = [
    "CalculationError",
    "RangeRelation",
    "compare_range",
    "convert_unit",
    "evaluate_formula",
    "execute_calculation",
    "extract_bits",
    "format_binary",
    "format_decimal",
    "normalize_unit",
    "parse_decimal",
    "parse_integer",
    "validate_calculation_inputs",
]
