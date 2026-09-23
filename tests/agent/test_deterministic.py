"""Safety and error-path tests for the deterministic calculation engine."""

from __future__ import annotations

from decimal import Decimal, localcontext

import pytest

from datasheet_agent.agent.deterministic import (
    CalculationError,
    RangeRelation,
    compare_range,
    convert_unit,
    evaluate_formula,
    execute_calculation,
    extract_bits,
    format_binary,
    format_decimal,
    normalize_unit,
    parse_decimal,
    parse_integer,
    validate_calculation_inputs,
)
from datasheet_agent.agent.models import (
    CalculationErrorCode,
    CalculationInput,
    ExtractBitsCalculation,
    FormatBinaryCalculation,
    FormulaCalculation,
    ParseIntegerCalculation,
    RangeComparisonCalculation,
    UnitConversionCalculation,
)


def operand(
    name: str,
    value: str,
    *,
    source: str = "evidence",
    evidence_id: str | None = "chunk-1",
    unit: str | None = None,
) -> CalculationInput:
    return CalculationInput(
        name=name, value=value, unit=unit, source=source, evidence_id=evidence_id
    )


# parse_decimal --------------------------------------------------------------------


def test_parse_decimal_accepts_literals_and_rejects_garbage() -> None:
    assert parse_decimal("1.2") == Decimal("1.2")
    assert parse_decimal(" -3e-3 ") == Decimal("-3e-3")
    assert parse_decimal("1_000") == Decimal(1000)

    for bad in ("", "  ", "abc", "1.2.3", "NaN", "Infinity"):
        with pytest.raises(CalculationError) as excinfo:
            parse_decimal(bad)
        assert excinfo.value.code is CalculationErrorCode.INVALID_NUMBER


# parse_integer --------------------------------------------------------------------


def test_parse_integer_detects_prefixes_and_signs() -> None:
    assert parse_integer("31") == 31
    assert parse_integer("0x1F") == 31
    assert parse_integer("0b1010") == 10
    assert parse_integer("0o17") == 15
    assert parse_integer("-0x5") == -5
    assert parse_integer("1_000") == 1000
    assert parse_integer("1F", base=16) == 31


@pytest.mark.parametrize(
    ("text", "base", "code"),
    [
        ("abc", None, CalculationErrorCode.INVALID_NUMBER),
        ("0x", None, CalculationErrorCode.INVALID_NUMBER),
        ("12", 1, CalculationErrorCode.INVALID_BASE),
        ("12", 37, CalculationErrorCode.INVALID_BASE),
        ("0x1F", 2, CalculationErrorCode.INVALID_BASE),
    ],
)
def test_parse_integer_rejects_invalid_literals(
    text: str, base: int | None, code: CalculationErrorCode
) -> None:
    with pytest.raises(CalculationError) as excinfo:
        parse_integer(text, base)
    assert excinfo.value.code is code


# binary helpers -------------------------------------------------------------------


def test_format_binary_padding_and_twos_complement() -> None:
    assert format_binary(5) == "0b101"
    assert format_binary(5, 8) == "0b00000101"
    assert format_binary(-1, 8) == "0b11111111"
    assert format_binary(-128, 8) == "0b10000000"


@pytest.mark.parametrize(
    ("value", "width"),
    [
        (256, 8),
        (-129, 8),
        (-1, None),
        (5, 0),
        (5, 65),
    ],
)
def test_format_binary_rejects_out_of_range(value: int, width: int | None) -> None:
    with pytest.raises(CalculationError) as excinfo:
        format_binary(value, width)
    assert excinfo.value.code is CalculationErrorCode.INVALID_BIT_RANGE


def test_extract_bits_returns_field_and_binary() -> None:
    assert extract_bits(0x185, 0, 3) == (5, "101")
    assert extract_bits(0b10101100, 2, 4) == (0b1011, "1011")
    assert extract_bits(0, 60, 4) == (0, "0000")


@pytest.mark.parametrize(
    ("value", "offset", "width"),
    [
        (-1, 0, 4),
        (1, -1, 4),
        (1, 0, 0),
        (1, 62, 4),
    ],
)
def test_extract_bits_rejects_invalid_fields(value: int, offset: int, width: int) -> None:
    with pytest.raises(CalculationError) as excinfo:
        extract_bits(value, offset, width)
    assert excinfo.value.code is CalculationErrorCode.INVALID_BIT_RANGE


# unit conversion ------------------------------------------------------------------


