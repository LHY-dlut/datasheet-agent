"""Wire models for review-oriented datasheet investigation.

Only the API response contract lives here: the MVP review agent investigates
documents through a standard tool-calling agent loop and no longer exchanges
intermediate Plan/Decision/Assessment schemas with the model.
"""

from typing import Literal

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
