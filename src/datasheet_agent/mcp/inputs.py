"""Strict nested MCP inputs. Omitted optional fields do not permit explicit null."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


# A non-nullable annotation with an unvalidated None default means “may be
# omitted”, not “accepts JSON null”. Schema validation rejects explicit null;
# Pydantic validates only supplied fields. Do not enable validate_default here.
class EvidenceFiltersInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    section_ids: Annotated[list[str], Field(max_length=50)] = None  # type: ignore[assignment]
    element_types: Annotated[
        list[Literal["text", "table", "image", "code_block", "equation"]],
        Field(json_schema_extra={"uniqueItems": True}),
    ] = None  # type: ignore[assignment]
    page_from: Annotated[int, Field(ge=1)] = None  # type: ignore[assignment]
    page_to: Annotated[int, Field(ge=1)] = None  # type: ignore[assignment]
    applicable_mpn: str = None  # type: ignore[assignment]


class EvidenceQueryInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    query_id: Annotated[str, Field(min_length=1, max_length=128)]
    query: Annotated[str, Field(min_length=1, max_length=4000)]
    limit: Annotated[int, Field(ge=1, le=50)] = 10


class CustomParameterInput(BaseModel):
    """Strict custom parameter specification for MCP extraction/comparison tools."""

    model_config = ConfigDict(extra="forbid", strict=True)

    key: Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[a-z][a-z0-9_]*$")]
    display_name: Annotated[str, Field(min_length=1, max_length=200)]
    symbols: list[Annotated[str, Field(min_length=1, max_length=64)]] = None  # type: ignore[assignment]
    aliases: list[Annotated[str, Field(min_length=1, max_length=128)]] = None  # type: ignore[assignment]
    allowed_domains: list[
        Literal[
            "absolute_max_ratings",
            "recommended_operating",
            "electrical_characteristics",
            "switching_timing",
            "thermal_characteristics",
            "pin_functions",
            "package_ordering",
            "application_notes",
            "other",
        ]
    ] = None  # type: ignore[assignment]
    excluded_domains: list[
        Literal[
            "absolute_max_ratings",
            "recommended_operating",
            "electrical_characteristics",
            "switching_timing",
            "thermal_characteristics",
            "pin_functions",
            "package_ordering",
            "application_notes",
            "other",
        ]
    ] = None  # type: ignore[assignment]
    dimension: Literal[
        "voltage",
        "current",
        "resistance",
        "capacitance",
        "frequency",
        "time",
        "temperature",
        "power",
        "charge",
        "ratio",
        "thermal_resistance",
        "length",
        "enum",
        "text",
    ] = "text"
    canonical_unit: Annotated[str, Field(min_length=1, max_length=32)] = None  # type: ignore[assignment]
    key_conditions: list[Annotated[str, Field(min_length=1, max_length=64)]] = None  # type: ignore[assignment]
    description: Annotated[str, Field(max_length=500)] = ""
