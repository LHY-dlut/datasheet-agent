"""按手册分派必答项；计划不读取Gold，跨册结论单独绑定来源任务。"""

from pydantic import Field, model_validator

from datasheet_agent.agent.field_models import QuestionPlan
from datasheet_agent.agent.review_models import ReviewModel


class DocumentChecks(ReviewModel):
    document_id: str
    plan: QuestionPlan | None = Field(
        default=None, description="使用共享问题模板时留空；不同手册有不同问题时单独给出计划"
    )

    @property
    def resolved_plan(self) -> QuestionPlan:
        if self.plan is None:
            raise ValueError("本册缺少已展开的任务计划")
        return self.plan


class ComparisonTask(ReviewModel):
    id: str = Field(min_length=1, max_length=48)
    question: str = Field(min_length=1, max_length=800)
    field_ids: list[str] = Field(min_length=1, max_length=32)


class ReviewPlan(ReviewModel):
    documents: list[DocumentChecks] = Field(min_length=1, max_length=32)
    shared_plan: QuestionPlan | None = Field(
        default=None,
        description="对每册问相同问题时只写一份共享字段模板，由程序分配独立ID；不包含文档事实",
    )
    comparisons: list[ComparisonTask] = Field(default_factory=list, max_length=8)
    omitted_requests: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_scope(self) -> "ReviewPlan":
        if self.shared_plan is not None and self.comparisons:
            raise ValueError("存在跨册推导时使用显式逐册字段ID，不使用共享模板")
        for index, entry in enumerate(self.documents):
            if entry.plan is not None:
                continue
            if self.shared_plan is None:
                raise ValueError("文档既无独立计划，也无共享模板")
            # 共享的是查证要求，不是事实/消息/额度。程序展开后，每册ID和依赖完全隔离；
            # 用序号避免模型重复抄写长ID，也不会因模板ID过长或截断而发生碰撞。
            mapping = {
                field.id: f"doc{index}_f{n}" for n, field in enumerate(self.shared_plan.fields)
            }
            entry.plan = QuestionPlan.model_validate(
                {
                    **self.shared_plan.model_dump(),
                    "fields": [
                        {
                            **field.model_dump(),
                            "id": mapping[field.id],
                            "depends_on": [mapping[key] for key in field.depends_on],
                        }
                        for field in self.shared_plan.fields
                    ],
                }
            )
        docs = [entry.document_id for entry in self.documents]
        ids = [f.id for entry in self.documents for f in entry.resolved_plan.fields]
        derived = [c.id for c in self.comparisons]
        if len(docs) != len(set(docs)) or len(ids + derived) != len(set(ids + derived)):
            raise ValueError("文档与全部任务ID必须唯一")
        for task in self.comparisons:
            if set(task.field_ids) - set(ids):
                raise ValueError("跨册任务引用了未知字段")
        return self


REVIEW_PLAN_PROMPT = (
    "为当前问题生成ReviewPlan。只规划，不查询不作答，不使用标准答案。"
    "如果是在一个器件代码下对每册问同一组问题，必须只生成一份shared_plan，"
    "documents仅填写各document_id，plan=null。共享模板不写具体型号事实，"
    "程序会自动展开独立的字段ID和依赖，不要逐册重复输出相同字段。"
    "如果各型号有不同问题，或需要额外的跨册推导，则shared_plan=null并使用各册独立plan。"
    "documents必须恰好覆盖输入文档，document_id原样返回；每个字段ID在所有文档间唯一。"
    "各册只分配该册目标型号的必答项，不能把其他型号的问题交给本册。"
    "共同问题按适用手册分别查证；同一册覆盖题干点名的多个型号时保留这些型号分支。"
    "只问某值不扩张为Min/Typ/Max全表或全文总结。每个用户要求都必须进入字段或omitted_requests。"
    "每个原子必答项保留独立ID，共用一张表/一个章节且同一依赖的项用相同evidence_group，"
    "例如VIH/VIL、同表的多个速率或条件分支。通常每册1至3个证据组，避免一个数值一个Agent。"
    "depends_on只放决定该任务是否应执行的真正前提，例如用户说若不是电平转换器则跳过后续。"
    "适用封装或测试条件通常写入字段问题，不建立阻止所有事实读取的总前置项；"
    "文档身份与器件代码映射由系统提供，不另作必答项。未知适用性可给出带原文条件的事实。"
    "输入/输出方向确实决定查VIH/VIL还是VOH/VOL时保留依赖与activation_condition。"
    "枚举全部信号引脚时，脚号/封装映射不应阻断按手册端口读取电气规格；"
    "电气参数可保留端口和原文条件。用户指定某个脚位时，仍须确认该脚位与端口/方向的映射。"
    "用户明确要求共同区间、筛选、比较判断时，写入comparisons并引用各册相关field_ids；"
    "跨册任务不重复交给每册执行。仅列出/并列展示各型号参数（包括make a comparison table）"
    "由程序比较表完成，comparisons留空；只有共同范围、满足要求的选择或可替代性等新增判断才写入。"
    "comparison.question只写需要推导的新结论，不复述整个原题。字段question只写简短目标和必要条件，"
    "不要重复document_id或要求引用等公共指令。"
    "分类依据与条件只来自题干，不能预设不存在或猜测型号等价。"
)
