"""Async bridge, RAG warmup, streaming, and isolated session orchestration for MnemoLib M5."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import threading
import time
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, AsyncIterator, Callable

M5 = Path(__file__).resolve().parent
M4 = M5.parent / "milestone-04"
M3 = M5.parent / "milestone-03"
for _p in (M5, M4):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from services.source_service import collect_sources, summarize_trace
from services.status_service import format_system_status
from session_manager import (
    RequestHandle,
    SessionManager,
    create_session_state,
    get_session_manager,
    reset_session_state,
)
from streaming import (
    M5Gemini,
    MemoryAwareLLM,
    SessionResetCancelled,
    StreamingAgent,
    await_with_cancel,
)
from utils.formatter import format_sources_markdown

MAX_QUERY_LENGTH = 2000  # Existing M4 input guardrail.
DEFAULT_TIMEOUT = 180.0  # Overall deadline for a web request.

_RAG_LOCK = threading.RLock()
_RAG_STATE: dict[str, Any] = {
    "preloaded": False,
    "ready": False,
    "preload_ms": None,
    "error_type": None,
}
_RAG_ASYNC_LOCK: asyncio.Lock | None = None


@dataclass
class Runtime:
    llm: Any
    mcp: Any
    agent_factory: Callable
    rag_search: Callable
    plan_search: Callable


def _has_local_embedding_cache() -> bool:
    """Return True if the M3 embedding model snapshot exists in local HuggingFace cache."""
    hf_hub_cache = os.getenv("HF_HUB_CACHE")
    if hf_hub_cache:
        hub_dir = Path(hf_hub_cache)
    else:
        hf_home = Path(os.getenv("HF_HOME") or (Path.home() / ".cache" / "huggingface"))
        hub_dir = hf_home / "hub"
    snapshots_dir = (
        hub_dir / "models--sentence-transformers--paraphrase-multilingual-MiniLM-L12-v2" / "snapshots"
    )
    try:
        return snapshots_dir.is_dir() and any(snapshots_dir.iterdir())
    except OSError:
        return False


def _ensure_offline_env_if_cached() -> None:
    if "HF_HUB_OFFLINE" not in os.environ and _has_local_embedding_cache():
        os.environ["HF_HUB_OFFLINE"] = "1"


def preload_rag_sync(*, force: bool = False) -> dict[str, Any]:
    """Load the M3 embedding model and ChromaDB collection once in a thread-safe manner."""
    with _RAG_LOCK:
        if _RAG_STATE["preloaded"] and not force:
            return dict(_RAG_STATE)
        start = time.perf_counter()
        try:
            _ensure_offline_env_if_cached()
            if str(M3) not in sys.path:
                sys.path.insert(0, str(M3))
            from src.embedding import get_model
            from src.vector_store import get_collection

            model = get_model()
            collection = get_collection()
            _ = collection.count()
            # Run a tiny warmup encode so tokenizer/PyTorch buffers initialize outside tool timeout.
            model.encode(["warmup"], convert_to_numpy=True, normalize_embeddings=True)
            _RAG_STATE.update(
                preloaded=True,
                ready=True,
                preload_ms=round((time.perf_counter() - start) * 1000, 2),
                error_type=None,
            )
        except Exception as exc:
            _RAG_STATE.update(
                preloaded=True,
                ready=False,
                preload_ms=round((time.perf_counter() - start) * 1000, 2),
                error_type=type(exc).__name__,
            )
        return dict(_RAG_STATE)


async def ensure_rag_preloaded(*, force: bool = False) -> dict[str, Any]:
    """Asynchronously ensure M3 RAG model and vector store are warmed up once."""
    if _RAG_STATE["preloaded"] and not force:
        return dict(_RAG_STATE)
    global _RAG_ASYNC_LOCK
    if _RAG_ASYNC_LOCK is None:
        _RAG_ASYNC_LOCK = asyncio.Lock()
    async with _RAG_ASYNC_LOCK:
        if _RAG_STATE["preloaded"] and not force:
            return dict(_RAG_STATE)
        return await asyncio.to_thread(preload_rag_sync, force=force)


async def warmup_backend() -> dict[str, Any]:
    """Public startup hook for Gradio/CLI to preload RAG before serving user requests."""
    return await ensure_rag_preloaded()


def safe_rag_search(**kwargs: Any) -> dict[str, Any]:
    """Thread-safe wrapper around M4/M3 rag_search protecting PyTorch and ChromaDB."""
    if str(M4) not in sys.path:
        sys.path.insert(0, str(M4))
    with _RAG_LOCK:
        _ensure_offline_env_if_cached()
        from rag_engine import rag_search

        try:
            return rag_search(**kwargs)
        except Exception as exc:
            return {
                "status": "ERROR",
                "message": "Layanan RAG tidak dapat diakses saat ini.",
                "error_type": type(exc).__name__,
                "sources": [],
            }


def get_rag_warmup_status() -> dict[str, Any]:
    """Return current RAG preload diagnostics without exposing sensitive details."""
    with _RAG_LOCK:
        return dict(_RAG_STATE)


@asynccontextmanager
async def open_runtime():
    """Open a request-scoped MCP connection and Gemini client; close both on exit."""
    if str(M4) not in sys.path:
        sys.path.insert(0, str(M4))
    from dotenv import load_dotenv
    from fastmcp import Client
    from fastmcp.client.transports import StdioTransport
    from agent_core import Agent
    from symbolic import plan_search

    # Preload RAG outside the 30s per-tool timeout so cold start never trips Agent.run.
    await ensure_rag_preloaded()

    load_dotenv(M4 / ".env")
    transport = StdioTransport(command=sys.executable, args=[str(M4 / "mcp_server.py")])
    async with AsyncExitStack() as stack:
        mcp = await stack.enter_async_context(Client(transport))
        llm = M5Gemini()
        stack.callback(llm.client.close)
        stack.push_async_callback(llm.client.aio.aclose)
        yield Runtime(llm, mcp, Agent, safe_rag_search, plan_search)


def _enrich_response(
    response: dict[str, Any],
    meta: dict[str, Any],
    *,
    session_id: str | None = None,
    elapsed_ms: float,
) -> dict[str, Any]:
    """Combine M4 response, runtime metadata, and Desnita's grounding/status services."""
    merged = {
        **response,
        **meta,
        "latency_ms": elapsed_ms,
        "session_id": session_id,
    }
    sources = collect_sources(merged)
    merged["sources"] = sources
    merged["sources_markdown"] = format_sources_markdown(sources)
    merged["trace_summary"] = summarize_trace(merged)
    merged["system_status"] = format_system_status(merged)
    return merged


