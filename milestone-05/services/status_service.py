def format_system_status(response: dict) -> str:
    raw_steps = response.get("trace", [])
    steps = raw_steps if isinstance(raw_steps, list) else []
    action_status = {
        step.get("action"): step.get("status")
        for step in steps
        if isinstance(step, dict)
    }
    known_failure = str(response.get("status", "")).upper() in {
        "ERROR",
        "FAILED",
        "FAILURE",
        "RATE_LIMITED",
        "BUSY",
    }
    received_answer = bool(response.get("answer"))
    llm_status = (
        "respons diterima"
        if received_answer and not known_failure
        else "gagal / belum terverifikasi"
    )

    raw_tools = response.get("mcp_tools", [])
    tools = (
        {tool for tool in raw_tools if isinstance(tool, str)}
        if isinstance(raw_tools, list)
        else set()
    )

    def tool_status(name: str, action: str) -> str:
        if name not in tools:
            return "tidak tersedia"
        return action_status.get(action, "tersedia")

    lines = [
        f"**LLM:** {llm_status}",
        f"**MCP:** {'terhubung' if response.get('mcp_connected') is True else 'tidak terhubung'}",
        f"**Katalog buku:** {tool_status('search_books', 'search_books')}",
        f"**Ketersediaan:** {tool_status('check_availability', 'check_availability')}",
        f"**RAG / ChromaDB:** {action_status.get('rag_search', 'belum digunakan')}",
    ]
    return "\n\n".join(lines)