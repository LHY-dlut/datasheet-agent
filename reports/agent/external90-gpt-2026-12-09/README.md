# 外部90题：GPT新环境运行与引用供证修复对照

同一批90题、同一金标和答案，修复供证后Judge从**30 pass /57 partial /3 fail**变为
**87 pass /0 partial /3 fail**。这是评测器修复的固定答案重判，**不是Agent重新作答带来的准确率提升**。
原GLM模型的90/90历史记录保留，本轮未在相同模型/解析输入下复现，不能据此断言纯代码退化。

| 运行 | 类型 | 代码 | 结果 | 口径 |
|---|---|---|---|---|
| 当前GPT原始运行 | rerun_agent | d898743 | 30/57/3 | 重建37份语料，先冻结再跑90题 |
| 同答案引用修复重判 | rejudge_only | cd91d67 | 87/0/3 | 只改变引用定位/选证；81条改变上下文重判，9条相同上下文复用 |

- 可答题空Judge池：**69/81 → 0/81**。拒答题单列，不能以缺少引用直接等同供证Bug。
- 引用平均分（0–4）：1.7889 → 3.9333。
- 全部57条partial转pass，原3条fail保留；没有重新生成Agent答案、解析PDF或修改Gold。
- Agent本轮P50 27.205s、P95 56.152s、最大71.461s；无600s超时。是直接Agent/MCP评测，
  不等于HTTP上传到回答的全段延迟，也不能与不同公司模型/负载直接作速度收益比较。

## 问题机制与修改

现有提示词允许页码/章节号引用；旧`cites_evidence`只认chunk_id或完整/叶子章节文字。
`§7.5`与长标题、`Section5.5, Electrical Characteristics`的标点间隔以及`p.6`都可能未匹配，
导致Agent看过的证据被过滤。旧页码正则又会把“第4脚”等数字误认页码，不能直接扩大选证。

修改`evaluation/agent.py`：识别明确页码/短页段、明确章节号并记录`citation_match_reasons`；
仅在单册实际工具证据池内定位，保持已有ID/标题匹配、24条窗口和3000字符截断；不从Gold或PDF补未见正文。
单元测试包含管脚/电压/表号负例、相邻章节、父子章节、错文档以及真正发送给Judge的集成验证。
7个聚焦测试文件**61 passed**，Ruff与mypy通过；旧逻辑下新增17项用例16项失败，修复后全部通过。

## 三条剩余差异

| ID | 器件 | 当前答案与Gold | 独立核验与处置 |
|---|---|---|---|
| 1 | OPA2993 | 200µV vs250µV典型值 | 原PDF默认条件250、特殊VCM=V−为200。默认行正确入库但未进入Agent可见6条证据；原金标保持，后续改进默认工况覆盖/补查 |
| 49 | OPA188 | 全温600µA vs默认25℃510µA最大值 | 同一原表两行均有依据；题干未限定温度。应分别说明室温/全温条件，不机械把600判为无源数值；本轮冻结Gold不改 |
| 88 | 24LC256 | “没有CPU核心”vs应拒答未规定核心数 | EEPROM类别不等于手册明文给出核心数0；按当前闭卷资料问答规范应回答未规定，属拒答边界而非硬件数值抽取 |

源核验没有回写本轮分数。Judge补齐证据后，三题引用分/事实背景更可信，仍应区分业务默认条件与Gold口径。

## 固定输入与比较限制

Gold版本2026-12-04-corrected，SHA为`8d35bb898177d62ca40fb0b9f4a03c7e8949b204b708d17ff8cfbc9ad5f5cd3e`；严格提示词SHA
`4f5210ef430df7937359d149ddb0379548085b92108235a6a242030ac2e69efa`与历史GLM报告一致。当前Agent/Judge均GPT-6.2 Sol，经统一Responses兼容入口；
默认温度1，Judge8192输出上限，窗口24，并发2，递归40，单题600秒。

37份PDF共2828页、38574个chunk；30份原PDF匹配历史下载，7份字节漂移。旧解析为36份MinerU4.0.2
及ADS131M04的pdftotext，本轮全部advanced4.0.12。上游仓库885cbb4只含题集和下载清单，不包含PDF/旧解析产物。
5份空密码PDF保留原件并生成页数/内容流一致的上传副本。STM32L476RG一次轮询ReadError通过原task_id恢复，未重复提交。

源码检出CRLF与Git LF可导致raw normalizer SHA不同；`code-byte-equivalence.json`保留差异证明。
实际模块与d898743仅存在检出行尾差异，归一化逻辑的Git LF摘要仍为f5a8f9ce9977。
旧final缺完整runtime_config，不用当前默认值冒充历史实测。

## 环境与复现

Python3.12，项目用`uv sync --frozen`；依赖和实际版本见environment.json。需要PostgreSQL、Elasticsearch、
MinerU advanced、bge-m3、bge-reranker-v2-m3及可访问的LLM接口。凭据由未跟踪环境变量/.env提供，禁止写入代码。
本次未新增生产依赖；PDF/整页截图/个人工作台账不提交。

已有入口为`datasheet-agent-evaluate-chat`（`--golden dataset/external/datasheet-rag/eval_golden.yaml --split test
--concurrency 2 --timeout 600 --recursion-limit 40 --run-type rerun_agent --report <新路径>`）。
该入口沿用生产Agent/MCP及evaluate_case。本轮GPT接口兼容层移除原供应商reasoning_split扩展并使用官方输入token预检；
未将私有转发认证配置提交。直连官方接口时不能假定公司专用参数同样可用。
精确复放还需匹配corpus-lock的实际产物、文档路由映射和Judge接口；仅重新下载最新版PDF不能宣称相同输入回归。

固定答案重判读取原`retrieved_evidence`、原答案/Gold，用新选择器筛选后调用同一Judge；保持本轮接口/参数，
相同payload直接复用，变更payload另存报告。先验证答案SHA、文档归属和证据子集闭包，禁止覆盖原结果。
详见两份JSON、逐题CSV、experiment-lock/语料锁。公开锁只包含技术配置，个人预算/临时规划留在本地；原私有锁SHA仍可追溯。
模型温度1有随机性，供证覆盖修复可离线确定，分数变动仍可能含裁判波动。

内部49题不与本表混算：全部轨迹离线空池26→0；新统一接口只诊断无已知冲突的40题（21 pass/17 partial/2 fail），
9个已知来源/参考问题留在总体清单待审。更正稿见`dataset/internal/gold20/reference_review.yaml`，未覆盖原候选或用于本轮评分。
