# 器件手册解读 Skill（datasheet-reader）接手变更说明

日期：2026-12-11
范围：仅 `.agents/skills/datasheet-reader/` 及其配套测试/报告；**未改动**客户端脚本
`scripts/datasheet_client.py`、参数抽取后端、datasheet-agent 服务代码。
用途：供第三方审核变更合理性、风险与遗留问题。

---

## 1. 背景

leader 的原始要求：

> 封装一个器件手册解析 skill 出来，并在 DSH 上跑通。对接的不是 MCP，应该把服务的 API doc 作为
> reference 内置在 skill 中，API 应该覆盖局部参数问答、全文（章节）读取、包括参数抽取模块做的参数抽取，
> 所以这个 skill 针对不同场景，有不同的工作流，调用不同的 API。

接手时的状态：Skill 由 codex 在个人环境生成，功能可用，但**防御性动作过多**——每次会话强制
`GET /health/ready` 预检、强制先读 API 参考、逐条补读 evidence、无条件缺项补查、默认 `--output`
落盘并写查证记录。评测单题时这些步骤带来大量额外模型往返，耗时被显著拉长。

---

## 2. 变更清单（按提交顺序）

### 2.1 `d62c64f` 精简：命中即执行，评测单题不再做防御性预检

文件：`SKILL.md`（+17/−13）、`references/workflows.md`（2 处）

| 原来（强制） | 改后 |
|---|---|
| 每次会话先跑 `GET /health/ready` | 取消；仅首次请求失败时才探活 |
| "先读 API 参考" | 入参不确定时才读；常规按本文示例直接发请求 |
| 已有 document_id 也要"核对源文件和状态" | 直接使用，报错再查 |
| 每条命中都补读 `GET /v1/evidence/{id}` | 仅在片段截断 / 表头或工况不全时补读；同一 chunk 不重复读 |
| 缺项"定向检索/补读一次" | 仅在用户要求完整性时；单题不追加验证性查询 |
| `--output` + 写查证记录 | 仅在用户要求留档或正式交付时 |

新增「执行原则（默认）」：意图命中即执行，不预跑其他工作流；不做接口健康探测、OpenAPI 动态校验、
结果二次交叉核验（属后端与上层评测职责）；补读/补查/落盘按需。

**依据（实测）**：本机服务实测 REST 开销很小——`/health/ready` 0.034s、`search:batch`(3 query) 5.46s、
`evidence` 0.008–0.045s/条。同一道题两种流程对比：旧流程 10 次调用/8.37s，新流程 3 次调用/5.54s。
结论：**耗时主因是多余步骤带来的模型往返与上下文增长，不是 HTTP 请求本身**，故从"砍步骤"入手。

### 2.2 `7d11473` 精简：不随包附带 OpenAPI 快照与缓存文件

| 动作 | 说明 |
|---|---|
| 删除 `references/openapi.json` | 4021 行 / 100KB，个人环境导出的快照，易与部署版本不一致 |
| 删除 `scripts/__pycache__/*.pyc` | 中间产物（打包脚本本来就排除） |
| `SKILL.md` / `api.md` / `install.md` | 改为"需要精确 Schema 时用 `GET /openapi.json` 向服务实时获取"（客户端路由白名单本就放行该路径） |
| `tests/integration/test_datasheet_skill.py` | 原断言"快照与导出结果一致" → 改为**断言不携带快照** + 校验服务 Schema 覆盖脚本路由（防回归） |
| `reports/skills/datasheet-reader/README.md` | 同步说明 |

打包结果仍为 8 文件（`SKILL.md`、`agents/openai.yaml`、5 份 reference、客户端脚本）。

### 2.3 `ae99a0a` 修复：上传前先查重 + 抽取意图强制路由

文件：`SKILL.md`（+9/−1），由 DSH 触发验收暴露的问题驱动。

1. **上传前先查重**：取文件名主干（去扩展名）或用户给的型号，先 `GET /v1/documents/legacy:<主干>`；
   200 且 `status=ready` 即复用，**不重复上传**；仅 404 或非 ready 且用户要求重解析时才 `POST /v1/documents`。
2. **抽取意图强制路由**：出现"抽取/提取/结构化/参数表/多个指标/带工况和引用"等表述时，
   必须走参数抽取工作流并**先读** `references/parameters.md`，不得用 `search:batch` 代替；
   只有"是多少/查一下/有没有"这类单点提问才走局部问答。
3. 明确客户端必须用 Python 3.10+ 解释器（系统默认 `python3` 为 3.6，会报 argparse 错误）。

### 2.4 `c672699` 验收：DSH 触发验收报告

