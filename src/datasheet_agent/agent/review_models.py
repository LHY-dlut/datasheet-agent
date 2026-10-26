"""Wire models and task state for review-oriented datasheet investigation."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ReviewModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Evidence(ReviewModel):
    id: str
    document_id: str
    file_name: str
    chunk_id: str
    page: int | None = None
    section: str | None = None
    quote: str


class Check(ReviewModel):
    id: str
    question: str
    depends_on: list[str] = Field(default_factory=list)
    activation_condition: str = "始终执行"
    status: Literal[
        "pending", "supported", "not_found", "ambiguous", "not_applicable", "failed"
    ] = "pending"
    fact: str = ""
    conclusion: str = ""
    conditions: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)


class Plan(ReviewModel):
    checks: list[Check] = Field(min_length=1, max_length=30)


class Action(ReviewModel):
    tool: Literal[
        "search_evidence", "get_evidence", "get_document_outline", "read_document_sections"
    ]
    arguments: dict[str, Any]


class Decision(ReviewModel):
    actions: list[Action] = Field(default_factory=list, max_length=8)


class Assessment(Plan):
    done: bool


class Item(ReviewModel):
    id: str
    target: str
    document_ids: list[str]
    question: str
    status: Literal["supported", "not_found", "ambiguous", "not_applicable", "failed"]
    fact: str = ""
    conclusion: str = ""
    conditions: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)


class ReviewResponse(ReviewModel):
    status: Literal["answered", "partial", "unresolved", "failed"]
    answer: str = Field(min_length=1)
    items: list[Item] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class Summary(ReviewModel):
    answer: str = Field(min_length=1)