def _build_failure_response(
    message: str,
    status: str,
    meta: dict[str, Any],
    *,
    start: float,
    session_id: str | None = None,
    error_type: str | None = None,
) -> dict[str, Any]:
    trace = (
        []
        if error_type is None
        else [{"step": 1, "action": "backend", "status": status, "error_type": error_type}]
    )
    return _enrich_response(
        {"answer": message, "status": status, "trace": trace},
        meta,
        session_id=session_id,
        elapsed_ms=round((time.perf_counter() - start) * 1000, 2),
    )


def _make_tools_dispatcher(runtime: Runtime, discovered: set[str]):
    async def tools(name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "rag_search":
            return await asyncio.to_thread(runtime.rag_search, **args)
        if name == "plan_search":
            return await asyncio.to_thread(runtime.plan_search, args)
        if name not in discovered:
            raise ValueError("Tool tidak tersedia")
        result = await runtime.mcp.call_tool(name, args)
        if not isinstance(result.data, dict):
            raise ValueError("MCP result bukan object")
        return result.data

    return tools


async def run_backend(
    query: str,
    *,
    runtime_factory=open_runtime,
    timeout_seconds: float = DEFAULT_TIMEOUT,
    session: str | dict[str, Any] | None = None,
    session_manager: SessionManager | None = None,
) -> dict[str, Any]:
    """Return the M5 response dict (non-streaming), optionally isolated per session."""
    start = time.perf_counter()
    meta: dict[str, Any] = {
        "mcp_connected": False,
        "mcp_tools": [],
        "requested_model": None,
        "reported_model": None,
    }

    mgr = session_manager or (get_session_manager() if session is not None else None)
    handle: RequestHandle | None = mgr.begin_request(session) if mgr is not None else None
    session_id = handle.session_id if handle is not None else None

    try:
        if not isinstance(query, str) or not query.strip() or len(query.strip()) > MAX_QUERY_LENGTH:
            return _build_failure_response(
                "Masukkan pertanyaan perpustakaan yang valid (maksimal 2000 karakter).",
                "REFUSED",
                meta,
                start=start,
                session_id=session_id,
            )
        cleaned_query = query.strip()

        async def _execute() -> dict[str, Any]:
            async with runtime_factory() as runtime:
                meta["requested_model"] = getattr(runtime.llm, "model", None)
                discovered = {
                    tool.name
                    for tool in await await_with_cancel(
                        runtime.mcp.list_tools(),
                        handle.cancel_event if handle else None,
                    )
                }
                meta.update(mcp_connected=True, mcp_tools=sorted(discovered))
                tools = _make_tools_dispatcher(runtime, discovered)
                history = handle.context if handle is not None else None
                llm = (
                    MemoryAwareLLM(runtime.llm, history)
                    if history
                    else runtime.llm
                )
                response = await await_with_cancel(
                    runtime.agent_factory(llm, tools).run(cleaned_query),
                    handle.cancel_event if handle else None,
                )
                if (
                    not isinstance(response, dict)
                    or not isinstance(response.get("answer"), str)
                    or not isinstance(response.get("status"), str)
                    or not isinstance(response.get("trace"), list)
                ):
                    raise ValueError("Format respons agent tidak valid")
                meta["reported_model"] = getattr(runtime.llm, "reported_model", None)
                return _enrich_response(
                    response,
                    meta,
                    session_id=session_id,
                    elapsed_ms=round((time.perf_counter() - start) * 1000, 2),
                )

        async with asyncio.timeout(timeout_seconds):
            full_response = await _execute()

        if mgr is not None and handle is not None:
            mgr.commit_turn(handle, cleaned_query, full_response)
        return full_response
    except asyncio.CancelledError:
        raise  # Let the UI cancel a request; do not turn cancellation into success.
    except SessionResetCancelled:
        return _build_failure_response(
            "Permintaan dibatalkan karena sesi direset.",
            "CANCELLED",
            meta,
            start=start,
            session_id=session_id,
            error_type="CancelledError",
        )
    except TimeoutError:
        return _build_failure_response(
            "Waktu pemrosesan backend habis. Coba lagi dengan pertanyaan lebih ringkas.",
            "ERROR",
            meta,
            start=start,
            session_id=session_id,
            error_type="TimeoutError",
        )
    except Exception as exc:
        # Do not expose raw exception strings, keys, stack traces or file paths to UI.
        return _build_failure_response(
            "Backend tidak dapat menyelesaikan permintaan. Periksa konfigurasi dan koneksi.",
            "ERROR",
            meta,
            start=start,
            session_id=session_id,
            error_type=type(exc).__name__,
        )
    finally:
        if mgr is not None and handle is not None:
            mgr.end_request(handle)


async def stream_backend(
    query: str,
    *,
    runtime_factory=open_runtime,
    timeout_seconds: float = DEFAULT_TIMEOUT,
    session: str | dict[str, Any] | None = None,
    session_manager: SessionManager | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Async generator yielding live status, trace_step, grounded delta, and final events."""
    start = time.perf_counter()
    meta: dict[str, Any] = {
        "mcp_connected": False,
        "mcp_tools": [],
        "requested_model": None,
        "reported_model": None,
    }

    mgr = session_manager or (get_session_manager() if session is not None else None)
    handle: RequestHandle | None = mgr.begin_request(session) if mgr is not None else None
    session_id = handle.session_id if handle is not None else None

    def elapsed_ms() -> float:
        return round((time.perf_counter() - start) * 1000, 2)

    try:
        if not isinstance(query, str) or not query.strip() or len(query.strip()) > MAX_QUERY_LENGTH:
            yield {
                "type": "final",
                "session_id": session_id,
                "response": _build_failure_response(
                    "Masukkan pertanyaan perpustakaan yang valid (maksimal 2000 karakter).",
                    "REFUSED",
                    meta,
                    start=start,
                    session_id=session_id,
                ),
            }
            return

        cleaned_query = query.strip()
        yield {
            "type": "status",
            "session_id": session_id,
            "stage": "connecting_mcp",
            "step": None,
            "message": "Menghubungkan layanan MCP dan model...",
            "latency_ms": elapsed_ms(),
        }

        async with asyncio.timeout(timeout_seconds):
            async with runtime_factory() as runtime:
                meta["requested_model"] = getattr(runtime.llm, "model", None)
                discovered = {
                    tool.name
                    for tool in await await_with_cancel(
                        runtime.mcp.list_tools(),
                        handle.cancel_event if handle else None,
                    )
                }
                meta.update(mcp_connected=True, mcp_tools=sorted(discovered))
                tools = _make_tools_dispatcher(runtime, discovered)
                history = handle.context if handle is not None else None
                cancel_event = handle.cancel_event if handle is not None else None

                agent = StreamingAgent(runtime.llm, tools)
                partial_trace: list[dict[str, Any]] = []
                final_agent_response: dict[str, Any] | None = None

                async for event in agent.stream(
                    cleaned_query,
                    history=history,
                    cancel_event=cancel_event,
                ):
                    etype = event.get("type")
                    if etype == "status":
                        yield {**event, "session_id": session_id, "latency_ms": elapsed_ms()}
                    elif etype == "trace_step":
                        step_obj = event["step"]
                        partial_trace.append(step_obj)
                        partial_state = {
                            "answer": "",
                            "status": "RUNNING",
                            "trace": partial_trace,
                            **meta,
                        }
                        yield {
                            "type": "trace_step",
                            "session_id": session_id,
                            "step": step_obj,
                            "step_summary": summarize_trace({"trace": [step_obj]})[0],
                            "system_status": format_system_status(partial_state),
                            "latency_ms": elapsed_ms(),
                        }
                    elif etype in {"delta", "rollback"}:
                        yield {**event, "session_id": session_id}
                    elif etype == "result":
                        final_agent_response = event["response"]

                if (
                    not isinstance(final_agent_response, dict)
                    or not isinstance(final_agent_response.get("answer"), str)
                    or not isinstance(final_agent_response.get("status"), str)
                    or not isinstance(final_agent_response.get("trace"), list)
                ):
                    raise ValueError("Format respons agent tidak valid")

                meta["reported_model"] = getattr(runtime.llm, "reported_model", None)
                full_response = _enrich_response(
                    final_agent_response,
                    meta,
                    session_id=session_id,
                    elapsed_ms=elapsed_ms(),
                )
                if mgr is not None and handle is not None:
                    mgr.commit_turn(handle, cleaned_query, full_response)
                yield {
                    "type": "final",
                    "session_id": session_id,
                    "response": full_response,
                }
    except asyncio.CancelledError:
        raise
    except SessionResetCancelled:
        yield {
            "type": "final",
            "session_id": session_id,
            "response": _build_failure_response(
                "Permintaan dibatalkan karena sesi direset.",
                "CANCELLED",
                meta,
                start=start,
                session_id=session_id,
                error_type="CancelledError",
            ),
        }
    except TimeoutError:
        yield {
            "type": "final",
            "session_id": session_id,
            "response": _build_failure_response(
                "Waktu pemrosesan backend habis. Coba lagi dengan pertanyaan lebih ringkas.",
                "ERROR",
                meta,
                start=start,
                session_id=session_id,
                error_type="TimeoutError",
            ),
        }
    except Exception as exc:
        yield {
            "type": "final",
            "session_id": session_id,
            "response": _build_failure_response(
                "Backend tidak dapat menyelesaikan permintaan. Periksa konfigurasi dan koneksi.",
                "ERROR",
                meta,
                start=start,
                session_id=session_id,
                error_type=type(exc).__name__,
            ),
        }
    finally:
        if mgr is not None and handle is not None:
            mgr.end_request(handle)


__all__ = [
    "DEFAULT_TIMEOUT",
    "MAX_QUERY_LENGTH",
    "Runtime",
    "create_session_state",
    "ensure_rag_preloaded",
    "get_rag_warmup_status",
    "get_session_manager",
    "open_runtime",
    "preload_rag_sync",
    "reset_session_state",
    "run_backend",
    "safe_rag_search",
    "stream_backend",
    "warmup_backend",
]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="MnemoLib M5 backend smoke test")
    parser.add_argument("query")
    parser.add_argument("--stream", action="store_true", help="Run using stream_backend")
    args = parser.parse_args()

    async def _cli() -> dict[str, Any]:
        if args.stream:
            final_resp: dict[str, Any] = {}
            async for ev in stream_backend(args.query):
                if ev["type"] == "delta":
                    print(ev["delta"], end="", flush=True)
                elif ev["type"] == "final":
                    print()
                    final_resp = ev["response"]
            return final_resp
        return await run_backend(args.query)

    result = asyncio.run(_cli())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["status"] in {"ERROR", "RATE_LIMITED", "BUSY"}:
        raise SystemExit(1)