文件：`reports/integration/dsh-trigger-acceptance-2026-12-11.md`（93 行）

方法：6 个**全新上下文的子会话**，只给用户原话 + 环境事实（服务地址），**不提示任何 skill 名称**；
两轮（修复前 / MinerU 重启 + P1 修复后）。详见第 4 节。

---

## 3. 遇到的问题与处置

| # | 问题 | 根因 | 处置 | 状态 |
|---|---|---|---|---|
| 1 | 单题评测耗时过长 | 技能强制预检/逐条补读/无条件补查/默认落盘 | `d62c64f` 精简 | 已解决 |
| 2 | 随包 100KB OpenAPI 快照 | 个人环境产物，且易与部署版本不一致 | `7d11473` 改为实时 `GET /openapi.json` | 已解决 |
| 3 | **重复上传导致重解析并清空 chunks** | 技能为拿 document_id 把已入库 PDF 又 `POST /v1/documents`；**服务侧根因**：`ingestion/service.py:106-131` 对同 SHA 的 legacy 文档执行隐式迁移（清空 markdown/artifact/chunks 路径、`is_legacy=False`、重新调度解析）并返回 `reused=false` | `ae99a0a` 技能侧上传前先查重（**仅规避**）；服务侧根因待修（P0） | **部分解决** |
| 4 | MinerU 任务卡死 | 4 个 job `running` 但文件 `queued`、progress 0/1（已知 worker 卡死模式） | **需人工重启 mineru-api**（红线：不改共享服务）；重启后用 `POST /v1/documents/{id}/retry` 恢复两份 failed 文档 | 依赖人工 |
| 5 | 参数抽取意图误判为检索 | 路由判定条件过软 | `ae99a0a` 显式触发词 + 强制先读 parameters.md | 已解决（补跑验证通过） |
| 6 | 子会话把响应写 `/tmp` | 沙箱 `/tmp` 不跨调用保留 → 重发相同请求（两轮共 4 次） | 未改（建议 SKILL.md 加一句"临时文件写工作目录下的临时目录"） | **未修** |
| 7 | 缺"按型号名查 document_id"路径 | 服务无列表/按名查询接口 | 用 `legacy:<型号>` 试探缓解 | 部分缓解 |
| 8 | Python 3.6 默认解释器 | 客户端需 3.10+ | SKILL.md 写明；根治需启动 Harness 前调整 PATH | 部分缓解 |

### 3.1 事故链（第一轮验收）

```
场景2 为拿 document_id 重新上传已入库的 OPA188.pdf
  → 服务 reused=false，触发重新解析，OPA188 变 parsing、chunks 清空
  → 场景3 检索同一文档 → 409 document is not ready
  → MinerU 4 个任务卡死，解析永不结束
  → 场景 2/3/4 全部无答案
```

### 3.2 数据副作用（重要）

重解析后 chunk 数变化：**`legacy:OPA188` 534 → 516**，`legacy:TJA1051` 404（新建）。
MinerU 解析非确定性已知，因此**外部 90 题基线中涉及这两份手册的题目分数可能受影响，尚未重跑验证**。

---

## 4. 验收结果（两轮）

### 第一轮（修复前）

| # | 场景 | 触发 | 工作流 | HTTP | 冗余动作 | 结果 |
|---|---|---|---|---|---|---|
| 1 | 参数问答 | ✅ | ✅ `search:batch` | 1 次 / 5.30s | 无 | ✅ 8.8 nV/√Hz @ f=1kHz |
| 2 | 章节阅读 | ✅ | ⚠️ 重新上传 | 1 POST + 200+ 轮询 | 无 | ❌ 卡死，21 分钟无答案 |
| 3 | 参数抽取 | ✅ | ❌ 误走检索 | 37 次 | 无 | ❌ 409 阻塞 |
| 4 | 上传 PDF | ✅ | ✅ 上传→轮询 | 36 次 | 无 | ⚠️ 182s 超时无答案 |
| 5 | 反例：PDF 复制改名 | ❌ | — | 0 | — | ✅ 不触发 |
| 6 | 反例：写快排 | ❌ | — | 0 | — | ✅ 不触发 |

### 第二轮（修复后补跑）

| # | 场景 | 触发 | 重传 | 工作流 | 耗时 | 结果 |
|---|---|---|---|---|---|---|
| 2 | 章节阅读 | ✅ | ❌ | `outline`(76 sections) → `sections:read`×2 | 65s | ✅ 零漂移机制（750 kHz 连续放大器 + 每 3 µs 自动校正 + 上电 100 µs + 输入开关电荷注入），带引用 |
| 3 | 参数抽取 | ✅ | ❌ | `parameter-extractions`(wait=false) → 轮询 26 次 → 6 次补读 | 182s（抽取本身 125s） | ✅ 7 条 found facts，V_S 4–36 V / ±2–±18 V、I_Q Typ 450 µA / Max 510 µA |
| 4 | 上传 PDF | ✅ | ❌ | 查重 → `search:batch` → 4 次补读 | 70s | ✅ V_CC 4.5–5.5 V、V_IO 2.8–5.5 V |

