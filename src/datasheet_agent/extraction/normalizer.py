"""Deterministic parsing, unit normalization, validation, and candidate merging."""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone

from datasheet_agent.domain import Chunk, Document
from datasheet_agent.extraction.models import (
    ExtractedParameterFact,
    ExtractionStatus,
    FactEvidence,
    NormalizedParameterValues,
    ParameterDimension,
    ParameterSpec,
    RawParameterValues,
    SectionDomain,
    ValueType,
)
from datasheet_agent.reading.catalog import DocumentCatalog
from datasheet_agent.reading.service import section_title_for

_NUM_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?$")
_LEADING_NUM_RE = re.compile(r"([+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?)")
_THOUSANDS_RE = re.compile(r"(?<=\d),(?=\d{3}\b)")
_RANGE_RE = re.compile(
    r"^\s*([+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?)\s*"
    r"(?:to|~|–|—|\.\.)\s*"
    r"([+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?)\s*$",
    re.IGNORECASE,
)
_TOLERANCE_RE = re.compile(
    r"^\s*([+-]?(?:\d+(?:\.\d+)?|\.\d+))\s*(?:±|\+/-)\s*"
    r"([+-]?(?:\d+(?:\.\d+)?|\.\d+))\s*(%?)\s*$"
)
_SYMMETRIC_TOL_RE = re.compile(
    r"^\s*(?:±|\+/-)\s*(\d+(?:\.\d+)?|\.\d+)\s*([a-zA-Z°℃µμΩω%]*)\s*$"
)
_INEQ_UPPER_RE = re.compile(r"^\s*(?:<=|≤|<)\s*(.+?)\s*$")
_INEQ_LOWER_RE = re.compile(r"^\s*(?:>=|≥|>)\s*(.+?)\s*$")
_MISSING_SENTINELS = {"", "-", "--", "—", "–", "n/a", "na", "none", "null", "tbd"}

# Unit conversion factors to canonical SI/engineering units per dimension.
_UNIT_FACTORS: dict[ParameterDimension, dict[str, tuple[float, str]]] = {
    ParameterDimension.VOLTAGE: {
        "kv": (1e3, "V"),
        "v": (1.0, "V"),
        "mv": (1e-3, "V"),
        "uv": (1e-6, "V"),
        "µv": (1e-6, "V"),
        "μv": (1e-6, "V"),
    },
    ParameterDimension.CURRENT: {
        "ka": (1e3, "A"),
        "a": (1.0, "A"),
        "ma": (1e-3, "A"),
        "ua": (1e-6, "A"),
        "µa": (1e-6, "A"),
        "μa": (1e-6, "A"),
        "na": (1e-9, "A"),
        "pa": (1e-12, "A"),
    },
    ParameterDimension.RESISTANCE: {
        "mohm": (1e-3, "Ohm"),
        "mω": (1e-3, "Ohm"),
        "mΩ": (1e-3, "Ohm"),
        "ohm": (1.0, "Ohm"),
        "ohms": (1.0, "Ohm"),
        "ω": (1.0, "Ohm"),
        "Ω": (1.0, "Ohm"),
        "kohm": (1e3, "Ohm"),
        "kω": (1e3, "Ohm"),
        "kΩ": (1e3, "Ohm"),
        "megohm": (1e6, "Ohm"),
        "m_ohm_upper": (1e6, "Ohm"),
    },
    ParameterDimension.CAPACITANCE: {
        "f": (1.0, "F"),
        "mf": (1e-3, "F"),
        "uf": (1e-6, "F"),
        "µf": (1e-6, "F"),
        "μf": (1e-6, "F"),
        "nf": (1e-9, "F"),
        "pf": (1e-12, "F"),
    },
    ParameterDimension.FREQUENCY: {
        "hz": (1.0, "Hz"),
        "khz": (1e3, "Hz"),
        "mhz": (1e6, "Hz"),
        "ghz": (1e9, "Hz"),
    },
    ParameterDimension.TIME: {
        "s": (1.0, "s"),
        "sec": (1.0, "s"),
        "ms": (1e-3, "s"),
        "us": (1e-6, "s"),
        "µs": (1e-6, "s"),
        "μs": (1e-6, "s"),
        "ns": (1e-9, "s"),
        "ps": (1e-12, "s"),
    },
    ParameterDimension.POWER: {
        "w": (1.0, "W"),
        "mw": (1e-3, "W"),
        "uw": (1e-6, "W"),
        "µw": (1e-6, "W"),
        "μw": (1e-6, "W"),
    },
    ParameterDimension.CHARGE: {
        "c": (1.0, "C"),
        "mc": (1e-3, "C"),
        "uc": (1e-6, "C"),
        "µc": (1e-6, "C"),
        "μc": (1e-6, "C"),
        "nc": (1e-9, "C"),
        "pc": (1e-12, "C"),
    },
    ParameterDimension.RATIO: {
        "%": (1.0, "%"),
        "ppm": (1e-4, "%"),
        "db": (1.0, "dB"),
    },
    ParameterDimension.THERMAL_RESISTANCE: {
        "c/w": (1.0, "C/W"),
        "°c/w": (1.0, "C/W"),
        "℃/w": (1.0, "C/W"),
        "degc/w": (1.0, "C/W"),
        "k/w": (1.0, "C/W"),
        "c/mw": (1e3, "C/W"),
        "°c/mw": (1e3, "C/W"),
        "℃/mw": (1e3, "C/W"),
        "k/mw": (1e3, "C/W"),
    },
    ParameterDimension.LENGTH: {
        "mm": (1.0, "mm"),
        "um": (1e-3, "mm"),
        "µm": (1e-3, "mm"),
        "μm": (1e-3, "mm"),
        "cm": (10.0, "mm"),
        "m": (1000.0, "mm"),
        "mil": (0.0254, "mm"),
        "mils": (0.0254, "mm"),
        "in": (25.4, "mm"),
        "inch": (25.4, "mm"),
        "inches": (25.4, "mm"),
    },
}

_TEMPERATURE_UNITS = {"c", "°c", "℃", "degc", "deg c", "k"}

_POWER_RAIL_ALIASES: dict[str, str] = {
    "VCC": "V_SUPPLY",
    "VDD": "V_SUPPLY",
    "AVDD": "V_SUPPLY",
    "VCCA": "V_SUPPLY_A",
    "VCC(A)": "V_SUPPLY_A",
    "VREF1": "V_SUPPLY_A",
    "VCCB": "V_SUPPLY_B",
    "VCC(B)": "V_SUPPLY_B",
    "VREF2": "V_SUPPLY_B",
}

_ENUM_TEXT_SYNONYMS: dict[str, str] = {
    "fundamental mode": "fundamental",
    "基频": "fundamental",
    "陶瓷": "ceramic",
    "ceramic tube": "ceramic",
    "ceramic tube current fuse": "ceramic",
}

_COND_KEY_ALIASES: dict[str, str] = {
    "TAMB": "TA",
    "T_AMB": "TA",
    "T_A": "TA",
    "T_J": "TJ",
    "T_C": "TC",
    "IDS": "ID",
    "I_D": "ID",
    "I_DS": "ID",
    "I_OH": "IOH",
    "I_OL": "IOL",
    "I_O": "IO",
    "V_CC": "VCC",
    "V_DD": "VDD",
    "V_GS": "VGS",
    "V_DS": "VDS",
    "V_IN": "VIN",
    "V_OUT": "VOUT",
}


