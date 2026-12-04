# MinerU API contract（4.0.2 / `/v1`）

## Verified deployment

- External base URL: `http://your-mineru-host:7000`
- Version: **4.0.2**，协议 `/v1`，匿名访问（无 token）
- 单文件上限：1000 页 / 200 MB；`max_concurrent_jobs = 2`
- 档位（`GET /v1/tiers`）：`flash`、`basic`、`standard`、`advanced`
  - `standard` 与 `advanced` 都用 `MinerU2.5-Pro-2605-1.2B`；`advanced` 面向难文档，本项目默认
  - `ocr_mode`：`auto`（默认）/ `force` 等，由服务端解释
- 任务保留：`task_retention_seconds = 86400`；服务重启后旧 job id 返回 404

> 3.4.0 的 `:8000` + `/tasks` 协议已下线，`scripts/parse_pdf.py` 仅作历史参考。
> 当前客户端：`scripts/parse_pdf_v4.py`；项目内实现：`src/datasheet_agent/adapters/mineru.py`。

## Endpoints

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/v1/health` | `{"status":"ok","version":"4.0.2","features":{...}}` |
| GET | `/v1/tiers` | 档位列表与当前模型 |
| GET | `/v1/models` | 可用模型 |
| POST | `/v1/uploads` | 创建上传：`{filename,bytes,mime_type,purpose:"parse",sha256sum}` |
| PUT | `upload_url` | 按返回的 `upload_headers` 上传原始字节 |
| POST | `/v1/uploads/{id}/complete` | `{sha256sum}`，完成后返回 `file.id` |
| POST | `/v1/parse/jobs` | 创建解析作业（见下） |
| GET | `/v1/parse/jobs/{job_id}` | 作业状态与产物引用 |
| DELETE | `/v1/parse/jobs/{job_id}` | 取消作业（`200`，返回 `canceled`） |
| GET | `/v1/files/{file_id}/content` | 下载结果 ZIP（以 `PK` 开头） |
| GET | `/v1/usage` | 计费周期内的页数/文件数/作业数 |

## 作业请求

```json
{
  "files": [
    {
      "source": {"type": "file_id", "file_id": "file-..."},
      "page_range": "1-100"
    }
  ],
  "tier": "advanced",
  "ocr_mode": "auto",
  "output_formats": ["zip"]
}
```

- `page_range`：1 基、闭区间，如 `"1-100"`；整篇用 `"all"`。
- 单个作业只支持一个文件（客户端按此约束实现）。
- 收件后返回 `job_id`，状态机：`queued → running → completed | partial | failed | canceled`。

## 结果

- 完成后 `files[0].output_files.zip.file_id` 指向结果包：
  `GET /v1/files/{file_id}/content`，内容是标准 ZIP。
- ZIP 内主 Markdown 为 `markdown.md`（可能位于子目录），图片在 `images/` 下。
- `partial` 表示部分页失败；`failed` 带 `files[0].error.message`。

## 大文件

- 4.x 单文件上限 1000 页，整篇提交是允许的。
- 但 worker 对个别大 PDF 会卡死（`running` 但文件级长期 `queued`），因此默认仍按 100 页分段
  （`page_range="1-100"`、`"101-200"`…），失败的分段二分重试，成功后按页序合并 Markdown 与图片。
- 分段只影响传输与重试粒度，合并后的文本顺序与整篇一致。

## 失败排查

- 作业长期 `queued` 且 `started_at = null`：调度器/worker 卡死，只能重启服务；
  取消作业（`DELETE`）不会释放已卡住的 worker。
- 大量并发提交会显著提高卡死概率；串行提交、一份完成再提下一份最稳。
- 服务重启后旧 job id 返回 404，且内存队列清空。
