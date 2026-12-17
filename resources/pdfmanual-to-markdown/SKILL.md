---
name: pdfmanual-to-markdown
description: "凡是需要把 PDF 文件或 PDF 附件通过 MinerU 转换、解析、OCR 或提取为 Markdown 的请求，都要调用本 skill，包括批量 PDF 转换、查询 MinerU 任务状态或 job ID。不要凭自身知识直接做 PDF 转 Markdown 或直接调用 MinerU API，务必通过本 skill 执行实际转换。触发关键词：PDF转Markdown、解析PDF、提取PDF为MD、OCR PDF、批量转换PDF、查询MinerU任务状态、MinerU job ID。以下场景不要使用：询问已解析内容、RAGFlow 文档检索、DOCX/HTML/PNG 格式转换、MinerU 部署配置类问题。"
compatibility: "需要 Python 3.8+、可访问 MinerU 4.x（/v1 协议）HTTP API 的网络和文件写入权限；脚本只用标准库，pypdf 仅用于统计页数（缺失时回退到 PDF 元数据）。"
---

# PDF手册解析转MD

通过已部署的 MinerU 服务把 PDF 转成 Markdown + 图片。脚本负责任务提交、页段拆分（可选）、状态轮询、安全解压、Markdown 与图片合并、结构化产物保留，以及机器可读的错误输出。

> 当前离线部署：**MinerU 4.0.2，`/v1` 协议，宿主机 `http://your-mineru-host:7000`**（容器内 8000）。
> 旧版 3.4.0 的 `/tasks` 协议（宿主机 8000）已下线；`scripts/parse_pdf.py` 只作历史参考，**默认使用 `scripts/parse_pdf_v4.py`**。

## 默认行为

- API：`http://your-mineru-host:7000`（可用 `--base-url` 覆盖）。
- 解析配置：`tier=advanced`、`ocr_mode=auto`；4.x 档位为 flash/basic/standard/advanced，`advanced` 与既有完整手册流程一致。
- 除非用户明确要求，或 `auto` 已确认文本层不可用，否则不要改档位、不要强制 OCR。
- **默认整篇提交**：4.x 单文件上限 1000 页，整篇提交少一次拆分/合并开销。
- 需要容错时再开分段：`--chunk-pages 100`（1 基 `page_range`，如 `1-100`）。分段只是把大任务拆小，**不会自动二分重试**；某段失败会报错并保留 `job_id`，由人决定是否缩小范围重跑。
- 单份最多等待 `--timeout`（默认 1800 秒），每 5 秒轮询一次。
- 输出目录：默认 `~/mineru_outputs/<pdf-name>/<timestamp>/`，可用 `MINERU_OUTPUT_ROOT` 或 `--output-root` 覆盖；受限沙箱里请显式指到工作区内。
- 产物：`<stem>.md`、`images/`、`task_metadata.json`（含 pages、ranges、task_ids、tier、字符数、完成时间），以及 ZIP 里的 `middle_json.json` / `structured_content.json`（若存在，会一并保留，供带页码/bbox 的结构化入库使用）。
- 多个 PDF 按顺序处理；单个文件失败不影响其它文件。

仅在排查接口或调整参数时阅读 [references/api-contract.md](references/api-contract.md)。

## 确定输入文件

1. 本地路径严格按用户给出；相对路径相对当前工作区。
2. PDF 附件使用调用方提供的本地路径；没有可读路径就向用户要，不要猜、不要用同名文件顶替。
3. 多个文件保持用户给出的顺序。
4. 文件无效或为空就单独报错，不要换别的文档替代。

## 检查服务健康状态

解析前先探活：

```bash
python3 "$SKILL_DIR/scripts/parse_pdf_v4.py" health
```

期望返回 `{"status":"ok","version":"4.0.2",...}`。健康检查失败就原样报告结构化错误，**不要静默换解析器**；重启/重配远端服务属于运维操作，只在用户明确要求时做。

## 解析 PDF 文件

```bash
python3 "$SKILL_DIR/scripts/parse_pdf_v4.py" parse "/path/to/manual.pdf"
```

多个文件：

```bash
python3 "$SKILL_DIR/scripts/parse_pdf_v4.py" parse "/path/a.pdf" "/path/b.pdf"
```

常用覆盖参数：

```bash
# 需要按页段提交时（默认 0 = 整篇）
python3 "$SKILL_DIR/scripts/parse_pdf_v4.py" parse "/path/big.pdf" --chunk-pages 100

# 覆盖输出目录、档位、服务地址、等待时长
python3 "$SKILL_DIR/scripts/parse_pdf_v4.py" parse "/path/manual.pdf" \
  --output-root "/work/out" --tier advanced --base-url "http://your-mineru-host:7000" --timeout 1800
```

不要手写 curl 或临时分页脚本。整篇还是分段由 `--chunk-pages` 决定；分段时按页序合并 Markdown，并汇总图片到统一 `images/`。

## 并发与性能（实测）

同一台机器上的经验值（20–35 页小文档 / 40–57 页大文档）：

| 并发 | 小文档 | 大文档 |
|---|---|---|
| 1 | 基准（约 46s/篇） | 基准（约 82s/篇） |
| 2 | 变快 | 变慢（约 115s/篇） |
| 3 | 最快（约 27–37s/篇） | 明显变慢 |
| 4 | 比 2 略差 | 最差（约 200s+/篇） |

结论：**小文档（≤35 页）并发 3，大文档（>35 页）串行**；不要对 40 页以上文档开并发。批量解析可以先用 pypdf 读页数分桶，再分别提交。

## 处理完成、超时与错误

脚本输出 JSON 数组，每个输入一条：

- `status: completed`：`main_markdown`、`images_dir`、`pages`、`ranges`、`task_ids`、`images`、`characters`。
- `status: failed`：`error`（含失败原因、页段和 `job_id`），输出目录保留。
- `status: error`：输入本身有问题（文件不存在等），未提交。

退出码：`0` 全部完成；`1` 至少一个失败。批量模式下即使部分失败，也要正常报告成功的文件。

状态机（`GET /v1/parse/jobs/{id}`）：`queued → running → completed | partial | failed | canceled`。`partial` 表示部分页失败，按完成处理但要在报告里注明。

## 查询与取消任务

```bash
# 只查状态，不下载
python3 "$SKILL_DIR/scripts/parse_pdf_v4.py" status "<job-id>"

# 取消（脚本内部失败时会自动调用；也可手工）
curl -X DELETE "http://your-mineru-host:7000/v1/parse/jobs/<job-id>"
```

注意：

- 服务重启会清空内存队列，旧 `job_id` 返回 **404**；此时以本地 `task_metadata.json` 为准，不要假装任务还在跑。
- 作业长期 `queued` 且 `started_at = null`、队列堆积但没有 `running`，是 worker 卡死的典型特征：先 `DELETE` 取消，再重启 `mineru-api`；调并发或线程都无效。

## 报告结构

最终回复保持简洁：

```text
解析状态：完成 / 失败 / 错误
源文件：...
Markdown：...
图片目录：...
Job ID：...
说明：页数、分段范围、图片数量、Markdown 字符数，或明确的错误与续查方式
```

批量请求时每个文件一行，并给出完成 / 失败汇总。除非用户要求，不要把完整 Markdown 贴进对话。
