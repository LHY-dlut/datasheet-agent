# 入库语义 P0 实测验收（真实服务）

日期：2026-12-11
代码：`45d31e7`（入库默认复用同 SHA 文档，重解析改为显式 `force_reparse`）
验证实例：本机 `127.0.0.1:8002`（新代码；8001 仍是旧进程，沙箱内无法重启）
MinerU：4.0.2（`http://your-mineru-host:7000`），用量计数作为"是否新增提交"的判据

## 1. 同 SHA、ready 非 legacy 文档重复上传

对象：`legacy:OPA188`（此前事故中已被迁移为非 legacy，ready，516 chunks）

| 项 | 结果 |
|---|---|
| HTTP | 202 |
| `reused` | **true** |
| `status` / `chunk_count` | ready / **516（不变）** |
| `mineru_task_id` | `job_bbb98fb976da0369d9ada0b0`（沿用原任务） |
| `attempts` | 2（未新增） |
| MinerU `jobs_created` | 5 → **5（未增加）** |

## 2. 同 SHA、ready **legacy** 文档重复上传（核心场景）

对象：`legacy:OPA211`（ready，`is_legacy=true`，629 chunks）

| 项 | 结果 |
|---|---|
| HTTP | 202 |
| `reused` | **true** |
| `status` / `chunk_count` | ready / **629（不变）** |
| `is_legacy` | **true（未发生隐式迁移）** |
| `mineru_task_id` | None（legacy 无任务） |
| MinerU `jobs_created` | 5 → **5（未增加）** |

修复前同样操作会清空 markdown/artifact/chunks 路径、`is_legacy=false` 并重新调度解析。

## 3. 全新 PDF 首次上传 → 解析 → 检索阅读

对象：`answer_artifacts/review_batch_c/q016_doc3_selected_pages.pdf`（221KB，5 页，未入库）

| 步骤 | 结果 |
|---|---|
| 上传 | 202，`doc-544cc4c41f19790949b422ac6831856e`，`status=parsing`，MinerU `job_21fe66ead4e64b23b3e18850` |
| **处理中再次上传同文件** | 202，**`reused=true`**，返回原文档与原任务，`attempts=1` 未重复提交 |
| 等待 | 约 20s 后 `status=ready`，**92 chunks** |
| MinerU `jobs_created` | 5 → **6（仅 1 次提交）** |
| `POST /v1/search:batch`（2 query） | 3.06s，10 命中；Top 命中 p.4「INPUT/OUTPUT FUNCTIONAL DESCRIPTION」 |
| `GET /v1/evidence/{chunk_id}` | 0.061s，p.4 真实原文：`Symbol: VDDQ \| Type: Supply \| Function: DQ Power Supply: 1.2 V +/- 0.06 V` |
| `GET /v1/documents/{id}/outline` | 8 sections，`truncated=false` |
| `POST .../sections:read`（4.0 INPUT/OUTPUT FUNCTIONAL DESCRIPTION） | 0.062s，**28 blocks**，`truncated=false`，`next_cursor=null` |

## 4. 错误路径

- 加密 PDF（`SPEC2010071900040.pdf`）上传 → **HTTP 422** `invalid_request: encrypted PDFs are not supported`，
  未产生文档与 MinerU 任务。

## 5. 观察（未修）

- `sections:read` 对"只含标题 chunk"的章节返回 `blocks: []`（如 `sec-f86f903e0fa379ab2a91`，`chunk_count=1`）。
  属正常表现（无正文块），但调用方需知道可能出现空 blocks。

## 6. 未覆盖

- `force_reparse=true` 的真实重建（会改变生产数据）——仅单测覆盖：legacy 升级、活动任务 409、job 重置。
- failed 文档重复上传不自动重试——当前库内无 failed 文档，仅单测覆盖。
- SRM 命中已有文档复用——单测/集成测试覆盖，未做真实 SRM 联调。

## 7. 数据副作用

本次未触发任何重解析，既有文档 chunks 未变化（OPA188 516、OPA211 629 与验收前一致）。
新增 1 份文档 `doc-544cc4c41f19790949b422ac6831856e`（92 chunks）。