**汇总**：触发判定 6/6 正确；冗余防御动作全部消除；修复后工作流 3/3 正确。

---

## 5. 未知风险与待验证项

### 5.1 变更本身的风险

| 风险 | 说明 | 状态 |
|---|---|---|
| 精简后上线稳定性下降 | 取消了预检与默认留档；**"正式交付/留档"的显式触发模式我提议过但未实现** | 未实现、未验证 |
| 查重依赖 ID 命名规律 | `legacy:<文件名主干>` 仅对 legacy 管线产物成立；`doc-*` 上传文档不适用 | 未验证 |
| 实时取 Schema 依赖网关放行 | 若公司网关拦截 `/openapi.json`，精确 Schema 获取路径失效 | 未验证 |
| 意图路由无代码级保障 | 靠 LLM 读文档判断；仅 6 个场景样本，未覆盖更多问法 | 部分验证 |
| 多册/复杂工作流未验收 | SKILL.md 已注明后端 Review 多册计划 q017 仍漏答 | 未验证 |
| 留档能力未回归 | `--output`/查证记录改为按需后，"正式交付"路径没有回归测试 | 未验证 |
| 验收并发干扰 | 第一轮并行子会话共享同一服务，互相影响（重解析）；补跑时仍并行但已无上传 | 已规避，未系统化 |

### 5.2 验收中暴露的数据质量问题（未修）

| 级别 | 问题 | 证据 |
|---|---|---|
| P1 | **7.3 表列标签错位**：`column_headers=[column_1, column_2, MIN, NOM, MAX, UNIT]`，`MIN` 列实为 "Single supply / Split supply" 标签，范围在 `NOM`/`MAX`；现有列位审计只覆盖 MIN/TYP/MAX 模式 | 第二轮抽取场景子会话报告 |
| P1 | **脚注正文缺失**：I_Q 行带 `(1)` 标记但服务不返回脚注正文；7.5 表头条件段落解析残缺，默认 T_A/RL 无法确认 | 同上 |
| P1 | **抽取 fact 误归属**：`fact-856a485f9cf8cd5e` 把 7.5 表头条件 "VS = ±4 V to ±18 V" 当成 `supply_voltage_operating`（raw_name 空、quote 残缺） | 同上 |
| P2 | 厂家字段为空（`manufacturer=null`、`mpn=[]`），跨册"厂家＋完整型号"需靠手册标题推断 | 同上 |

### 5.3 外部环境分析与核验差异

外部环境提出 4 条原因，我方逐条核验：

| 他的结论 | 我方核验 |
|---|---|
| `evidence_quote_replaced_with_source` 刷屏（34/37）诱发地毯式回读 | ✅ 准确。`extraction/normalizer.py:1096-1101` 严格子串校验 + 回填 `chunk.text[:240]`；`parameters.md:44` 要求"逐参数检查 warnings" |
| Python 3.6 摩擦 | ✅ 准确，我方验收中两个子会话都踩到 |
| 强制 profiles / `--output` / `.runs` 记录 | ⚠️ **对应精简前版本**；我方当前 SKILL.md 已改为按需，需先同步版本 |
| profile_id + parameter_names 被拆成 2 次 POST | ✅ 准确。OpenAPI 支持混传；`ldo` 模板已含 `min_output_capacitor` |

我方**不完全同意**的两点：

1. 他建议"静默回填 `chunk.text[:240]`"——回填的是块开头，对表格块常只有表头，**可能不含参数所在行**；
   建议先归一化（去 LaTeX/管道符/空白）再比对，仍不匹配时降级为弱信号字段
   （如 `quote_source="chunk_prefix"`），仅当回填文本不含 `raw_name`/符号时才升级为 warning。
2. 他建议"found 且无 conflict 就直接信任"——他自己举的 3 个真问题（VIN/VBIAS 误判 conflict、
   C_BIAS 的 1 µF 混入 `min_output_capacitor`、`applicable_mpn` 标成 TPS7A8400A）说明 found 也会错。
   应按**风险信号定向复核**：conflict / not_found / ambiguous / value_not_verbatim /
   quote 被回填 / `applicable_mpn` 与 `target_mpn` 不一致 / `raw_name` 空 / `section_domain` 不匹配。

