# 原单手册链路：显式ID与默认条件查证的完整90题验证

已完成90/90题：**85 pass / 4 partial / 1 fail**，原始通过率 **94.4%**。
Agent执行异常0、Judge执行异常0；引用契约合格 **90/90**。
81道正向应答均按真实chunk ID绑定；9道拒答不强配无关引用。无未知ID。

这是沿用用户原外90 Chat工作流的新GPT环境实验，不是Review迁移，不修改Gold；不能与公司GLM历史90/90直接相减并声称代码收益。

## 固定条件与复用范围

- 用户基线develop@43761cb；仅复用MinerU有界GET恢复/MCP实际契约与空游标/表格分组上下文清理/审计窗口与实际24一致。
- 已重建37份2828页、38432 chunks，原上传PDF字节不变。原文/索引/语料锁在4题小样及余86题之间不变，不再解析。
- Gold版本2026-12-04-corrected，SHA `8d35bb898177d62ca40fb0b9f4a03c7e8949b204b708d17ff8cfbc9ad5f5cd3e`。
- 本轮源码 `6ffa3076ea4851fb0fbfd448c96955586eddfa32`，系统prompt SHA `e0802678db71d3f12fe4dae08dd811556a212dc3f3c8d842c2c89fc8fd17ea95`；Judge prompt SHA `d55928be781aceea0e59a96420b42db7ccf1a30dfcd46e3b7f82f4725f2ab18a`。
- Agent/Judge均gpt-6.2-sol，输出上限8192，实际官方温度默认1；Judge走Responses兼容适配，保留消息顺序与评分规则，窗口24，每块最多3000字符。
- 准备四题1/21/49/88时冻结版本，此后原样保留（包含fail），再跑86题。`smoke4_unchanged=true`，不择优重判、不拼入其他实验成绩。

## 实际定位与最小整改

1. 原代码小样4题：模型未给明确ID，数值题页码/短章节没被原选择器匹配；有空证据仍被Judge判pass，不能作为引用链合格。题21出现confidence=high而非数字，导致Schema失败。原始记录baseline-smoke.json。
2. 明确ID输出与校验、复用已有Judge字段类型/真实错误反馈后，4题引用合同全有效、无执行错误，但2pass/2fail：题1选了特殊工况200而非默认250，题88由框图未画CPU推成0。原始记录id-only-smoke.json。
3. 独立补充默认表头与同参数条件行核验、只答所问数值属性、禁止由信息缺失推零；不指定型号、题号或目标数值。最终小样3pass/1fail，再固定版本完成全90。

不新增页码匹配、不换成Review、不扩展为默认与全温都必须展开、不改Gold/评分阈值。
原提示词可在两个新开关关闭时复现；新增输出约束须单列哈希。

## 结果及限制

- 引用均来自同文档实际工具返回的ID，Judge输入按ID绑定，不用章节替无效ID兜底。保留工具轨迹、候选池、选中ID、裁判实际窗口与截断。
- citation均值 **3.867/4**；这不是全册解析准确率。
- Agent中位 **31.779s**、P95(nearest-rank) **56.870s**、最大 **60.870s**。AI消息381次，工具调用308次。
- 全部未通过题原样保留在bad-cases.json；核心值、条件遗漏与引用问题分别解释，不通过修改金标或挑选复判造全绿。
- 当前37份新解析与旧公司产物并非字节相同，且模型已换GPT。上游曲线估读仍有漂移，页码/bbox全覆盖不能证明所有表格/图像语义100%正确。
- `response_accuracy`只表示应答/拒答行为，不能当作整体答案正确率。

## 未通过题逐项核验与后续修复

| 题号 | 原始判定 | 实际问题 | 当前处理 |
|---|---|---|---|
| 18 LD1117 | partial | 800mA额定值正确、引用满分，但省略Gold要求的额定保证与25℃下1300mA电气表极限的区别 | 保留原判；属于限定说明遗漏，不能归为漏送证据 |
| 49 OPA188 | fail | 510µA默认条件与600µA全温值都有真实依据，Model以600为主结论；Gold只接受510为主值 | 保留原判与Gold，待明确题干的默认/全温范围，不为过关改数值 |
| 66 STM32H743ZI | partial | 480MHz正确，但7章revisionV错误继承6章revisionY祖先标题；另漏LDO前提 | 已独立核对PDF并修复归一化层级；影子回归pass，未混入原90分数 |
| 86 MCP3008 | partial | 正确拒答未提供的海拔，无数值或无关引用，Judge因缺引用给citation0 | 纯拒答citation适用性需独立固定规则，不引用无关Features证明全文不存在 |
| 87 LM2596 | partial | 正确拒答未指定固件版本，Judge要求额外断言“无固件”并扣无引用 | “未文档化”与“功能不存在”需要一致业务口径，当前不改分 |

第66题确定性修复提交 `6da7b26`：仅对有明确编号/相同主题的相邻章节校正平级，避免字体级别差异造成旧版本祖先污染。
完整自动测试 **555 passed / 1 skipped / 4 live deselected**；其中7项层级专项回归。
真实357页手册的4959个文本块及所有参数文本保留，源PDF/MinerU产物不变，原38,432块索引与原分块SHA均核验未改变。
在独立8007数据库/索引重归一化与索引后，MCP原文路径为revisionV；单题66重新查证为pass，条件包含VOS0、LDO与结温。

**该修复后的单题是单独实验，不能把完整90题改写成86pass。**
完整90对应代码 `6ffa307`；最新分支代码还包含上述后续修复，后续部署必须重索引才能更新旧元数据，无需再次解析PDF。
核验证据：heading-lineage-proof.json、case66-source-review.json、case66-heading-fix-targeted.json。

## 环境与复现

依赖使用uv，环境与服务部署见根README。运行需PG/ES、可达的MCP、bge-m3、bge-reranker-v2-m3及LLM/Judge服务。
API Key仅环境变量；源码不新增库，锁文件不变。当前验证使用独立8006命名空间和已有冻结语料。

```bash
uv sync --frozen
uv run ruff check src tests
uv run mypy
uv run pytest tests/evaluation/test_chunk_id_contract.py tests/evaluation/test_judge.py
DATASHEET_REQUIRE_CHUNK_IDS=1 DATASHEET_SINGLE_PARAM_GUARD=1 \
  uv run datasheet-agent-evaluate-chat --golden dataset/external/datasheet-rag/eval_golden.yaml \
  --split test --report reports/agent/single90-explicit-ids-new.json
```

该CLI默认使用题集legacy ID；当前原生上传环境按corpus-lock的part→document_id绑定，先校验legacy源题再仅model_copy更新路由，不改题目或Gold。
部署包装与私有账号材料保留local-notes；不要把上述命令直接指向不含legacy别名的另一个MCP环境冒充同一实验。

公开trace去掉提供商不透明的encrypted_content/reasoning_content，问题/回答/工具结果/判分不变；精确续跑用私有原件。
publication-manifest.json记录raw/public双SHA；公开SHA按UTF8 LF计算，Windows换行转换须按Git对象/LF核验。