@dataclass(frozen=True)
class RawCandidateFact:
    """Unvalidated structured candidate returned by an extractor."""

    parameter_key: str
    raw_name: str | None = None
    raw_symbol: str | None = None
    section_domain: SectionDomain = SectionDomain.OTHER
    status: ExtractionStatus = ExtractionStatus.FOUND
    value_min: str | None = None
    value_typ: str | None = None
    value_max: str | None = None
    value_nominal: str | None = None
    raw_unit: str | None = None
    conditions: dict[str, str] | None = None
    raw_condition_text: str = ""
    applicable_mpn: list[str] | None = None
    package: str | None = None
    footnotes: list[str] | None = None
    evidence_chunk_ids: list[str] | None = None
    evidence_quote: str = ""
    notes: str = ""


def clean_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    if stripped.lower() in _MISSING_SENTINELS:
        return None
    return stripped


def _strip_numeric_formatting(text: str) -> str:
    """Normalize unicode minus signs and strip thousands-separator commas."""
    normalized = text.strip().replace("−", "-").replace("–", "-").replace("—", "-")
    return _THOUSANDS_RE.sub("", normalized)


def normalize_unit(
    unit: str | None, dimension: ParameterDimension
) -> tuple[float | None, str | None]:
    """Return (multiplier_to_canonical, canonical_unit) or (None, None) if invalid."""
    cleaned = clean_optional_text(unit)
    if cleaned is None:
        return None, None
    compact = cleaned.replace(" ", "")
    # Distinguish MΩ / MOhm (megaohm) from mΩ / mOhm (milliohm) before lowercasing.
    if dimension is ParameterDimension.RESISTANCE and compact in {"MΩ", "Mω", "MOhm", "MOhms"}:
        return 1e6, "Ohm"
    if dimension is ParameterDimension.TEMPERATURE:
        low = compact.lower()
        if low in _TEMPERATURE_UNITS:
            return (1.0, "C") if low != "k" else (1.0, "K")
        return None, None
    table = _UNIT_FACTORS.get(dimension)
    if table is None:
        return 1.0, cleaned
    low = compact.lower()
    if low in table:
        return table[low]
    return None, None


def _unit_belongs_to_other_dimension(
    unit: str | None, expected_dimension: ParameterDimension
) -> ParameterDimension | None:
    """Return the conflicting dimension if ``unit`` clearly belongs to another physical unit."""
    if expected_dimension in {ParameterDimension.ENUM, ParameterDimension.TEXT}:
        return None
    cleaned = clean_optional_text(unit)
    if cleaned is None:
        return None
    if normalize_unit(cleaned, expected_dimension)[0] is not None:
        return None
    for other_dim in _UNIT_FACTORS:
        if other_dim is expected_dimension:
            continue
        if normalize_unit(cleaned, other_dim)[0] is not None:
            return other_dim
    if (
        expected_dimension is not ParameterDimension.TEMPERATURE
        and normalize_unit(cleaned, ParameterDimension.TEMPERATURE)[0] is not None
    ):
        return ParameterDimension.TEMPERATURE
    return None


def _convert_numeric(
    raw_value: float, raw_unit: str | None, dimension: ParameterDimension
) -> tuple[float | None, str | None]:
    if dimension is ParameterDimension.TEMPERATURE:
        _, parsed_unit = normalize_unit(raw_unit, dimension)
        if parsed_unit == "K":
            return round(raw_value - 273.15, 6), "C"
        if parsed_unit == "C" or raw_unit is None:
            return raw_value, "C"
        return None, None
    if dimension in {ParameterDimension.ENUM, ParameterDimension.TEXT}:
        return None, clean_optional_text(raw_unit)
    factor, canonical = normalize_unit(raw_unit, dimension)
    if factor is None or canonical is None:
        return None, None
    converted = raw_value * factor
    if not math.isfinite(converted):
        return None, None
    return float(f"{converted:.12g}"), canonical


