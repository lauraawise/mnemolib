import argparse
import asyncio
import json
from pathlib import Path
from agent_core import Agent

async def run(query, smoke=False):
    from dotenv import load_dotenv
    from fastmcp import Client
    from fastmcp.client.transports import StdioTransport
    import sys
    base = Path(__file__).resolve().parent
    load_dotenv(base / ".env")
    transport = StdioTransport(command=sys.executable, args=[str(base / "mcp_server.py")])
    async with Client(transport) as mcp:
        discovered = {t.name for t in await mcp.list_tools()}
        if smoke:
            print("MCP tools:", sorted(discovered))
            result = await mcp.call_tool("search_books", {"query":query,"limit":2})
            print(result.data)
            return
        from llm_client import Gemini
        from rag_engine import rag_search
        from symbolic import plan_search
        async def tools(name,args):
            if name == "rag_search":
                return await asyncio.to_thread(rag_search, **args)
            if name == "plan_search":
                return await asyncio.to_thread(plan_search,args)
            if name not in discovered:
                raise ValueError("Tool tidak tersedia")
            result = await mcp.call_tool(name,args)
            data = result.data
            if not isinstance(data,dict):
                raise ValueError("MCP result bukan object")
            return data
        llm = Gemini()
        response = await Agent(llm,tools).run(query)
        response["requested_model"] = llm.model
        response["reported_model"] = llm.reported_model
        print("Model:", llm.model, "| API reported:", llm.reported_model or "Tidak tersedia")
        print(response["answer"])
        print("Status:", response["status"], "| Latensi:", response["latency_ms"],"ms")
        # Logs can contain user queries and document excerpts; store only locally.
        logs = base / "logs"
        logs.mkdir(exist_ok=True)
        with (logs/"agent_trace.jsonl").open("a",encoding="utf-8") as f:
            f.write(json.dumps({"query":query,**response},ensure_ascii=False)+"\n")
        print("Trace: logs/agent_trace.jsonl")

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("query")
    p.add_argument("--mcp-only",action="store_true")
    args = p.parse_args()
    try:
        asyncio.run(run(args.query,args.mcp_only))
    except Exception as exc:
        print(f"Gagal menjalankan: {type(exc).__name__}. Periksa dependency, konfigurasi dan koneksi.")
        raise SystemExit(1)
