# MinerU API contract

## Verified deployment

- External base URL: `http://your-mineru-host:8000`
- Server listener: `0.0.0.0:8000`; `127.0.0.1:8000` is only the server's loopback address.
- Verified MinerU version: 3.4.0
- Protocol version: 2
- Authentication: none observed in the current internal deployment. The script optionally supports a Bearer token through `--token-env` if deployment policy changes.
- VLM runtime: transformers backend, ModelScope model source.

## Endpoints

- `GET /health`
- `POST /tasks`: asynchronous multipart submission, returns HTTP 202 and `task_id`
- `GET /tasks/{task_id}`: returns `pending`, `processing`, `completed`, or `failed`
- `GET /tasks/{task_id}/result`: returns ZIP or JSON after completion
- `POST /file_parse`: synchronous compatibility endpoint; the Skill prefers `/tasks` so a 30-minute local timeout can be resumed safely.

## Default multipart fields

| Field | Default | Rationale |
|---|---|---|
| `files` | required PDF | OpenAPI field is plural even for one file |
| `lang_list` | `ch` | Override with `--lang` for other primary languages |
| `backend` | `hybrid-engine` | Matches established full-manual parsing |
| `parse_method` | `auto` | Matches established full-manual parsing; use `ocr` only deliberately |
| `effort` | `medium` | Matches established full-manual parsing |
| `formula_enable` | `true` | Preserve formulas |
| `table_enable` | `true` | Preserve tables |
| `image_analysis` | `true` | Preserve image analysis |
| `return_md` | `true` | Main deliverable |
| `return_middle_json` | `true` | Preserve diagnostics/raw structure |
| `return_content_list` | `true` | Preserve structured content |
| `return_images` | `true` | Package image files rather than Base64 in Markdown |
| `response_format_zip` | `true` | Preserve Markdown, images, and raw output together |
| `return_original_file` | `false` | Avoid duplicating the source PDF |
| `start_page_id` | omitted | Optional 0-based inclusive start page; used by automatic chunking |
| `end_page_id` | omitted | Optional 0-based inclusive end page; used by automatic chunking |

## Large manual chunking

`POST /tasks` accepts `start_page_id` and `end_page_id`, both 0-based and inclusive. The Skill uses these fields for PDFs above 100 pages instead of hand-writing temporary split scripts. A 130-page PDF is initially submitted as pages 1-100 (`start_page_id=0`, `end_page_id=99`) and pages 101-130 (`start_page_id=100`, `end_page_id=129`). Each chunk has its own task ID, result ZIP, temporary extraction directory, and metadata entry. If a multi-page chunk fails, the client bisects that page range and retries smaller child chunks until they succeed or a single page still fails; only successful leaf chunks are merged into the final Markdown and combined `images/` directory. Temporary extraction directories are removed by default after successful merge; use `--keep-raw` when troubleshooting.

## Result retention and restart behavior

The current API reports `task_retention_seconds=86400`. Task state is maintained by the API process, so a service restart can make an old task ID return 404 even if a local `task_metadata.json` remains. Download completed results promptly.

## Output archive

MinerU ZIP paths normally follow:

```text
<document-stem>/hybrid_auto/<document-stem>.md
<document-stem>/hybrid_auto/images/*
<document-stem>/hybrid_auto/<document-stem>_middle.json
<document-stem>/hybrid_auto/<document-stem>_content_list.json
```

The script safely extracts the archive, copies the principal Markdown to the run root, copies images to `images/`, keeps the original ZIP, removes the extracted raw directory by default, and records all paths in `task_metadata.json`. Pass `--keep-raw` to retain extracted raw files for diagnosis.