def test_convert_unit_within_family() -> None:
    assert convert_unit(Decimal("3300"), "mV", "V") == Decimal("3.3")
    assert convert_unit(Decimal("1.2"), "kΩ", "Ω") == Decimal("1200")
    assert convert_unit(Decimal("100"), "μF", "nF") == convert_unit(
        Decimal("100"), normalize_unit("μF"), "nF"
    )
    assert convert_unit(Decimal("2"), "MHz", "kHz") == Decimal("2000")


def test_convert_unit_rejects_unknown_and_cross_family() -> None:
    with pytest.raises(CalculationError) as excinfo:
        convert_unit(Decimal("1"), "V", "parsec")
    assert excinfo.value.code is CalculationErrorCode.UNKNOWN_UNIT

    with pytest.raises(CalculationError) as excinfo:
        convert_unit(Decimal("1"), "V", "A")
    assert excinfo.value.code is CalculationErrorCode.INCOMPATIBLE_UNITS


# range comparison -----------------------------------------------------------------


def test_compare_range_relations_and_inclusivity() -> None:
    assert compare_range(Decimal("2.7"), Decimal("2.0"), Decimal("3.6")) is RangeRelation.WITHIN
    assert compare_range(Decimal("1.9"), Decimal("2.0"), Decimal("3.6")) is RangeRelation.BELOW
    assert compare_range(Decimal("3.7"), upper=Decimal("3.6")) is RangeRelation.ABOVE
    assert (
        compare_range(Decimal("3.6"), upper=Decimal("3.6"), upper_inclusive=True)
        is RangeRelation.WITHIN
    )
    assert (
        compare_range(Decimal("3.6"), upper=Decimal("3.6"), upper_inclusive=False)
        is RangeRelation.ABOVE
    )
    assert compare_range(Decimal("2.0"), lower=Decimal("2.0")) is RangeRelation.WITHIN


def test_compare_range_rejects_missing_or_inverted_bounds() -> None:
    with pytest.raises(CalculationError) as excinfo:
        compare_range(Decimal("1"))
    assert excinfo.value.code is CalculationErrorCode.INVALID_RANGE_BOUNDS

    with pytest.raises(CalculationError) as excinfo:
        compare_range(Decimal("1"), Decimal("5"), Decimal("2"))
    assert excinfo.value.code is CalculationErrorCode.INVALID_RANGE_BOUNDS


# safe formula evaluation -----------------------------------------------------------


def test_evaluate_formula_arithmetic_precision_and_operands() -> None:
    with localcontext() as context:
        context.prec = 50
        expected = Decimal("1.2") / Decimal("3.3")
    assert evaluate_formula("vih_min / vcc", {"vih_min": "1.2", "vcc": "3.3"}) == expected
    assert evaluate_formula("(a + b) * 2", {"a": 2, "b": 3}) == Decimal(10)
    assert evaluate_formula("-a + 3", {"a": Decimal("1.5")}) == Decimal("1.5")
    assert evaluate_formula("+a * -b", {"a": "2", "b": "3"}) == Decimal("-6")
    assert evaluate_formula("0.1 * 3", {}) == Decimal("0.3")


@pytest.mark.parametrize(
    ("expression", "operands", "code"),
    [
        ("x + 1", {"a": "1"}, CalculationErrorCode.UNKNOWN_OPERAND),
        ("a ** 2", {"a": "2"}, CalculationErrorCode.INVALID_EXPRESSION),
        ("a.__class__", {"a": "1"}, CalculationErrorCode.INVALID_EXPRESSION),
        ("len(a)", {"a": "1"}, CalculationErrorCode.INVALID_EXPRESSION),
        ("a;b", {"a": "1"}, CalculationErrorCode.INVALID_EXPRESSION),
        ("'a' + 1", {}, CalculationErrorCode.INVALID_EXPRESSION),
        ("True + 1", {}, CalculationErrorCode.INVALID_EXPRESSION),
        ("", {}, CalculationErrorCode.INVALID_EXPRESSION),
        ("1 / 0", {}, CalculationErrorCode.DIVISION_BY_ZERO),
        ("a[0]", {"a": "1"}, CalculationErrorCode.INVALID_EXPRESSION),
        ("a and b", {"a": "1", "b": "2"}, CalculationErrorCode.INVALID_EXPRESSION),
    ],
)
def test_evaluate_formula_rejects_unsafe_or_broken_expressions(
    expression: str, operands: dict[str, str], code: CalculationErrorCode
) -> None:
    with pytest.raises(CalculationError) as excinfo:
        evaluate_formula(expression, operands)
    assert excinfo.value.code is code


def test_evaluate_formula_rejects_runaway_expressions() -> None:
    huge = "1 + " * 200 + "1"
    with pytest.raises(CalculationError) as excinfo:
        evaluate_formula(huge, {})
    assert excinfo.value.code is CalculationErrorCode.INVALID_EXPRESSION


