def collect_sources(response: dict) -> list[dict]:
    sources = []
    seen = set()
    final_evidence = None

    trace = response.get("trace", [])
    for step in trace:
        if isinstance(step, dict) and step.get("action") == "final":
            used = step.get("evidence", [])
            if isinstance(used, list):
                final_evidence = {item for item in used if isinstance(item, str)}

    for step in trace:
        if not isinstance(step, dict):
            continue

        result = step.get("observation", {})
        if not isinstance(result, dict):
            continue

        action = step.get("action")
        evidence_ids = step.get("evidence_ids", [])
        if not isinstance(evidence_ids, list):
            evidence_ids = []

        if action == "rag_search":
            evidence_index = 0
            for source in result.get("sources", []):
                if not isinstance(source, dict):
                    continue
                if evidence_index >= len(evidence_ids):
                    break
                evidence_id = evidence_ids[evidence_index]
                evidence_index += 1
                if not isinstance(evidence_id, str) or not evidence_id:
                    continue
                item = {
                    "jenis": "Dokumen SOP",
                    "bukti": evidence_id,
                    "organisasi": source.get("organization"),
                    "dokumen": source.get("source"),
                    "chunk": source.get("chunk_index"),
                    "kutipan": str(source.get("text", ""))[:600],
                    "dipakai_dalam_jawaban": (
                        evidence_id in final_evidence
                        if final_evidence is not None
                        else None
                    ),
                }
                key = (item["jenis"], item["bukti"], item["dokumen"], item["chunk"])
                if key not in seen:
                    seen.add(key)
                    sources.append(item)

        elif action == "search_books":
            evidence_index = 0
            for book in result.get("books", []):
                if not isinstance(book, dict):
                    continue
                if evidence_index >= len(evidence_ids):
                    break
                evidence_id = evidence_ids[evidence_index]
                evidence_index += 1
                if not isinstance(evidence_id, str) or not evidence_id:
                    continue
                item = {
                    "jenis": "Katalog buku",
                    "bukti": evidence_id,
                    "judul": book.get("title"),
                    "penulis": _book_authors(book),
                    "sumber": result.get("source"),
                    "dipakai_dalam_jawaban": (
                        evidence_id in final_evidence
                        if final_evidence is not None
                        else None
                    ),
                }
                if book.get("url"):
                    item["url"] = book["url"]
                key = (item["jenis"], item["bukti"], item["judul"], item["penulis"])
                if key not in seen:
                    seen.add(key)
                    sources.append(item)

        elif action == "check_availability" and evidence_ids:
            sources.append(
                {
                    "jenis": "Status ketersediaan",
                    "bukti": evidence_ids[0],
                    "status": result.get("status"),
                    "sumber": result.get("source"),
                    "keterangan": result.get("message"),
                    "dipakai_dalam_jawaban": (
                        evidence_ids[0] in final_evidence
                        if final_evidence is not None
                        else None
                    ),
                }
            )

    return sources


def summarize_trace(response: dict) -> list[dict]:
    summaries = []
    for step in response.get("trace", []):
        if not isinstance(step, dict):
            continue
        summaries.append(
            {
                "langkah": step.get("step"),
                "aksi": step.get("action"),
                "status": step.get("status"),
                "argumen": step.get("arguments"),
                "bukti": step.get("evidence_ids", step.get("evidence", [])),
                "observasi": _summarize_observation(
                    step.get("action"),
                    step.get("observation", {}),
                ),
                "latensi_ms": step.get("latency_ms"),
            }
        )
    return summaries


def _summarize_observation(action: str, observation: object) -> dict:
    if not isinstance(observation, dict):
        return {}

    summary = {
        key: observation[key]
        for key in ("status", "message", "source")
        if key in observation
    }

    if action == "rag_search":
        summary["sources"] = [
            {
                "document": source.get("source"),
                "chunk": source.get("chunk_index"),
                "organization": source.get("organization"),
                "excerpt": str(source.get("text", ""))[:600],
            }
            for source in observation.get("sources", [])
            if isinstance(source, dict)
        ]
    elif action == "search_books":
        summary["books"] = [
            {
                "title": book.get("title"),
                "author": _book_authors(book),
            }
            for book in observation.get("books", [])
            if isinstance(book, dict)
        ]
    elif action == "check_availability":
        for key in ("status", "available", "quantity", "shelf", "message"):
            if key in observation:
                summary[key] = observation[key]
    elif action == "plan_search":
        for key in ("active_modules", "ucs_status", "ucs_constrained", "ucs_baseline"):
            if key in observation:
                summary[key] = observation[key]

    return summary


def _book_authors(book: dict) -> str | None:
    authors = book.get("author") or book.get("authors")
    if isinstance(authors, list):
        names = [name for name in authors if isinstance(name, str)]
        return ", ".join(names) or None
    return authors if isinstance(authors, str) else None