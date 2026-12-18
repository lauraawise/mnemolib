"""Opt-in live integration smoke test (uses real Gemini API, Open Library MCP, and ChromaDB).

Run explicitly:
    python milestone-05/tests/live_smoke_test.py
"""
from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

M5_DIR = Path(__file__).resolve().parents[1]
if str(M5_DIR) not in sys.path:
    sys.path.insert(0, str(M5_DIR))

from backend import create_session_state, stream_backend, warmup_backend


async def _run_stream_case(label: str, query: str, session: dict) -> dict:
    deltas = []
    trace_steps = []
    final_resp = {}
    t0 = time.perf_counter()
    async for ev in stream_backend(query, session=session):
        etype = ev.get("type")
        if etype == "trace_step":
            trace_steps.append(
                {
                    "step": ev["step"].get("step"),
                    "action": ev["step"].get("action"),
                    "status": ev["step"].get("status"),
                    "latency_ms": ev["step"].get("latency_ms"),
                }
            )
        elif etype == "delta":
            deltas.append(ev.get("delta", ""))
        elif etype == "final":
            final_resp = ev.get("response", {})

    return {
        "label": label,
        "query": query,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000, 2),
        "status": final_resp.get("status"),
        "latency_ms": final_resp.get("latency_ms"),
        "mcp_connected": final_resp.get("mcp_connected"),
        "mcp_tools": final_resp.get("mcp_tools"),
        "requested_model": final_resp.get("requested_model"),
        "reported_model": final_resp.get("reported_model"),
        "delta_count": len(deltas),
        "trace_steps": trace_steps,
        "sources": [
            {
                "bukti": s.get("bukti"),
                "jenis": s.get("jenis"),
                "dokumen_or_judul": s.get("dokumen") or s.get("judul"),
                "chunk": s.get("chunk"),
                "dipakai": s.get("dipakai_dalam_jawaban"),
            }
            for s in final_resp.get("sources", [])
        ],
        "answer_preview": (final_resp.get("answer") or "")[:300],
    }


async def main() -> int:
    warmup = await warmup_backend()
    s1 = create_session_state()
    s2 = create_session_state()

    cases = [
        await _run_stream_case(
            "book_search_turn1",
            "Carikan dua buku tentang machine learning beserta nama penulisnya.",
            s1,
        ),
        await _run_stream_case(
            "follow_up_author_turn2",
            "Siapa penulis buku pertama?",
            s1,
        ),
        await _run_stream_case(
            "follow_up_availability_turn3",
            "Apakah buku itu tersedia di perpustakaan kampus?",
            s1,
        ),
        await _run_stream_case(
            "rag_sop_isolated_session2",
            "Bagaimana prosedur peminjaman buku berdasarkan SOP yang tersedia?",
            s2,
        ),
    ]

    report = {"warmup": warmup, "cases": cases}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    failed = [c for c in cases if c["status"] != "OK"]
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