# input provenance -----------------------------------------------------------------


def test_validate_calculation_inputs_enforces_provenance_and_uniqueness() -> None:
    validate_calculation_inputs(
        [
            operand("a", "1.2", evidence_id="chunk-1"),
            operand("b", "3.3", source="user_input", evidence_id=None),
        ]
    )

    with pytest.raises(CalculationError) as excinfo:
        validate_calculation_inputs([operand("a", "1.2", evidence_id=None)])
    assert excinfo.value.code is CalculationErrorCode.INVALID_INPUT_SOURCE

    with pytest.raises(CalculationError) as excinfo:
        validate_calculation_inputs(
            [operand("b", "3.3", source="user_input", evidence_id="chunk-1")]
        )
    assert excinfo.value.code is CalculationErrorCode.INVALID_INPUT_SOURCE

    with pytest.raises(CalculationError) as excinfo:
        validate_calculation_inputs([operand("a", "1"), operand("a", "2")])
    assert excinfo.value.code is CalculationErrorCode.DUPLICATE_OPERAND


def test_formula_execution_rejects_non_decimal_operands() -> None:
    with pytest.raises(CalculationError) as excinfo:
        execute_calculation(
            FormulaCalculation(
                operation="formula",
                expression="a * 2",
                inputs=[operand("a", "not-a-number")],
            ),
            calculation_id="calc-1",
        )
    assert excinfo.value.code is CalculationErrorCode.INVALID_NUMBER


# record execution -----------------------------------------------------------------


def test_execute_formula_record() -> None:
    record = execute_calculation(
        FormulaCalculation(
            operation="formula",
            expression="vih_min / vcc",
            inputs=[
                operand("vih_min", "1.2", unit="V"),
                operand("vcc", "3.3", source="user_input", evidence_id=None, unit="V"),
            ],
            result_unit="V/V",
        ),
        calculation_id="calc-1",
    )
    assert record.calculation_id == "calc-1"
    assert record.operation == "formula"
    assert record.result.startswith("0.3636")
    assert record.result_unit == "V/V"
    assert record.detail["operands"] == {"vih_min": "1.2", "vcc": "3.3"}


def test_execute_unit_conversion_and_range_records() -> None:
    conversion = execute_calculation(
        UnitConversionCalculation(
            operation="unit_conversion",
            input=operand("v", "3300", unit="mV"),
            from_unit="mV",
            to_unit="V",
        ),
        calculation_id="calc-1",
    )
    assert conversion.result == "3.3"
    assert conversion.result_unit == "V"

    comparison = execute_calculation(
        RangeComparisonCalculation(
            operation="range_comparison",
            input=operand("v", "3.3", unit="V"),
            lower="2.0",
            upper="3.6",
        ),
        calculation_id="calc-2",
    )
    assert comparison.result == RangeRelation.WITHIN.value
    assert comparison.detail == {"lower": "2", "upper": "3.6"}


def test_execute_integer_and_bitfield_records() -> None:
    parsed = execute_calculation(
        ParseIntegerCalculation(
            operation="parse_integer",
            input=operand("reg", "0x00000185"),
        ),
        calculation_id="calc-1",
    )
    assert parsed.result == "389"
    assert parsed.detail["base"] == 16

    bits = execute_calculation(
        ExtractBitsCalculation(
            operation="extract_bits",
            input=operand("reg", "0x00000185"),
            bit_offset=0,
            bit_width=3,
        ),
        calculation_id="calc-2",
    )
    assert bits.result == "5"
    assert bits.detail["binary"] == "0b101"

    binary = execute_calculation(
        FormatBinaryCalculation(
            operation="format_binary",
            input=operand("reg", "0x185"),
            width=9,
        ),
        calculation_id="calc-3",
    )
    assert binary.result == "0b110000101"
    assert binary.detail["decimal"] == "389"


def test_execute_calculation_propagates_stable_errors() -> None:
    with pytest.raises(CalculationError) as excinfo:
        execute_calculation(
            FormulaCalculation(
                operation="formula",
                expression="1 / zero",
                inputs=[operand("zero", "0", source="user_input", evidence_id=None)],
            ),
            calculation_id="calc-1",
        )
    assert excinfo.value.code is CalculationErrorCode.DIVISION_BY_ZERO


def test_format_decimal_strips_scientific_notation() -> None:
    assert format_decimal(Decimal("1E+3")) == "1000"
    assert format_decimal(Decimal("1.200")) == "1.2"
    assert format_decimal(Decimal("0")) == "0"
