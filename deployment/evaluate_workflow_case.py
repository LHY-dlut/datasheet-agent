"""对冻结的24题清单或q017资料清单执行单题；每个代码版本在独立进程运行。"""

import argparse
import asyncio
import hashlib
import json
from pathlib import Path
from time import monotonic
from typing import Any

import httpx
from langchain.chat_models import init_chat_model
from langchain.mcp import MCPAdapter
from langchain_core.callbacks import AsyncCallbackHandler
from langchain_core.messages import AIMessage, HumanMessage

from datasheet_agent.agent import chat, review
from datasheet_agent.config import Settings
from datasheet_agent.evaluation.agent import audit_chunk_ids, collected_evidence


class Calls(AsyncCallbackHandler):
    def __init__(self):
        self.models = 0
        self.tools = []
        self.usage = []
        self.seen_models = set()
        self.seen_tools = set()

    async def on_chat_model_start(self, serialized, messages, **kwargs):
        if kwargs.get("run_id") in self.seen_models:
            return
        self.seen_models.add(kwargs.get("run_id"))
        self.models += 1

    async def on_tool_start(self, serialized, input_str, **kwargs):
        if kwargs.get("run_id") in self.seen_tools:
            return
        self.seen_tools.add(kwargs.get("run_id"))
        name = serialized.get("name")
        if name in review.INVESTIGATION_TOOLS:
            self.tools.append(name)

    async def on_llm_end(self, response, **kwargs):
        if response.llm_output:
            self.usage.append(response.llm_output)


def serialize(value):
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    raise TypeError(type(value).__name__)


