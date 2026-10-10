# MinerU 4.0 原生接入验证

验证日期：2026-10-10。目标服务 `http://your-mineru-host:7000`，实测版本 4.0.2，匿名访问。
默认配置为 `advanced + auto`；接口和产物按新版协议实现。

## 自动检查

- `uv run pytest --tb=short`：360 passed、4 skipped；跳过项为已有可选测试。
- `uv run ruff check src tests`：通过。
- `uv run mypy`：63 个源文件通过。
- `uv run datasheet-agent-mcp-export --check`：通过。
- `git diff --check`：通过。

## 真实服务验证

- 两页样本 `Spec2021042300126`：上传、全页解析和 ZIP 下载成功，原生产物分块得到 28 个块。
- 三页 Littelfuse 501 手册：经服务上传、解析、分块、向量化和索引，状态达到 `ready`。
- 生成 56 个块：37 个表格行、9 个图像块、3 个标题、3 个段落、4 个列表。
- 核对全部三页、实际 advanced 档位、表格合并单元格、15A 行的 0.00250Ω 电阻、80% 连续工作电流脚注、图片引用和 PDF points 坐标。
- `/v1/search` 混合检索及 rerank 正常，结果带页码和 bbox；重复上传复用已入库文档。
- `/health` 返回 healthy，MinerU capabilities 包含版本和新版 features。

## 开发数据重建

确认无服务进程运行后，已删除并重建 `runtime/datasheet-agent` 下的开发数据库及运行缓存
（包括原 metadata.sqlite3、agent.sqlite3）。已删除本项目旧 `datasheet-agent-chunks-v1/v2`
索引，重建 v2 和 `datasheet-agent-chunks-current` 别名。新库当前只有上述三页验证手册。
原始 dataset、评测集、历史报告、resources 和共享 Elasticsearch 的其他索引保留。

## 问答验收限制

正常 `/v1/ask` 返回 500：当前外部 LLM `tool_self_ds_v4_flash` 拒绝项目现有的
`response_format=json_object`，上游返回 400，提示 DSPARK speculative decoding 不支持
受语法约束的解码。该行为发生在解析、分块、索引和检索成功之后。

另做了只在验证进程内取消 response_format 的真实 LLM 测试，接口返回 200，
但对连续工作电流和15A额定参数两个问题均返回“证据不足”，未获得有效引用答案。
因此本次不能宣称完整问答验收通过；未修改项目的 LLM 配置或问答实现。
详细请求结果及原生产物保存在未提交的 `runtime/mineru-v4-validation/`。

协议参考：[HTTP API](https://github.com/opendatalab/MinerU/blob/master/docs/zh/usage/http_api.md)、
[输出格式](https://github.com/opendatalab/MinerU/blob/master/docs/zh/reference/output_files.md)。
