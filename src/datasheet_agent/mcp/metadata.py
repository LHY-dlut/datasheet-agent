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
  phase1ToolCount: 9
  excluded:
    - name: list_section_elements
      decision: merged
      reason: 元素数量合并到 get_document_outline，带类型的内容块合并到 read_document_sections。
    - name: ask_datasheet
      decision: rest_only
      reason: /v1/ask 直接调用 Agent；MCP 只提供检索与阅读工具，不重复提供答案生成工具。
    - name: list_parameter_profiles
      decision: rest_only
      reason: 参数模板定义仅通过 REST GET /v1/parameter-profiles 暴露，不在 MCP 单独发布。
    - name: get_structured_parameters
      decision: rest_only
      reason: 已缓存参数查询仅通过 REST GET /v1/documents/{document_id}/parameters 暴露，MCP 统一通过 extract_datasheet_parameters 优先复用缓存返回。
    - name: compare_datasheet_parameters
      decision: rest_only
      reason: 多手册对比编排与报告生成交由上层 Skill 完成，后端对比接口仅通过 REST POST /v1/parameters:compare 保留。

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
    - DOCUMENT_COMPONENT_CONFLICT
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
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    "get_evidence": {
        "title": "获取完整证据",
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    "get_document_outline": {
        "title": "获取手册目录",
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    "read_document_sections": {
        "title": "读取手册章节",
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    "get_document_artifact": {
        "title": "获取手册产物",
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    "extract_datasheet_parameters": {
        "title": "抽取器件手册参数",
        "_meta": {
            "com.zte.datasheet/implementation": {
                "restEndpoint": "POST /v1/parameter-extractions",
                "status": "implemented",
            }
        },
        "annotations": {
            "readOnlyHint": False,
            "destructiveHint": False,
            # 提交模式会创建新任务且可能重新计费；job_id轮询虽只读，整体不能宣称幂等。
            "idempotentHint": False,
            "openWorldHint": False,
        },
    },
}
