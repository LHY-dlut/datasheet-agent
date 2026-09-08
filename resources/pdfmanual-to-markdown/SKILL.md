---
name: pdfmanual-to-markdown
description: "凡是需要把 PDF 文件或 PDF 附件通过 MinerU 转换、解析、OCR 或提取为 Markdown 的请求，都要调用本 skill，包括批量 PDF 转换、恢复已超时的 MinerU 任务、查询 MinerU 任务状态或 task ID。不要凭自身知识直接做 PDF 转 Markdown 或直接调用 MinerU API，务必通过本 skill 执行实际转换。触发关键词：PDF转Markdown、解析PDF、提取PDF为MD、OCR PDF、批量转换PDF、查询MinerU任务状态、resume MinerU task、MinerU task ID。以下场景不要使用：询问已解析内容、RAGFlow 文档检索、DOCX/HTML/PNG 格式转换、MinerU 部署配置类问题。"
compatibility: "需要 Python 3.6+、requests 库、可访问已配置的 MinerU HTTP API 的网络，以及文件系统写入权限。"
---

# PDF手册解析转MD

通过已部署的 MinerU 服务转换本地 PDF 或 PDF 附件。内置脚本负责任务提交、大型手册按 100 页自动分段、状态轮询、安全解压、输出整理、Markdown 与图片合并、任务续查，以及机器可读的错误信息，从而保证整个流程是确定性的。

## 默认行为

- MinerU API：`http://your-mineru-host:8000`
- 解析配置：`backend=hybrid-engine`、`parse_method=auto`、`effort=medium`
- 上述默认值与既有的完整手册解析流程保持一致。除非用户明确要求，或 `auto` 已确实暴露出文本层问题，否则不要切换为强制 OCR。
- 每个已提交任务最多等待 30 分钟，每 3 秒轮询一次。
- 提交前先统计 PDF 页数。超过 100 页的 PDF 会自动通过 `/tasks` 配合 `start_page_id`/`end_page_id` 按 100 页分段解析；若某个跨多页的分段失败，脚本会将该页码范围二分并重试更小的分段，然后才判定失败。成功的分段会合并为一个 Markdown 文件，并生成统一的 `images/` 目录和本地结果 ZIP。
- 除非用户指定保存位置，否则每次运行的结果默认保存在 `~/Documents` 或 `~/文档` 目录下的 `mineru_outputs/<pdf-name>/<timestamp>/` 下，绝不覆盖此前的运行结果。输出根目录基于当前用户主目录解析，因此在任何机器上都可用；需要指定具体位置时，用 `MINERU_OUTPUT_ROOT` 或 `--output-root` 覆盖。
- 保存主 Markdown、`images/`、MinerU 结果 ZIP 和 `task_metadata.json`。解压出的原始文件默认视为临时文件；仅在排障时使用 `--keep-raw`。
- 多个 PDF 依次提交。无效文件单独报告，不影响后续有效 PDF 继续运行。

仅在排查 API 问题或调整高级请求参数时，才需要阅读 [references/api-contract.md](references/api-contract.md)。

## 确定输入文件

1. 对于本地路径，严格按用户给出的路径使用。相对路径相对于当前工作区。
2. 对于 PDF 附件，使用 Claude Code 提供的附件路径。如果提示词提到了附件但没有可读路径，应向用户索要本地路径，而不是猜测路径或上传名称相近的其他文件。
3. 如果提供了多个 PDF，保持用户给出的顺序。
4. 不要因为目标文件无效或为空，就改用其他文档替代。

## 检查服务健康状态

在一次请求中首次解析之前，先运行：

```bash
python3 "$SKILL_DIR/scripts/parse_pdf.py" health
```

如果健康检查失败，原样报告脚本输出的结构化错误。不要静默切换到其他解析器。恢复或重新配置远端 MinerU 服务属于常规转换之外的运维操作；仅在用户明确要求恢复服务时才执行。

## 解析 PDF 文件

