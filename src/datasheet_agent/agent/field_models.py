"""单册问题的运行时字段计划；只来自用户问题，不读取评测参考答案。"""

from typing import Literal

from pydantic import Field, model_validator

from datasheet_agent.agent.review_models import Finding, ReviewModel


class QuestionField(ReviewModel):
    id: str = Field(min_length=1, max_length=32, pattern=r"^[a-z][a-z0-9_]*$")
    question: str = Field(min_length=1, max_length=800)
    evidence_group: str = Field(
        default="",
        max_length=80,
        description="共用同一表或章节的字段使用同一组名；每个字段仍保留独立ID",
    )
    depends_on: list[str] = Field(
        default_factory=list,
        description="仅真正决定任务执行/结论的前置项；封装或测试条件说明不自动成为总开关",
    )
    activation_condition: str = Field(default="", max_length=500)
    accept_not_found_dependency: bool = Field(
        default=False,
        description="仅当用户明确规定查证无结果时的缺省判断，才允许依赖not_found结果",
    )


class QuestionPlan(ReviewModel):
    fields: list[QuestionField] = Field(min_length=1, max_length=16)
    scope_notes: list[str] = Field(default_factory=list)
    omitted_requests: list[str] = Field(
        default_factory=list,
        description="本轮计划无法覆盖的用户请求，必须明确列出，不得静默舍弃",
    )

    @model_validator(mode="after")
    def validate_dependencies(self) -> "QuestionPlan":
        by_id = {field.id: field for field in self.fields}
        if len(by_id) != len(self.fields):
            raise ValueError("查询项ID重复")
        completed: set[str] = set()
        pending = set(by_id)
        for field in self.fields:
            if len(set(field.depends_on)) != len(field.depends_on):
                raise ValueError("前置依赖重复")
            if set(field.depends_on) - by_id.keys():
                raise ValueError("查询项引用了未知依赖")
            if field.activation_condition and not field.depends_on:
                raise ValueError("条件分支必须声明前置查询项")
            if field.accept_not_found_dependency and not field.activation_condition:
                raise ValueError("缺省分支必须显式说明用户给定的激活条件")
        # 只校验依赖图，不执行模型生成的条件表达式；分支语义仍须查证。
        while pending:
            ready = {key for key in pending if set(by_id[key].depends_on) <= completed}
            if not ready:
                raise ValueError("查询项依赖存在环")
            completed.update(ready)
            pending.difference_update(ready)
        return self


class FieldFinding(Finding):
    field_id: str = Field(min_length=1)
    question: str = Field(default="", description="留空；应用按field_id补回原始问题，无须重复生成")


class FieldAssessment(ReviewModel):
    items: list[FieldFinding] = Field(min_length=1, max_length=16)


class FieldResult(ReviewModel):
    field_id: str
    question: str
    status: Literal["supported", "not_found", "ambiguous", "not_applicable", "failed"]
    fact: str = ""
    conclusion: str = ""
    conditions: list[str] = Field(default_factory=list)
    chunk_ids: list[str] = Field(default_factory=list)
