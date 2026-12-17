"""API responses and the final per-document assessment submitted by the agent."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ItemStatus = Literal["supported", "not_found", "ambiguous", "not_applicable", "failed"]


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
    footnotes: list[str] = Field(default_factory=list)


class Item(ReviewModel):
    id: str
    target: str
    document_ids: list[str]
    question: str
    status: ItemStatus
    fact: str = ""
    conclusion: str = ""
    conditions: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)


class Finding(ReviewModel):
    """One requested check; source identity and quotes are supplied by the application."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    question: str = Field(
        min_length=1, description="简短查询项名称，如某引脚方向或某参数，不复述原问题"
    )
    status: ItemStatus
    fact: str = Field(
        description="所问事实、单位及 Min/Typ/Max 属性；只问最大值则只写最大值；未找到时为空"
    )
    conclusion: str = Field(
        description="额外判断，无需补充时为空，不重复 fact；或未找到、歧义、不适用、失败的原因"
    )
    conditions: list[str] = Field(
        description="会改变结论的适用型号、测试条件等原文限制，集中写在此处"
    )
    chunk_ids: list[str] = Field(description="仅引用支持本项的工具原始 chunk_id；无引用填空数组")


class DocumentAssessment(ReviewModel):
    """Submit every requested check, including missing or inapplicable checks."""

    items: list[Finding] = Field(min_length=1)


class SynthesisGroup(ReviewModel):
    item_ids: list[str] = Field(min_length=1, description="本结论覆盖的原始查询项 ID")
    text: str = Field(min_length=1, pattern=r"\S", description="精简结论、型号差异及必要条件")
    conflict: bool = Field(description="同型号、同参数、同条件的来源是否矛盾")


class ReviewSynthesis(ReviewModel):
    groups: list[SynthesisGroup] = Field(min_length=1)


class ReviewResponse(ReviewModel):
    status: Literal["answered", "partial", "unresolved", "failed"]
    answer: str = Field(min_length=1)
    items: list[Item] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