使用确定性脚本，而不是临时手写 `curl` 命令：

```bash
python3 "$SKILL_DIR/scripts/parse_pdf.py" parse "/path/to/manual.pdf"
```

解析多个 PDF 时，按顺序传入：

```bash
python3 "$SKILL_DIR/scripts/parse_pdf.py" parse "/path/a.pdf" "/path/b.pdf"
```

常用的高级覆盖参数：

```bash
# 仅在必要时强制 OCR
python3 "$SKILL_DIR/scripts/parse_pdf.py" parse "/path/to/scan.pdf" --parse-method ocr

# 指定文档语言
python3 "$SKILL_DIR/scripts/parse_pdf.py" parse "/path/to/manual.pdf" --lang en

# 提交后不等待；分段运行时会提交所有分段并报告每个分段的 task_id
python3 "$SKILL_DIR/scripts/parse_pdf.py" parse "/path/to/large.pdf" --no-wait

# 调整或关闭大型手册自动分段
python3 "$SKILL_DIR/scripts/parse_pdf.py" parse "/path/to/manual.pdf" \
  --chunk-threshold-pages 100 --chunk-pages 100
python3 "$SKILL_DIR/scripts/parse_pdf.py" parse "/path/to/manual.pdf" --no-auto-chunk

# 仅在排障时保留 MinerU 解压出的原始文件
python3 "$SKILL_DIR/scripts/parse_pdf.py" parse "/path/to/manual.pdf" --keep-raw

# 覆盖输出根目录或服务地址
python3 "$SKILL_DIR/scripts/parse_pdf.py" parse "/path/to/manual.pdf" \
  --output-root "/other/output" --base-url "http://host:8000"
```

不要为大型手册手写分页脚本或临时 `curl` 请求。是否整本提交还是分段提交，交由 `parse_pdf.py` 判断。脚本内部使用 0 基页码范围字段，保留每个分段的 task ID 和 ZIP，对失败的多页分段拆分成更小范围重试，并且只有在合并后的 Markdown 通过产物校验后才报告 `completed`。

## 处理完成、超时与错误

脚本输出 JSON。每条结果独立解读：

- `status: completed`：单任务运行时报告 `main_markdown`、`images_dir`、`result_package`、`task_id`；分段运行时报告 `chunk_count` 和各分段 task ID，并附上质量检查结果。
- `status: timeout_waiting`：本地 30 分钟等待结束，但远端任务并未被取消。报告 `task_id`、metadata 路径和准确的续查命令。
- `status: pending` 或 `processing`：报告当前状态和 task ID。
- `status: failed` 或 `error`：原样报告错误对象，以及已保留的 task ID 和输出目录。
- 退出码 `0` 表示全部完成；`2` 表示至少有一个任务仍可续查；`1` 表示至少有一个输入或任务失败。批量模式下，即使某个文件失败，也要照常报告成功的文件。

脚本会拒绝虚假成功的输出，例如空 Markdown、内嵌 Base64 图片、不安全的 ZIP 路径，或缺失的本地图片引用。

## 续查任务

查询并下载已知任务：

```bash
python3 "$SKILL_DIR/scripts/parse_pdf.py" status "<task-id>" --wait
```

只查询状态，不等待也不下载：

```bash
python3 "$SKILL_DIR/scripts/parse_pdf.py" status "<task-id>" --no-download
```

MinerU API 重启会使内存中的 task ID 失效。如果 API 返回 `404`，应说明远端任务记录已不存在，并指向本地保留的 `task_metadata.json`；不要假装任务仍在运行。

## 报告结构

最终回复要简洁、可执行：

```text
解析状态：完成 / 等待超时 / 失败
源文件：...
Markdown：...
图片目录：...
结果包：...
Task ID：...
说明：图片数量、Markdown 字符数，或明确错误/续查命令
```

批量请求时，每个输入用一行呈现，并附上完成 / 待处理 / 错误的汇总。除非用户要求查看，不要把完整 Markdown 内容粘贴到对话中。
