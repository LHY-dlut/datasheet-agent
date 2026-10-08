"""Publication metadata retained independently of generated tool schemas."""

from typing import Any

# ruff: noqa: E501 -- preserve the existing publication metadata verbatim

CONTRACT_HEADER = """contractVersion: "1.0.0-draft"
mcpProtocolRevision: "2025-11-25"
jsonSchemaDialect: "https://json-schema.org/draft/2020-12/schema"
service: datasheet-knowledge-base
status: draft
references:
  toolsSpecification: "https://modelcontextprotocol.io/specification/2025-11-25/server/tools"
  schemaReference: "https://modelcontextprotocol.io/specification/2025-11-25/schema"

purpose: >-
  器件手册知识库一期 MCP 工具契约。该文件是 Mock Server、服务端实现和
  契约测试的设计期单一事实来源；运行时仍以 MCP tools/list 返回为准。

publication:
  phase1ToolCount: 8
  excluded:
    - name: list_section_elements
      decision: merged
      reason: 元素数量合并到 get_document_outline，带类型的内容块合并到 read_document_sections。
    - name: ask_datasheet
      decision: rest_only
      reason: 与 search_evidence 和独立 Agent 的答案生成职责重复；/v1/ask 仅用于演示、基线和评测。
    - name: get_structured_parameters
      decision: phase2
      reason: 待结构化 Schema、审核、版本失效和影子评测机制成熟后发布。

conventions:
  structuredContent: >-
    成功结果放在 CallToolResult.structuredContent 中，并必须符合工具的 outputSchema。
  identity: 用户、租户和 SRM 委托身份通过 MCP 传输和服务上下文传递，不放入工具参数。
  pagination: 游标是不透明字符串；列表结果返回 truncated 和 next_cursor。
  artifacts: 大文件只返回受控资源 URI，不把 PDF 或整份 Markdown 放入工具文本结果。
  versions: 已有字段必须如实返回；Revision 和 artifact_version 尚未实现的生命周期工具不得伪造该信息。

errorContract:
  transportErrors: >-
    未知工具、无效 JSON-RPC 或参数不符合 inputSchema 使用 MCP/JSON-RPC 协议错误。
  domainErrors: >-
    业务失败使用 CallToolResult.isError=true 且省略 structuredContent，content 只包含一个
    TextContent，其 text 是符合 domainErrorSchema 的 JSON 字符串。这避免错误结果违反工具的成功 outputSchema。
  domainErrorSchema:
    $schema: "https://json-schema.org/draft/2020-12/schema"
    type: object
    additionalProperties: false
    required: [code, message, retryable, trace_id]
    properties:
      code: {type: string}
      message: {type: string}
      retryable: {type: boolean}
      details: {type: object, additionalProperties: true}
      trace_id: {type: string}
  codes:
    - INVALID_REQUEST
    - NOT_FOUND
    - DOCUMENT_NOT_READY
    - AMBIGUOUS_DOCUMENT
    - EVIDENCE_NOT_FOUND
    - ACCESS_DENIED
    - STALE_ARTIFACT
    - PAYLOAD_TOO_LARGE
    - RATE_LIMITED
    - DEPENDENCY_UNAVAILABLE
    - INTERNAL_ERROR

"""

TOOL_METADATA: dict[str, dict[str, Any]] = {
    "resolve_datasheet": {
        "title": "解析器件手册",
        "description": "根据公司 12 位器件代码查找当前用户可访问的 SRM 手册候选。 当前不支持按 MPN、Revision "
        "或文档类型查询。",
        "_meta": {
            "com.zte.datasheet/implementation": {
                "restEndpoint": "GET /v1/components/{component_code}/documents",
                "status": "implemented",
            }
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    },
    "ingest_datasheet": {
        "title": "入库器件手册",
        "description": "根据公司 12 位器件代码从 SRM 下载 PDF 并发起入库。候选多于一个时必须传入 "
        "resolve_datasheet 返回的 file_name。根据文件 SHA-256 复用已有文档：处理中或成功时返回"
        "当前状态，失败时自动启动重试并保留 document_id；reused 表示复用文档记录。 "
        "用户上传文件目前仍通过 REST POST /v1/documents 处理。",
        "_meta": {
            "com.zte.datasheet/implementation": {
                "restEndpoint": "POST /v1/srm/documents:ingest",
                "status": "implemented",
            }
        },
        "annotations": {
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    },
    "get_ingestion_status": {
        "title": "查询手册入库状态",
        "description": "按 document_id 查询文档的解析、规范化和索引状态及错误信息。",
        "_meta": {
            "com.zte.datasheet/implementation": {
                "restEndpoint": "GET /v1/documents/{document_id}",
                "status": "implemented",
            }
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    "search_evidence": {
        "title": "检索手册证据",
        "description": "在指定文档内并发执行 1 至 8 个由 Agent 提供的原子查询。每个查询独立执行 "
        "BM25、向量或混合召回及可选 Rerank，结果按 query_id 分组且保持输入顺序； "
        "工具不分解问题、不跨查询融合排名。如需完整原文、表格或定位，再调用 get_evidence。",
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    "get_evidence": {
        "title": "获取完整证据",
        "description": "按 chunk_id 展开完整原文、条件、表格上下文、页码和 bbox，用于核对检索摘要和引用定位。",
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    "get_document_outline": {
        "title": "获取手册目录",
        "description": "分页返回文档的稳定章节 ID、层级、页码范围和元素数量，供全文任务建立完整的章节队列。",
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    "read_document_sections": {
        "title": "读取手册章节",
        "description": "按章节 ID 和游标分页返回有序内容块。内容块携带元素 ID、类型、页码和引用信息， "
        "可直接用于全文提取和覆盖检查。",
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    "get_document_artifact": {
        "title": "获取手册产物",
        "description": "获取原始 PDF、Markdown 或解析产物的短期受控 MCP "
        "资源引用。该工具不直接返回大文件内容。",
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
}
