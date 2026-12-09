# 入口审计更正：本目录是Chat诊断，不是Review措施验收

用户指出项目已经明确使用chunk ID后，重新核对了远端运行源码、提示词快照、实际消息和当前GitHub分支。
发现这轮评测选择了旧自由文本入口，没有对齐现有结构化Review查证内核。

| 链路 | 实际机制 | 本轮是否使用 |
|---|---|---|
| `evaluation/agent.py → chat.build_graph` | 模型自由文本；提示词仍允许页码/章节，评测再按文本关联候选 | 是 |
| `/v1/datasheet-agent/ask → ReviewRuntime` | `DocumentAssessment.chunk_ids`、原文回填、引用归属与supported校验 | 否 |

第一轮90题答案没有显式写chunk ID；后续65个已判答案只有1个显式写出ID。
**这个计数只描述Chat输出，不能拿它判断Review结构化引用是否有效**：Review的可读答案本来就可以不写ID，
引用放在items/evidence中。问题在于选错评测路径，未复用结构化通道，而不只是模型没遵守文字提示。

因此，本目录的37份重解析、实际65题判定和两次恢复记录均保留，但只能作为对应Chat配置的真实诊断。
它们不能证明用户已更新的Review措施不奏效，也不能作为Review的回退或提升分数。
尤其是只扩展页码/章节匹配，没有解决“新措施未进入评测”的入口问题。

本次整改复用现有Review实现，未另造引用协议：

1. 增加 `datasheet-agent-evaluate-review`，外部集启动脚本改用该入口，新报告文件与旧Chat分开。
2. 单册直接指定已入库文档，复用线上 `investigate_document`、原文回填、`finalize` 与渲染。
3. Judge按结构化ID取已校验原文，不从答案文字推测引用；无效、未知或跨文档ID不能作为supported送判。
4. 工具候选与被引用原文分开记录，优先解析MCP结构化artifact，保留查证消息和程序回填日志。
5. 加入corpus-lock路由，复用现有37份解析及索引，不因更换评测入口重解析。

上述为离线修复；真实Review小样本及完整90题尚未运行，不宣称已有Review成绩。
后续先在正确入口验证小样本，固定该路径、提示词、Gold、语料与Judge，再跑完整集。
暂停继续补旧Chat的剩余题，避免消耗费用却仍未验证目标措施。