def normalize_expression(expr: str) -> str:
    """Canonicalize whitespace, multiplication signs, implicit products, and supply casing."""
    text = expr.strip()
    text = re.sub(r"\\(?:times|cdot)\b", "*", text)
    text = text.replace("×", "*").replace("·", "*").replace("−", "-").replace("–", "-")
    text = text.replace("—", "-").replace("\\", "").replace("{", "").replace("}", "")
    text = re.sub(r"\bV_([A-Za-z0-9()]+)", lambda m: f"V{m.group(1).upper()}", text)
    text = re.sub(r"\bI_([A-Za-z0-9()]+)", lambda m: f"I{m.group(1).upper()}", text)
    # Strip trailing standalone unit word like "V" if duplicated at the end of an expression.
    text = re.sub(r"\s+(?:V|mV|A|mA|uA|µA|Ohm|Ω|Hz|s)$", "", text)
    # Convert '0.3 x VCC' -> '0.3 * VCC', '0.3VDD' -> '0.3 * VDD', and '0.3 VDD' -> '0.3 * VDD'.
    text = re.sub(r"(?<=[\d.])\s*[xX]\s*(?=[A-Za-z])", " * ", text)
    text = re.sub(r"(?<=\d)(?=[A-Za-z])", " * ", text)
    text = re.sub(r"(?<=[\d.])\s+(?=(?:V|I)[A-Za-z0-9_]*\b)", " * ", text)
    text = re.sub(r"^\+\s*", "", text)
    text = re.sub(r"\s*([+\-*/])\s*", r" \1 ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _affine_expression(expr: str) -> tuple[str | None, float, float] | None:
    """Parse a linear rail expression into (variable, slope, intercept)."""
    compact = re.sub(r"\s+", "", normalize_expression(expr)).upper()
    var_pat = r"[A-Z][A-Z0-9_()]*"
    if m := re.match(rf"^({var_pat})$", compact):
        return (m.group(1), 1.0, 0.0)
    if m := re.match(rf"^([+-]?(?:\d+(?:\.\d+)?|\.\d+))\*({var_pat})$", compact):
        return (m.group(2), float(m.group(1)), 0.0)
    if m := re.match(rf"^({var_pat})\*([+-]?(?:\d+(?:\.\d+)?|\.\d+))$", compact):
        return (m.group(1), float(m.group(2)), 0.0)
    if m := re.match(r"^([+-]?(?:\d+(?:\.\d+)?|\.\d+))$", compact):
        return (None, 0.0, float(m.group(1)))
    if m := re.match(
        rf"^([+-]?(?:\d+(?:\.\d+)?|\.\d+))\*({var_pat})([+-](?:\d+(?:\.\d+)?|\.\d+))$", compact
    ):
        return (m.group(2), float(m.group(1)), float(m.group(3)))
    if m := re.match(rf"^({var_pat})([+-](?:\d+(?:\.\d+)?|\.\d+))$", compact):
        return (m.group(1), 1.0, float(m.group(2)))
    return None


def _normalize_enum_text(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", text.strip()).lower()
    return _ENUM_TEXT_SYNONYMS.get(cleaned, cleaned)


def expressions_equivalent(
    a: str | None, b: str | None, *, alias_power_rails: bool = False
) -> bool:
    """Compare normalized expressions algebraically (and enum/text synonyms)."""
    if not a and not b:
        return True
    if not a or not b:
        return False
    if _normalize_enum_text(a) == _normalize_enum_text(b):
        return True
    fa, fb = _affine_expression(a), _affine_expression(b)
    if fa is None or fb is None:
        return normalize_expression(a).lower() == normalize_expression(b).lower()
    va, vb = fa[0], fb[0]
    if alias_power_rails:
        va = _POWER_RAIL_ALIASES.get(va, va) if va else None
        vb = _POWER_RAIL_ALIASES.get(vb, vb) if vb else None
    if va != vb:
        return False
    return math.isclose(fa[1], fb[1], rel_tol=1e-4, abs_tol=1e-12) and math.isclose(
        fa[2], fb[2], rel_tol=1e-4, abs_tol=1e-12
    )


def _split_value_and_inline_unit(
    text: str, default_unit: str | None, dimension: ParameterDimension
) -> tuple[str, str | None]:
    """Extract an inline unit suffix such as '3300 mV', '3.7 °C/W', or '47 uF' when present."""
    stripped = _strip_numeric_formatting(text)
    match = re.match(
        r"^([+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?)\s*"
        r"([a-zA-Z°℃µμΩω%/]+)$",
        stripped,
    )
    if match:
        num_part, suffix = match.group(1), match.group(2)
        factor, _ = normalize_unit(suffix, dimension)
        if factor is not None:
            return num_part, suffix
    return stripped, default_unit


def _infer_dimension_from_unit(unit: str | None) -> ParameterDimension | None:
    """Best-effort physical dimension inference for unit-bearing free-form TEXT parameters."""
    cleaned = clean_optional_text(unit)
    if cleaned is None:
        return None
    compact = cleaned.replace(" ", "")
    low = compact.lower()
    if low in _TEMPERATURE_UNITS:
        return ParameterDimension.TEMPERATURE
    if compact in {"MΩ", "Mω", "MOhm", "MOhms"}:
        return ParameterDimension.RESISTANCE
    for dim, table in _UNIT_FACTORS.items():
        if dim is ParameterDimension.CHARGE and low == "c":
            continue
        if low in table:
            return dim
    return None


def _looks_numeric_slot(text: str | None) -> bool:
    if not text:
        return False
    stripped = _strip_numeric_formatting(text)
    if (
        _NUM_RE.match(stripped)
        or _SYMMETRIC_TOL_RE.match(stripped)
        or _TOLERANCE_RE.match(stripped)
    ):
        return True
    if _INEQ_UPPER_RE.match(stripped) or _INEQ_LOWER_RE.match(stripped):
        return True
    # Inline numeric with unit suffix (e.g. "1.5 uA", "3.7 °C/W") or simple numeric range.
    if re.match(
        r"^[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?\s*[a-zA-Z°℃µμΩω%/]+$", stripped
    ):
        return True
    stripped_units = re.sub(
        r"\s*(?:°C/W|℃/W|C/W|K/W|°C|℃|C|mm|mil|in|V|mV|A|mA|uA|µA|Ω|Ohm)\b",
        "",
        stripped,
        flags=re.I,
    )
    return bool(_RANGE_RE.match(stripped_units))


def _expand_symmetric_slot(
    slots: dict[str, str | None],
    slot_name: str,
    unit: str | None,
    dimension: ParameterDimension,
) -> str | None:
    raw_val = slots.get(slot_name)
    if not raw_val:
        return unit
    sym_match = _SYMMETRIC_TOL_RE.match(_strip_numeric_formatting(raw_val))
    if not sym_match:
        return unit
    mag = float(sym_match.group(1))
    inline_u = sym_match.group(2)
    if inline_u and unit is None and normalize_unit(inline_u, dimension)[0] is not None:
        unit = inline_u
    slots["min"] = f"{-abs(mag):g}"
    slots["max"] = f"{abs(mag):g}"
    if slot_name == "nominal":
        slots["nominal"] = None
    return unit


def _preferred_bound_slot(spec: ParameterSpec) -> str | None:
    """Choose the primary bound slot when MinerU colspan duplicates one value across columns."""
    quals = set(spec.expected_qualifiers)
    if "min" in quals and "max" not in quals:
        return "min"
    if "max" in quals and "min" not in quals:
        return "max"
    if spec.key.endswith("_max") or spec.key in {"vol", "vil"}:
        return "max"
    if spec.key.endswith("_min") or spec.key in {"voh", "vih"}:
        return "min"
    return "typ" if "typ" in quals else None


def parse_and_normalize_values(
    raw: RawParameterValues,
    spec: ParameterSpec,
) -> tuple[ValueType, NormalizedParameterValues, list[str]]:
    """Parse raw min/typ/max/nominal values into canonical numbers or expressions."""
    warnings: list[str] = []
    unit = clean_optional_text(raw.unit)
    slots: dict[str, str | None] = {
        "min": clean_optional_text(raw.min),
        "typ": clean_optional_text(raw.typ),
        "max": clean_optional_text(raw.max),
        "nominal": clean_optional_text(raw.nominal),
    }

    effective_dimension = spec.dimension
    effective_canonical_unit = spec.canonical_unit
    if spec.dimension is ParameterDimension.TEXT and spec.canonical_unit is None:
        inferred_dim = _infer_dimension_from_unit(unit)
        if inferred_dim is None:
            for slot_val in slots.values():
                if not slot_val:
                    continue
                m = re.search(r"([a-zA-Z°℃µμΩω%/]+)\s*$", slot_val.strip())
                if m:
                    candidate_dim = _infer_dimension_from_unit(m.group(1))
                    if candidate_dim is not None:
                        inferred_dim = candidate_dim
                        break
        if inferred_dim is not None and any(_looks_numeric_slot(v) for v in slots.values()):
            effective_dimension = inferred_dim
            _, effective_canonical_unit = normalize_unit(unit, inferred_dim)

    if effective_dimension in {ParameterDimension.ENUM, ParameterDimension.TEXT}:
        value_type = (
            ValueType.ENUM if effective_dimension is ParameterDimension.ENUM else ValueType.TEXT
        )
        return (
            value_type,
            NormalizedParameterValues(
                expression_min=slots["min"],
                expression_typ=slots["typ"],
                expression_max=slots["max"],
                expression_nominal=slots["nominal"],
                unit=unit,
            ),
            warnings,
        )

    # Expand inequalities written inside nominal (e.g. "<7pF" -> max="7pF", ">=10uF" -> min="10uF").
    if slots["nominal"]:
        upper_m = _INEQ_UPPER_RE.match(slots["nominal"])
        lower_m = _INEQ_LOWER_RE.match(slots["nominal"])
        if upper_m and slots["max"] is None:
            slots["max"] = upper_m.group(1)
            slots["nominal"] = None
        elif lower_m and slots["min"] is None:
            slots["min"] = lower_m.group(1)
            slots["nominal"] = None

    # Strip redundant inequality prefixes from explicit min/max slots (e.g. max="<7pF" -> "7pF").
    if slots["max"] and (upper_m := _INEQ_UPPER_RE.match(slots["max"])):
        slots["max"] = upper_m.group(1)
    if slots["min"] and (lower_m := _INEQ_LOWER_RE.match(slots["min"])):
        slots["min"] = lower_m.group(1)

    # Expand range written inside nominal (e.g. "2.7 to 5.5" or "-40℃ ~ +85℃") into min/max.
    if slots["nominal"] and slots["min"] is None and slots["max"] is None:
        nom_clean = _strip_numeric_formatting(slots["nominal"])
        # Strip inline temperature/unit markers around range endpoints before matching.
        nom_for_range = re.sub(
            r"\s*(?:°C/W|℃/W|C/W|K/W|°C|℃|C|mm|mil|in|V|mV|A|mA)\b",
            "",
            nom_clean,
            flags=re.IGNORECASE,
        )
        range_match = _RANGE_RE.match(nom_for_range)
        if range_match:
            slots["min"] = range_match.group(1)
            slots["max"] = range_match.group(2)
            slots["nominal"] = None

    # Expand symmetric plus/minus in nominal, max, min, or duplicated min==max ("±20" -> -20..+20).
    if slots["nominal"] and slots["min"] is None and slots["max"] is None:
        unit = _expand_symmetric_slot(slots, "nominal", unit, effective_dimension)
    elif slots["max"] and slots["min"] is None:
        unit = _expand_symmetric_slot(slots, "max", unit, effective_dimension)
    elif slots["min"] and slots["max"] is None:
        unit = _expand_symmetric_slot(slots, "min", unit, effective_dimension)
    elif (
        slots["min"]
        and slots["max"]
        and _strip_numeric_formatting(slots["min"]) == _strip_numeric_formatting(slots["max"])
        and _SYMMETRIC_TOL_RE.match(_strip_numeric_formatting(slots["max"]))
    ):
        unit = _expand_symmetric_slot(slots, "max", unit, effective_dimension)
    if (
        slots["nominal"]
        and slots["min"] is not None
        and slots["max"] is not None
        and _SYMMETRIC_TOL_RE.match(_strip_numeric_formatting(slots["nominal"]))
    ):
        slots["nominal"] = None

    # Expand tolerance written inside nominal (e.g. "3.3 ± 2%") into min/nom/max.
    if slots["nominal"]:
        tol_match = _TOLERANCE_RE.match(_strip_numeric_formatting(slots["nominal"]))
        if tol_match:
            base = float(tol_match.group(1))
            delta = float(tol_match.group(2))
            if tol_match.group(3) == "%":
                delta = abs(base) * (delta / 100.0)
            slots["nominal"] = f"{base:g}"
            slots["min"] = slots["min"] or f"{base - delta:g}"
            slots["max"] = slots["max"] or f"{base + delta:g}"

    norm_nums: dict[str, float | None] = {"min": None, "typ": None, "max": None, "nominal": None}
    norm_exprs: dict[str, str | None] = {"min": None, "typ": None, "max": None, "nominal": None}
    resolved_unit: str | None = effective_canonical_unit
    has_numeric = False
    has_expression = False

    for slot, raw_text in slots.items():
        if raw_text is None:
            continue
        cleaned_text, slot_unit = _split_value_and_inline_unit(raw_text, unit, effective_dimension)
        effective_unit = slot_unit or effective_canonical_unit
        if _NUM_RE.match(cleaned_text):
            numeric_val = float(cleaned_text)
            converted, canonical = _convert_numeric(
                numeric_val, effective_unit, effective_dimension
            )
            if converted is None:
                warnings.append(
                    f"unit '{effective_unit}' is incompatible with "
                    f"dimension '{effective_dimension.value}'"
                )
                norm_exprs[slot] = raw_text
                has_expression = True
            else:
                norm_nums[slot] = converted
                resolved_unit = canonical or resolved_unit
                has_numeric = True
        else:
            norm_exprs[slot] = normalize_expression(cleaned_text)
            has_expression = True

    if (
        unit is not None
        and effective_dimension not in {ParameterDimension.ENUM, ParameterDimension.TEXT}
        and normalize_unit(unit, effective_dimension)[0] is None
    ):
        warnings.append(
            f"raw unit '{unit}' could not be matched to dimension '{effective_dimension.value}'"
        )

    # Clean MinerU HTML colspan duplication where one single bound value was replicated into
    # min == typ == max (e.g. VOH 1.2 / 1.2 / 1.2) or min == max on a one-sided bound (e.g. VDS).
    preferred_slot = _preferred_bound_slot(spec)
    if preferred_slot is not None:
        n_min_c, n_typ_c, n_max_c = norm_nums["min"], norm_nums["typ"], norm_nums["max"]
        if (
            n_min_c is not None
            and n_typ_c is not None
            and n_max_c is not None
            and math.isclose(n_min_c, n_typ_c, rel_tol=1e-6, abs_tol=1e-15)
            and math.isclose(n_typ_c, n_max_c, rel_tol=1e-6, abs_tol=1e-15)
        ):
            for s_key in ("min", "typ", "max"):
                if s_key != preferred_slot:
                    norm_nums[s_key] = None
        elif (
            n_min_c is not None
            and n_max_c is not None
            and n_typ_c is None
            and math.isclose(n_min_c, n_max_c, rel_tol=1e-6, abs_tol=1e-15)
            and preferred_slot in {"min", "max"}
        ):
            other_slot = "max" if preferred_slot == "min" else "min"
            norm_nums[other_slot] = None

        e_min_c, e_typ_c, e_max_c = norm_exprs["min"], norm_exprs["typ"], norm_exprs["max"]
        if e_min_c and e_typ_c and e_max_c and e_min_c == e_typ_c == e_max_c:
            for s_key in ("min", "typ", "max"):
                if s_key != preferred_slot:
                    norm_exprs[s_key] = None

    # Ordering check: min <= typ <= max, allowing P-channel magnitude-ordered negative specs
    # (e.g. VGS(th) min=-1.0 V, typ=-1.5 V, max=-2.5 V where all present bounds are <= 0).
    n_min, n_typ, n_max = norm_nums["min"], norm_nums["typ"], norm_nums["max"]
    present_bounds = [v for v in (n_min, n_typ, n_max) if v is not None]
    is_negative_magnitude_ordered = (
        len(present_bounds) >= 2
        and all(v <= 0 for v in present_bounds)
        and (n_min is None or n_typ is None or n_min >= n_typ)
        and (n_typ is None or n_max is None or n_typ >= n_max)
        and (n_min is None or n_max is None or n_min >= n_max)
    )
    if not is_negative_magnitude_ordered:
        if n_min is not None and n_max is not None and n_min > n_max:
            warnings.append(f"ordering_violation: min ({n_min}) > max ({n_max})")
        if n_min is not None and n_typ is not None and n_min > n_typ:
            warnings.append(f"ordering_violation: min ({n_min}) > typ ({n_typ})")
        if n_typ is not None and n_max is not None and n_typ > n_max:
            warnings.append(f"ordering_violation: typ ({n_typ}) > max ({n_max})")

    if has_expression and not has_numeric:
        value_type = ValueType.EXPRESSION
    elif has_numeric and n_min is not None and n_max is not None and n_typ is None:
        value_type = ValueType.RANGE
    elif has_numeric:
        value_type = ValueType.NUMERIC
    elif has_expression:
        value_type = ValueType.EXPRESSION
    else:
        value_type = ValueType.TEXT

    normalized = NormalizedParameterValues(
        min=norm_nums["min"],
        typ=norm_nums["typ"],
        max=norm_nums["max"],
        nominal=norm_nums["nominal"],
        expression_min=norm_exprs["min"],
        expression_typ=norm_exprs["typ"],
        expression_max=norm_exprs["max"],
        expression_nominal=norm_exprs["nominal"],
        unit=resolved_unit,
    )
    return value_type, normalized, warnings


def is_symbol_confused(
    raw_symbol: str | None,
    raw_name: str | None,
    spec: ParameterSpec,
    known_symbols: set[str],
) -> bool:
    """Reject strict symbol mismatches like matching 'VO' when target is 'VOH'."""
    symbol = clean_optional_text(raw_symbol)
    if symbol is None or not spec.symbols:
        return False
    canonical_targets = {_normalize_symbol_token(s) for s in spec.symbols}
    actual = _normalize_symbol_token(symbol)
    if actual in canonical_targets:
        return False
    # If the extracted symbol is explicitly a different known symbol (e.g. VO vs VOH),
    # reject unless the raw parameter name clearly matches one of the target's aliases.
    normalized_known = {_normalize_symbol_token(s) for s in known_symbols}
    if actual in normalized_known:
        name_low = (raw_name or "").lower()
        return not any(alias.lower() in name_low for alias in spec.aliases)
    return False


def _normalize_symbol_token(symbol: str) -> str:
    return re.sub(r"[\s_]+", "", symbol).upper()


_GREEK_QUOTE_MAP: tuple[tuple[str, str], ...] = (
    ("θ", "theta"),
    ("Θ", "theta"),
    ("ψ", "psi"),
    ("Ψ", "psi"),
    ("µ", "u"),
    ("μ", "u"),
    ("Ω", "ohm"),
    ("ω", "ohm"),
)


def _quote_tokens(text: str) -> list[str]:
    """Extract normalized alphanumeric/CJK tokens, stripping MinerU table/LaTeX/Greek markup."""
    cleaned = re.sub(r"\bcolumn_\d+\s*:", " ", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"\\(?:mathrm|mathsf|text|mathbf|mathit|operatorname|rm)\b", "", cleaned)
    cleaned = re.sub(r"\\mu\b", "u", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\\omega\b", "ohm", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\\(?:times|cdot|pm)\b", " ", cleaned, flags=re.IGNORECASE)
    for greek, word in _GREEK_QUOTE_MAP:
        cleaned = cleaned.replace(greek, word)
    cleaned = re.sub(r"[\\{}$_]+", "", cleaned)
    cleaned = re.sub(r"[|`~*]+", " ", cleaned).lower()
    tokens: list[str] = []
    for raw in re.findall(r"[a-z0-9.]+|[\u4e00-\u9fff]+", cleaned):
        tok = raw.strip(".")
        if len(tok) >= 2:
            tokens.append(tok)
    return tokens


def _quote_matches_chunk(quote: str, chunk_text: str) -> bool:
    """Return True when ``quote`` is grounded in ``chunk_text`` ignoring table/LaTeX markup."""
    if not quote:
        return False
    if quote in chunk_text:
        return True
    q_tokens = _quote_tokens(quote)
    if not q_tokens:
        return False
    c_token_list = _quote_tokens(chunk_text)
    c_tokens = set(c_token_list)
    c_compact = "".join(c_token_list)
    matched = sum(
        1 for tok in q_tokens if tok in c_tokens or (len(tok) >= 4 and tok in c_compact)
    )
    return matched >= 2 and (matched / len(q_tokens)) >= 0.6


def _evidence_grounding_ok(raw_values: RawParameterValues, chunks: Sequence[Chunk]) -> bool:
    """Verify at least one primary numeric/expression token appears in cited chunk text."""
    combined = " ".join(f"{chunk.text} {chunk.row_text or ''}" for chunk in chunks).lower()
    combined_no_commas = _THOUSANDS_RE.sub("", combined)
    tokens: list[str] = []
    for raw_text in (raw_values.min, raw_values.typ, raw_values.max, raw_values.nominal):
        if not raw_text:
            continue
        cleaned = _strip_numeric_formatting(raw_text).lower()
        if cleaned in _MISSING_SENTINELS:
            continue
        num_match = _LEADING_NUM_RE.search(cleaned)
        if num_match:
            tokens.append(num_match.group(1).lstrip("+"))
        elif len(cleaned) >= 2:
            tokens.append(cleaned)
    if not tokens:
        return True
    return any(token in combined or token in combined_no_commas for token in tokens)


def normalize_condition_text(text: str) -> str:
    """Normalize a single condition string for deterministic deduplication/comparison."""
    cleaned = re.sub(r"\s+", " ", text.strip())
    cleaned = cleaned.replace("℃", "°C").replace("μ", "u").replace("µ", "u").replace("Ω", "Ohm")
    cleaned = cleaned.replace("−", "-").replace("–", "-")
    return cleaned.lower()


def normalize_condition_key_name(key: str) -> str:
    """Normalize condition key aliases without merging physically distinct bases (TA != TJ)."""
    compact = re.sub(r"\s+", "", key).upper()
    return _COND_KEY_ALIASES.get(compact, compact)


def canonical_condition_key(conditions: dict[str, str], raw_condition_text: str) -> str:
    """Stable canonical key representing the condition scope of a fact."""
    if conditions:
        parts: list[str] = []
        norm_map: dict[str, str] = {}
        for raw_key, raw_val in conditions.items():
            key = normalize_condition_key_name(raw_key)
            val = _normalize_condition_value(key, raw_val)
            norm_map[key] = val
        for key in sorted(norm_map):
            parts.append(f"{key}={norm_map[key]}")
        return ";".join(parts)
    if raw_condition_text.strip():
        return normalize_condition_text(raw_condition_text)
    return "default"


def _detect_side_scope(conditions: dict[str, str], raw_condition_text: str) -> str | None:
    text = " ".join(
        [raw_condition_text, *(f"{k} {v}" for k, v in conditions.items())]
    ).upper()
    has_a = any(
        tok in text
        for tok in (
            "A-SIDE",
            "A SIDE",
            "SIDE A",
            "SDA_A",
            "SCL_A",
            "SDAA",
            "SCLA",
            "SDA1",
            "SCL1",
            "VCCA",
            "VREF1",
        )
    )
    has_b = any(
        tok in text
        for tok in (
            "B-SIDE",
            "B SIDE",
            "SIDE B",
            "SDA_B",
            "SCL_B",
            "SDAB",
            "SCLB",
            "SDA2",
            "SCL2",
            "VCCB",
            "VREF2",
        )
    )
    if has_a and not has_b:
        return "A"
    if has_b and not has_a:
        return "B"
    if re.search(r"\bEN\b", text) and not has_a and not has_b:
        return "EN"
    return None


def comparison_condition_map(
    spec: ParameterSpec,
    conditions: dict[str, str],
    raw_condition_text: str,
) -> dict[str, str]:
    """Extract normalized key-condition map scoped strictly to ``spec.key_conditions``."""
    if not spec.key_conditions:
        return {}
    allowed_keys = {normalize_condition_key_name(k) for k in spec.key_conditions}
    # Normalize single-rail supply aliases (VCC/VDD/AVDD -> V_SUPPLY) when spec lists VCC or VDD.
    unify_single_rail = bool(allowed_keys & {"VCC", "VDD"})

    result: dict[str, str] = {}
    side = _detect_side_scope(conditions, raw_condition_text)
    if side is not None:
        result["SIDE"] = side

    for raw_key, raw_val in conditions.items():
        norm_key = normalize_condition_key_name(raw_key)
        # Map IO -> IOH / IOL when the spec expects directional output current.
        if norm_key == "IO":
            if "IOH" in allowed_keys:
                norm_key = "IOH"
            elif "IOL" in allowed_keys:
                norm_key = "IOL"
        if unify_single_rail and norm_key in {"VCC", "VDD", "AVDD"}:
            result["V_SUPPLY"] = _normalize_condition_value("VCC", raw_val)
            continue
        if norm_key in allowed_keys:
            result[norm_key] = _normalize_condition_value(norm_key, raw_val)
    return result


def comparison_condition_key(
    spec: ParameterSpec,
    conditions: dict[str, str],
    raw_condition_text: str,
) -> str:
    """Canonical condition bucket key for cross-document comparison."""
    cond_map = comparison_condition_map(spec, conditions, raw_condition_text)
    if not cond_map:
        return "default"
    return ";".join(f"{k}={cond_map[k]}" for k in sorted(cond_map))


def _normalize_condition_value(key: str, value: str) -> str:
    text = _strip_numeric_formatting(value)
    key_up = normalize_condition_key_name(key)
    if key_up == "AMBIENT_OR_JUNCTION":
        low = text.lower()
        if "junction" in low or re.search(r"\bt_?j\b", low):
            return "junction"
        if "ambient" in low or "free-air" in low or re.search(r"\bt_?a\b", low):
            return "ambient"
    dimension: ParameterDimension | None = None
    if key_up in {"TA", "TJ", "TC", "TEMP", "TEMPERATURE"}:
        dimension = ParameterDimension.TEMPERATURE
    elif key_up.startswith("V"):
        dimension = ParameterDimension.VOLTAGE
    elif key_up.startswith("I"):
        dimension = ParameterDimension.CURRENT
    elif key_up.startswith("R") or key_up == "ESR":
        dimension = ParameterDimension.RESISTANCE
    elif key_up.startswith("C"):
        dimension = ParameterDimension.CAPACITANCE
    elif key_up in {"F", "F0", "FREQ"}:
        dimension = ParameterDimension.FREQUENCY
    if dimension is not None:
        num_part, parsed_unit = _split_value_and_inline_unit(text, None, dimension)
        if _NUM_RE.match(num_part) and parsed_unit is not None:
            converted, canonical = _convert_numeric(float(num_part), parsed_unit, dimension)
            if converted is not None and canonical is not None:
                return f"{converted:g}{canonical}"
    return normalize_condition_text(text)


def _mpn_matches(applicable_mpn: Sequence[str], target_mpn: str | None) -> bool:
    if not target_mpn or not applicable_mpn:
        return True
    target = target_mpn.strip().upper()
    for candidate in applicable_mpn:
        cand = candidate.strip().upper()
        if not cand or cand in {"ALL", "GENERIC", "*"}:
            return True
        if cand == target or target.startswith(cand) or cand.startswith(target):
            return True
    return False


def _values_equivalent(
    a: NormalizedParameterValues,
    b: NormalizedParameterValues,
    *,
    alias_power_rails: bool = False,
) -> bool:
    if (a.unit or "").lower() != (b.unit or "").lower():
        return False
    for slot in ("min", "typ", "max", "nominal"):
        va = getattr(a, slot)
        vb = getattr(b, slot)
        if va is None and vb is None:
            continue
        if va is None or vb is None:
            return False
        if (va < 0) != (vb < 0):
            return False
        if not math.isclose(va, vb, rel_tol=1e-4, abs_tol=1e-15):
            return False
    for slot in ("expression_min", "expression_typ", "expression_max", "expression_nominal"):
        ea = getattr(a, slot)
        eb = getattr(b, slot)
        if not expressions_equivalent(ea, eb, alias_power_rails=alias_power_rails):
            return False
    return True


def _candidate_rank(
    fact: ExtractedParameterFact,
    spec: ParameterSpec,
    target_mpn: str | None,
) -> tuple[int, int, int, int]:
    if not spec.allowed_domains:
        domain_score = 2
    elif fact.section_domain in spec.allowed_domains:
        # Earlier entries in allowed_domains carry higher priority (e.g. ROC > Abs Max > OTHER).
        idx = spec.allowed_domains.index(fact.section_domain)
        domain_score = len(spec.allowed_domains) - idx + 1
    else:
        domain_score = 0
    symbol_score = 0
    if fact.raw_symbol and spec.symbols:
        targets = {_normalize_symbol_token(s) for s in spec.symbols}
        if _normalize_symbol_token(fact.raw_symbol) in targets:
            symbol_score = 2
    has_mpn_match = bool(
        target_mpn and fact.applicable_mpn and _mpn_matches(fact.applicable_mpn, target_mpn)
    )
    mpn_score = 1 if has_mpn_match else 0
    warning_penalty = -len(fact.warnings)
    return (domain_score, symbol_score, mpn_score, warning_penalty)


_FALLBACK_DOMAINS = frozenset(
    {
        SectionDomain.APPLICATION_NOTES,
        SectionDomain.OTHER,
        SectionDomain.PACKAGE_ORDERING,
    }
)


def _merge_fact_evidence(
    primary: ExtractedParameterFact, secondary: ExtractedParameterFact
) -> ExtractedParameterFact:
    seen_chunks = {ev.chunk_id for ev in primary.evidence}
    extra_ev = [ev for ev in secondary.evidence if ev.chunk_id not in seen_chunks]
    merged_footnotes = list(dict.fromkeys([*primary.footnotes, *secondary.footnotes]))
    return primary.model_copy(
        update={
            "evidence": [*primary.evidence, *extra_ev],
            "footnotes": merged_footnotes,
        }
    )


def _prune_fallback_and_duplicate_facts(
    found_items: list[ExtractedParameterFact],
    spec: ParameterSpec,
) -> list[ExtractedParameterFact]:
    """Keep authoritative primary-table facts over fallback prose/notes and collapse duplicates."""
    items = list(found_items)
    core_allowed = [d for d in spec.allowed_domains if d not in _FALLBACK_DOMAINS]
    if core_allowed:
        core_items = [item for item in items if item.section_domain in core_allowed]
        if core_items:
            items = core_items

    # When ROC is explicitly preferred before Absolute Maximum Ratings (e.g. operating_temperature),
    # drop Abs Max entries once valid ROC operating limits are present (while preserving Abs Max Tj
    # on discrete MOSFETs that lack a Recommended Operating table).
    if (
        SectionDomain.RECOMMENDED_OPERATING in spec.allowed_domains
        and SectionDomain.ABSOLUTE_MAX_RATINGS in spec.allowed_domains
        and spec.allowed_domains.index(SectionDomain.RECOMMENDED_OPERATING)
        < spec.allowed_domains.index(SectionDomain.ABSOLUTE_MAX_RATINGS)
    ):
        roc_items = [
            item for item in items if item.section_domain is SectionDomain.RECOMMENDED_OPERATING
        ]
        if roc_items:
            items = [
                item
                for item in items
                if item.section_domain is not SectionDomain.ABSOLUTE_MAX_RATINGS
            ]

    # Collapse equivalent-value duplicates within the same document whose key-condition scope
    # (or unscoped prose copy) matches, without merging distinct values.
    collapsed: list[ExtractedParameterFact] = []
    for item in items:
        item_mpn = tuple(sorted(m.upper() for m in item.applicable_mpn))
        item_cmp_key = comparison_condition_key(spec, item.conditions, item.raw_condition_text)
        item_is_unscoped = not item.conditions and not item.raw_condition_text.strip()
        merged = False
        for idx, existing in enumerate(collapsed):
            existing_mpn = tuple(sorted(m.upper() for m in existing.applicable_mpn))
            if item_mpn != existing_mpn:
                continue
            if not _values_equivalent(existing.normalized_values, item.normalized_values):
                continue
            existing_cmp_key = comparison_condition_key(
                spec, existing.conditions, existing.raw_condition_text
            )
            existing_is_unscoped = (
                not existing.conditions and not existing.raw_condition_text.strip()
            )
            same_key_scope = bool(spec.key_conditions) and item_cmp_key == existing_cmp_key
            if same_key_scope or item_is_unscoped or existing_is_unscoped:
                # Prefer keeping whichever entry carries richer condition metadata.
                if existing_is_unscoped and not item_is_unscoped:
                    collapsed[idx] = _merge_fact_evidence(item, existing)
                else:
                    collapsed[idx] = _merge_fact_evidence(existing, item)
                merged = True
                break
        if not merged:
            collapsed.append(item)
    return collapsed


def _make_fact_id(
    document_id: str,
    artifact_version: str,
    parameter_key: str,
    condition_key: str,
    ordinal: int,
) -> str:
    digest = hashlib.sha256(
        f"{document_id}:{artifact_version}:{parameter_key}:{condition_key}:{ordinal}".encode()
    ).hexdigest()[:16]
    return f"fact-{digest}"


def validate_and_merge_candidates(
    *,
    document: Document,
    catalog: DocumentCatalog,
    specs: Sequence[ParameterSpec],
    candidates: Sequence[RawCandidateFact],
    known_symbols: set[str],
    target_mpn: str | None = None,
    schema_version: str = "1.0.0",
    extractor_version: str = "1.0.0",
    extraction_method: str = "llm_structured_v1",
) -> list[ExtractedParameterFact]:
    """Deterministically validate, normalize, rank, and merge raw LLM candidates."""
    now = datetime.now(timezone.utc)
    spec_by_key = {spec.key: spec for spec in specs}
    grouped_valid: dict[str, list[ExtractedParameterFact]] = {spec.key: [] for spec in specs}
    grouped_non_found: dict[str, list[RawCandidateFact]] = {spec.key: [] for spec in specs}

    for candidate in candidates:
        spec = spec_by_key.get(candidate.parameter_key)
        if spec is None:
            continue
        if candidate.status is not ExtractionStatus.FOUND:
            grouped_non_found[spec.key].append(candidate)
            continue

        # 1. Domain guardrail (prevents Abs Max from hijacking Elec Char).
        if spec.excluded_domains and candidate.section_domain in spec.excluded_domains:
            continue
        warnings: list[str] = []
        if spec.allowed_domains and candidate.section_domain not in spec.allowed_domains:
            if candidate.section_domain is SectionDomain.ABSOLUTE_MAX_RATINGS:
                continue
            warnings.append(
                f"domain_outside_preferred: got {candidate.section_domain.value}, "
                f"expected {[d.value for d in spec.allowed_domains]}"
            )

        # 2. Anti-confusion exact symbol guard (blocks VO -> VOH hijacking).
        if is_symbol_confused(candidate.raw_symbol, candidate.raw_name, spec, known_symbols):
            continue

        # 3. Applicable MPN filtering.
        applicable_mpn = [m.strip() for m in (candidate.applicable_mpn or []) if m.strip()]
        if target_mpn and applicable_mpn and not _mpn_matches(applicable_mpn, target_mpn):
            continue

        # 4. Evidence integrity check: all chunk_ids must belong to this document's catalog.
        evidence_items: list[FactEvidence] = []
        resolved_chunks: list[Chunk] = []
        for chunk_id in dict.fromkeys(candidate.evidence_chunk_ids or []):
            entry = catalog.chunk_by_id.get(chunk_id)
            if entry is None:
                warnings.append(f"dropped_unknown_chunk_id:{chunk_id}")
                continue
            chunk = catalog.read_chunk(entry)
            if chunk.document_id != document.document_id:
                warnings.append(f"dropped_foreign_chunk_id:{chunk_id}")
                continue
            resolved_chunks.append(chunk)
            section = catalog.section_by_id.get(entry.section_id)
            bbox = (
                [chunk.bbox.x0, chunk.bbox.y0, chunk.bbox.x1, chunk.bbox.y1]
                if chunk.bbox is not None
                else None
            )
            # 引用必须来自当前块；模型摘录非原文子串时统一回填真实原文，仅对无依据编造记告警。
            source_parts = [chunk.text]
            if chunk.row_text and chunk.row_text != chunk.text:
                source_parts.append(chunk.row_text)
            if chunk.table_title:
                source_parts.append(chunk.table_title)
            if chunk.column_headers:
                source_parts.extend(chunk.column_headers)
            sec_title = section_title_for(section)
            if sec_title:
                source_parts.append(sec_title)
            source_haystack = " ".join(source_parts)
            quote = (candidate.evidence_quote or "").strip()
            if not quote or quote not in chunk.text:
                if quote and not _quote_matches_chunk(quote, source_haystack):
                    warnings.append("evidence_quote_replaced_with_source")
                quote = chunk.text[:240].strip()
            evidence_items.append(
                FactEvidence(
                    chunk_id=chunk.chunk_id,
                    page=chunk.page,
                    bbox=bbox,
                    section_id=section.section_id if section else None,
                    section_title=section_title_for(section),
                    quote=quote,
                )
            )
        if not evidence_items:
            # Groundedness red line: never publish a 'found' fact without valid document evidence.
            continue

        raw_values = RawParameterValues(
            min=clean_optional_text(candidate.value_min),
            typ=clean_optional_text(candidate.value_typ),
            max=clean_optional_text(candidate.value_max),
            nominal=clean_optional_text(candidate.value_nominal),
            unit=clean_optional_text(candidate.raw_unit),
        )
        if not any((raw_values.min, raw_values.typ, raw_values.max, raw_values.nominal)):
            continue

        # 5. Dimension mismatch guard: reject obvious vendor unit typos (e.g. 'mA' on voltage,
        # 'A' on resistance) unless inline units inside the slots override it with a valid unit.
        conflicting_dim = _unit_belongs_to_other_dimension(raw_values.unit, spec.dimension)
        if conflicting_dim is not None:
            has_valid_inline = False
            for raw_slot in (raw_values.min, raw_values.typ, raw_values.max, raw_values.nominal):
                if raw_slot is None:
                    continue
                _, inline_u = _split_value_and_inline_unit(raw_slot, None, spec.dimension)
                if inline_u is not None and normalize_unit(inline_u, spec.dimension)[0] is not None:
                    has_valid_inline = True
                    break
            if not has_valid_inline:
                continue

        if not _evidence_grounding_ok(raw_values, resolved_chunks):
            warnings.append("value_not_verbatim_in_cited_chunk")

        value_type, normalized_values, norm_warnings = parse_and_normalize_values(raw_values, spec)
        warnings.extend(norm_warnings)

        # Merge chunk footnotes with LLM-reported footnotes.
        footnotes = list(
            dict.fromkeys(
                [
                    *(candidate.footnotes or []),
                    *(fn for chunk in resolved_chunks for fn in chunk.footnotes),
                ]
            )
        )
        conditions = {
            k.strip(): v.strip()
            for k, v in (candidate.conditions or {}).items()
            if k.strip() and v.strip()
        }
        cond_key = canonical_condition_key(conditions, candidate.raw_condition_text)

        grouped_valid[spec.key].append(
            ExtractedParameterFact(
                fact_id=_make_fact_id(
                    document.document_id,
                    catalog.fingerprint,
                    spec.key,
                    cond_key,
                    len(grouped_valid[spec.key]),
                ),
                document_id=document.document_id,
                artifact_version=catalog.fingerprint,
                component_code=document.component_code,
                parameter_key=spec.key,
                parameter_name=spec.display_name,
                raw_name=clean_optional_text(candidate.raw_name),
                raw_symbol=clean_optional_text(candidate.raw_symbol),
                section_domain=candidate.section_domain,
                status=ExtractionStatus.FOUND,
                value_type=value_type,
                raw_values=raw_values,
                normalized_values=normalized_values,
                conditions=conditions,
                raw_condition_text=candidate.raw_condition_text.strip(),
                applicable_mpn=applicable_mpn,
                package=clean_optional_text(candidate.package),
                footnotes=footnotes,
                evidence=evidence_items,
                conflict=False,
                warnings=list(dict.fromkeys(warnings)),
                extraction_method=extraction_method,
                schema_version=schema_version,
                extractor_version=extractor_version,
                created_at=now,
                updated_at=now,
            )
        )

    final_facts: list[ExtractedParameterFact] = []
    for spec in specs:
        found_items: list[ExtractedParameterFact] = grouped_valid[spec.key]
        if not found_items:
            # Determine whether any candidate explicitly marked ambiguous / not_applicable.
            non_found: list[RawCandidateFact] = grouped_non_found[spec.key]
            chosen_status = ExtractionStatus.NOT_FOUND
            notes: list[str] = []
            for raw_item in non_found:
                if raw_item.status is ExtractionStatus.AMBIGUOUS:
                    chosen_status = ExtractionStatus.AMBIGUOUS
                    if raw_item.notes:
                        notes.append(raw_item.notes)
                elif (
                    raw_item.status is ExtractionStatus.NOT_APPLICABLE
                    and chosen_status is ExtractionStatus.NOT_FOUND
                ):
                    chosen_status = ExtractionStatus.NOT_APPLICABLE
                    if raw_item.notes:
                        notes.append(raw_item.notes)
            final_facts.append(
                ExtractedParameterFact(
                    fact_id=_make_fact_id(
                        document.document_id, catalog.fingerprint, spec.key, "missing", 0
                    ),
                    document_id=document.document_id,
                    artifact_version=catalog.fingerprint,
                    component_code=document.component_code,
                    parameter_key=spec.key,
                    parameter_name=spec.display_name,
                    section_domain=(
                        spec.allowed_domains[0] if spec.allowed_domains else SectionDomain.OTHER
                    ),
                    status=chosen_status,
                    value_type=ValueType.TEXT,
                    raw_values=RawParameterValues(),
                    normalized_values=NormalizedParameterValues(unit=spec.canonical_unit),
                    warnings=notes,
                    extraction_method=extraction_method,
                    schema_version=schema_version,
                    extractor_version=extractor_version,
                    created_at=now,
                    updated_at=now,
                )
            )
            continue

        # Sort by quality rank; apply primary-domain-first pruning so fallback/prose duplicates
        # do not pollute authoritative specification table results.
        found_items.sort(key=lambda item: _candidate_rank(item, spec, target_mpn), reverse=True)
        found_items = _prune_fallback_and_duplicate_facts(found_items, spec)

        by_scope: dict[tuple[str, tuple[str, ...]], list[ExtractedParameterFact]] = {}
        for item in found_items:
            scope = (
                canonical_condition_key(item.conditions, item.raw_condition_text),
                tuple(sorted(m.upper() for m in item.applicable_mpn)),
            )
            by_scope.setdefault(scope, []).append(item)

        ordinal = 0
        for scope_items in by_scope.values():
            deduped: list[ExtractedParameterFact] = []
            for item in scope_items:
                merged = False
                for idx, existing in enumerate(deduped):
                    if _values_equivalent(existing.normalized_values, item.normalized_values):
                        # Combine evidence and footnotes.
                        seen_chunks = {ev.chunk_id for ev in existing.evidence}
                        extra_ev = [ev for ev in item.evidence if ev.chunk_id not in seen_chunks]
                        merged_footnotes = list(
                            dict.fromkeys([*existing.footnotes, *item.footnotes])
                        )
                        deduped[idx] = existing.model_copy(
                            update={
                                "evidence": [*existing.evidence, *extra_ev],
                                "footnotes": merged_footnotes,
                            }
                        )
                        merged = True
                        break
                if not merged:
                    deduped.append(item)
            is_pure_text_group = (
                spec.dimension is ParameterDimension.TEXT
                and all(item.value_type is ValueType.TEXT for item in deduped)
            )
            if len(deduped) > 1 and not is_pure_text_group:
                for item in deduped:
                    final_facts.append(
                        item.model_copy(
                            update={
                                "fact_id": _make_fact_id(
                                    document.document_id,
                                    catalog.fingerprint,
                                    spec.key,
                                    canonical_condition_key(
                                        item.conditions, item.raw_condition_text
                                    ),
                                    ordinal,
                                ),
                                "conflict": True,
                                "warnings": list(
                                    dict.fromkeys(
                                        [*item.warnings, "intra_document_conflict_same_condition"]
                                    )
                                ),
                            }
                        )
                    )
                    ordinal += 1
            else:
                for item in deduped:
                    final_facts.append(
                        item.model_copy(
                            update={
                                "fact_id": _make_fact_id(
                                    document.document_id,
                                    catalog.fingerprint,
                                    spec.key,
                                    canonical_condition_key(
                                        item.conditions, item.raw_condition_text
                                    ),
                                    ordinal,
                                )
                            }
                        )
                    )
                    ordinal += 1

    return final_facts
