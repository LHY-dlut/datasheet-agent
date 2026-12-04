# datasheet-rag golden 评测集导入（单手册题）

把 [palginpav/datasheet-rag](https://github.com/palginpav/datasheet-rag) 的 golden 评测集中
**涉及单个器件手册的题目**（90 题：81 可答 + 9 拒答；跨手册 comparison 题不在范围内）
导入本项目评测。手册 PDF 与解析 Markdown **不入库**，运行前自动检测缺失并下载/解析。

## 文件说明

| 文件 | 作用 |
|---|---|
| `manifest.json` / `golden.jsonl` / `source_commit.txt` | 上游数据快照与来源 commit |
| `eval_golden.yaml` | 转换为本项目 schema 1.3 的黄金集（90 题，split=test） |
| `download_report.json` | 首次下载的 sha256/页数比对记录（18 份精确一致、19 份厂商字节漂移） |
| `prepare_corpus.py` | **运行前预检**：缺 PDF 自动下载、缺 parse 自动补齐（MinerU 优先；`--require-mineru` 禁止静默降级；默认按 100 页分段） |
| `convert_golden.py` | 从 golden.jsonl 重新生成 eval_golden.yaml（一般无需执行） |
| `import_and_index.py` | legacy 导入 + 逐份 reindex 入 ES（已 ready 自动跳过） |
| `parse_external_pdfs.py` / `parse_local_fallback.py` | 批量解析脚本（MinerU / 本地兜底），prepare_corpus 内部已按需调用 |
| `rejudge_failed.py` | 对报告中裁判失败的题用相同答案补跑裁判并合并 |
| `gold_corrections.md` | 5 道金标问题的修正/标注记录（g013/g018/g038/g061/g063） |
| `run_eval.sh` | 一键串联：预检 → 导入索引 → 评测 |

## 运行

```bash
# 前置：ES/Postgres（docker-compose-base.yaml）、8001 服务（uv run datasheet-agent）
# embedding/rerank/LLM 按 .env 配置可达
bash dataset/external/datasheet-rag/run_eval.sh
```

可选环境变量：`REPORT`（报告路径）、`SPLIT`、`CONCURRENCY`、`AGENT_MODEL`、`JUDGE_MODEL`。

注意：默认模型为 agent=`glm-5.3`、judge=`glm-5`（与 `.env` 一致，
裁判 16k tokens / 300s 超时以适配推理模型输出）。2026-11-30 首轮评测因原配 MiniMax 系模型
欠费曾临时使用 `glm-5` + `deepseek-v4-flash-yjq`，结果见首轮报告的限制说明。

## 结果

- **12-04 基线（MinerU advanced 重解析）**：80 pass / 10 partial / 0 fail（88.9%），
  citation 3.24/4 为最弱维度，10 道 partial 全部是"答案对、引用弱"。
  汇总见 `reports/agent/external-datasheet-rag-mineru-baseline-analysis.md`，
  逐题报告为同目录 `external-datasheet-rag-mineru-baseline.md`。
- **11-30 首轮（历史参考）**：76 pass / 10 partial / 4 fail（84.4%），
  见 `reports/agent/external-datasheet-rag-golden-test-analysis.md`；
  该报告里的"90% pass+partial"应为 95.6%，"19 一致 / 18 漂移"应为 18/19。
