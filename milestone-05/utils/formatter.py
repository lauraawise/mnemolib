import re
from urllib.parse import quote, urlsplit


def format_sources_markdown(sources: list[dict]) -> str:
    if not sources:
        return "Belum ada sumber yang digunakan untuk jawaban ini."

    sections = []
    for source in sources:
        evidence_id = source.get("bukti")
        title = _escape_markdown(
            str(
                source.get("judul")
                or source.get("dokumen")
                or source.get("jenis", "Sumber")
            )
        )
        url = _safe_http_url(source.get("url"))
        safe_evidence_id = _escape_markdown(
            evidence_id if isinstance(evidence_id, str) else None
        )
        heading = f"**[{safe_evidence_id}]**" if safe_evidence_id else "**Sumber**"
        if url:
            heading += f" — [{title}]({url})"
        else:
            heading += f" — {title}"

        details = []
        for key, label in (
            ("organisasi", "Organisasi"),
            ("penulis", "Penulis"),
            ("chunk", "Potongan"),
            ("dipakai_dalam_jawaban", "Dirujuk jawaban"),
            ("status", "Status ketersediaan"),
            ("sumber", "Katalog"),
            ("keterangan", "Keterangan"),
        ):
            value = source.get(key)
            if value is not None:
                details.append(f"- **{label}:** {_escape_markdown(str(value))}")

        excerpt = source.get("kutipan")
        if isinstance(excerpt, str) and excerpt.strip():
            details.extend(
                f"> {_escape_markdown(line)}"
                for line in excerpt.strip().splitlines()
            )

        sections.append("\n".join([heading, *details]))

    return "\n\n".join(sections)


def _safe_http_url(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = urlsplit(value)
    except ValueError:
        return None
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    return quote(value, safe=":/?&=#%+;,@")


def _escape_markdown(value: str | None) -> str:
    if value is None:
        return ""
    return re.sub(r"([\\`*_{}\[\]()#+|<>!])", r"\\\1", value)