async def run(args):
    manifest_bytes = args.input.read_bytes()
    inputs = json.loads(manifest_bytes)
    q017 = args.case == "q017"
    track = "q017" if q017 else "multi" if args.case.startswith("M") else "complex"
    case = (
        inputs["cases"][0]
        if q017
        else next(c for c in inputs["cases"][track] if c["id"] == args.case)
    )
    endpoint = args.mcp.rstrip("/")
    selected = (
        case["documents"]
        if q017
        else [
            inputs["documents"][name]
            for name in (case["manuals"] if track == "multi" else [case["document"]])
        ]
    )
    preflight = []
    async with httpx.AsyncClient(timeout=15, trust_env=False) as client:
        for doc in selected:
            result = await client.get(endpoint + "/v1/documents/" + doc["document_id"])
            result.raise_for_status()
            current = result.json()
            assert current["status"] == "ready" and current["sha256"] == doc["sha256"]
            if "chunks" in doc:
                assert current["chunk_count"] == doc["chunks"]
            preflight.append(
                {
                    "document_id": doc["document_id"],
                    "sha256": doc["sha256"],
                    "chunk_count": current["chunk_count"],
                }
            )
    settings = Settings(llm_max_tokens=8192 if q017 else 4096)
    assert settings.llm_model == "gpt-6.2-sol"
    calls = Calls()
    report = {
        "id": args.case,
        "arm": args.arm,
        "track": track,
        "run_type": "rerun_agent",
        "source_commit": args.commit,
        "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "model": settings.llm_model,
        "max_output_tokens": settings.llm_max_tokens,
        "preflight": preflight,
        "question": case["question"],
        "error": None,
    }
    started = monotonic()
    if track == "complex":
        messages = []
        trace = {}
        document_id = selected[0]["document_id"]
        graph = await chat.build_graph(
            settings.model_copy(
                update={
                    "agent_mcp_url": endpoint + "/mcp",
                    "field_workflow_enabled": True,
                    "field_workflow_concurrency": 2,
                    "field_workflow_timeout_seconds": 145,
                    "field_workflow_max_tool_calls": 40,
                    "field_workflow_max_model_calls": 24,
                }
            )
        )

        async def collect():
            nonlocal trace
            async for update in graph.astream(
                {
                    "messages": [
                        HumanMessage(
                            content=f"Use only document_id={document_id}. {case['question']}"
                        )
                    ]
                },
                {"recursion_limit": 48, "callbacks": [calls]},
                stream_mode="updates",
            ):
                for value in update.values():
                    if isinstance(value, dict):
                        messages.extend(value.get("messages", []))
                        trace = value.get("field_trace") or trace

        try:
            await asyncio.wait_for(collect(), timeout=155)
        except Exception as exc:
            report["error"] = f"{type(exc).__name__}: {str(exc)[:500]}"
        last = next((m for m in reversed(messages) if isinstance(m, AIMessage)), None)
        answer = last.text if last is not None and not last.tool_calls else ""
        evidence = collected_evidence(messages, document_id)
        report.update(
            answer=answer,
            field_trace=trace,
            messages=messages,
            cite_contract=audit_chunk_ids(answer, evidence, requires_id=True),
        )
    else:
        async with MCPAdapter(endpoint + "/mcp") as adapter:
            tools = {tool.name: tool for tool in await adapter.list_tools()}
        model = init_chat_model(
            model=settings.llm_model,
            model_provider="openai",
            base_url=str(settings.llm_url).rstrip("/"),
            api_key=settings.llm_api_key.get_secret_value(),
            max_tokens=settings.llm_max_tokens,
            timeout=settings.llm_request_timeout_seconds,
            max_retries=0,
            callbacks=[calls],
            extra_body={"reasoning_split": True},
        )
        documents = (
            case["documents"]
            if q017
            else [
                {
                    "document_id": inputs["documents"][part]["document_id"],
                    "file_name": part + ".pdf",
                    "sources": [{"brand_style": case.get("aliases", {}).get(part, part)}],
                }
                for part in case["manuals"]
            ]
        )
        warnings = [f"缺少就绪原题手册：{doc}" for doc in case.get("missing_documents", [])]

        class ReadyRuntime(review.ReviewRuntime):
            async def prepare(self, state):
                return {"documents": documents, "warnings": warnings}

        runtime = ReadyRuntime(
            settings.model_copy(
                update={
                    "review_document_concurrency": 3,
                    # 本脚本明确评测计划路径；服务默认开关不代表该实验的执行模式。
                    "review_planning_enabled": True,
                    "review_max_tool_calls": inputs["max_tool_calls"] if q017 else 9,
                    "review_max_model_calls": inputs["max_model_calls"] if q017 else 8,
                }
            ),
            model,
            tools,
        )
        # 与历史24题一致：175秒查证预算后合成另给23秒；q017保持240秒总预算。
        timeout = inputs["timeout"] if q017 else 175
        data: dict[str, Any] = {}
        try:
            if q017:
                data = await asyncio.wait_for(
                    runtime.graph().ainvoke(
                        {
                            "question": case["question"],
                            "component_code": case["material_code"],
                            "deadline": monotonic() + timeout,
                        },
                        {"callbacks": [calls]},
                    ),
                    timeout=timeout + 2,
                )
            else:
                # 通过一个主图节点承载调查，确保回调覆盖内部模型和MCP调用。
                from langgraph.graph import END, START, StateGraph

                graph = StateGraph(review.State)
                graph.add_node("investigate", runtime.investigate)
                graph.add_edge(START, "investigate")
                graph.add_edge("investigate", END)
                data = await asyncio.wait_for(
                    graph.compile().ainvoke(
                        {
                            "question": case["question"],
                            "documents": documents,
                            "warnings": [],
                            "deadline": monotonic() + timeout,
                        },
                        {"callbacks": [calls]},
                    ),
                    timeout=timeout + 2,
                )
                data["deadline"] = monotonic() + 23
                data.update(await runtime.aggregate(data))
                data.update(runtime.finalize(data))
            report.update(
                response=data["response"],
                document_trace=data.get("document_trace", []),
                synthesis_trace=data.get("synthesis_trace"),
                review_plan=data.get("review_plan"),
                planning_trace=data.get("planning_trace"),
            )
        except Exception as exc:
            report["error"] = f"{type(exc).__name__}: {str(exc)[:500]}"
            report["partial_state"] = data
    report.update(
        seconds=round(monotonic() - started, 3),
        model_calls=calls.models,
        mcp_tool_calls=calls.tools,
        usage=calls.usage,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=serialize), encoding="utf-8"
    )
    print("DONE", args.arm, args.case, report["seconds"], report["error"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case", required=True)
    parser.add_argument("--arm", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--mcp", required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("输出已存在；不得覆盖历史运行")
    asyncio.run(run(args))