---

## 5.4 第三方评审（GPT）意见的采纳情况

已采纳并落地（本次，技能侧）：

| 意见 | 采纳内容 |
|---|---|
| 抽取意图按"交付物"路由，"带引用/带工况"不是抽取意图，"比较两款器件"可直接查证 | 已收窄 `SKILL.md` 触发条件 |
| 补读规则改为"证据足够立即回答；缺决定性表头/工况/型号时定向补读"，并"先在返回结果内检查，不等于再发请求" | 已改写执行原则与局部问答段落 |
| 风险信号补两项：型号未知与明确冲突分开；关键表头/脚注缺失或 artifact_version 变化 | 已写入 `parameters.md` 风险信号表 |
| 同一 chunk 一次读取复用于多个事实 | 已写入 |
| `/tmp` 不要泛化为所有 Linux 行为 | 改为"写在 Harness 确认可跨调用保留的目录" |
| Python 解释器在安装时固定路径，示例直接用该路径 | 已写入 `SKILL.md` |
| 正式留档只保存原始响应与关键 ID，不要求长篇过程记录 | 已写入 |
| "重复上传已解决"表述过早 | 本文件已更正为"技能侧规避、服务侧根因待修" |

**待决策（服务侧 P0）**：普通上传对同 SHA 的 legacy 文档做隐式迁移。现状代码：

```python
existing = get_by_sha256(staged.sha256)
if existing is not None:
    if not existing.is_legacy:      # 非 legacy：复用（failed 时显式 retry）
        return existing, True
    # legacy：清空全部产物路径 + is_legacy=False + 重新调度解析
    return existing, False           # reused=False
```

建议语义：同 SHA 且已有可用文档 → 默认复用（含 legacy）；正在处理 → 返回原任务；failed → 返回状态，
重试走显式 `POST /v1/documents/{id}/retry`；legacy 升级/强制重解析 → 走**显式操作**（新增 `force_reparse`
或专用端点），不由普通上传暗中触发。注意当前 `retry` 只接受 `failed` 文档，因此需要补一条显式升级路径。

**验收口径更正**：第二轮"上传 PDF"实际验证的是**命中已有文档后复用查询**；新文件首次上传→解析完成
仍需单列验收。六场景触发正确不能代替参数事实精度与复杂多册质量。

**基线输入变化处理建议**（采纳）：记录新旧 PDF SHA、解析版本、chunk 产物指纹与数量；先回归依赖
OPA188/TJA1051 的题目定位变化；修复收敛后统一跑一次外部 90 题并标注为新语料版本；Gold20 继续作为内部主集。

## 6. 建议审核重点（给审阅方的问题清单）

1. 精简是否过度？取消预检与默认留档后，上线环境的失败可观测性是否足够？是否需要实现
   "正式交付/留档"的显式触发模式？
2. "上传前先查重"用 `legacy:<主干>` 试探是否稳妥？是否应改为服务侧按 sha256 去重
   （`POST /v1/documents` 返回 `reused=true`）？
3. `parameters.md` 是否应把"逐参数检查 warnings"改为"仅对风险信号定向复核"？风险信号集合是否完备？
4. 后端 quote 校验是否按"先归一化、回填取含参数名的行、warning 降级"改造？
5. 7.3 表列标签错位、脚注缺失、fact 误归属三项应归属哪个模块修复（解析 / 归一化 / 抽取器 / 检索）？
6. 重解析导致 chunk 数变化（OPA188 534→516）是否需要重跑外部 90 题确认基线漂移？
7. `/tmp` 沙箱问题是否值得在 SKILL.md 明确（临时文件写工作目录）？

---

## 7. 相关提交与文件

| 提交 | 说明 |
|---|---|
| `d62c64f` | 精简：Skill 改为命中即执行，评测单题不再做防御性预检 |
| `7d11473` | 精简：Skill 不再随包附带 OpenAPI 快照与缓存文件 |
| `ae99a0a` | 修复：Skill 上传前先查重，抽取意图强制走抽取工作流 |
| `c672699` | 验收：DSH 触发验收报告（6 场景两轮） |

文件：

- `.agents/skills/datasheet-reader/SKILL.md`
- `.agents/skills/datasheet-reader/references/{api,install,workflows}.md`
- `.agents/skills/datasheet-reader/references/openapi.json`（已删除）
- `tests/integration/test_datasheet_skill.py`
- `reports/integration/dsh-trigger-acceptance-2026-12-11.md`
- `reports/skills/datasheet-reader/README.md`

未改动：`scripts/datasheet_client.py`、`src/datasheet_agent/extraction/*`、服务代码。
