"""Komponen tampilan (HTML) untuk panel sumber, jejak agen, dan status alat."""
from __future__ import annotations

import html
import json
from urllib.parse import urlsplit

from config import ACTION_LABEL, OK_STATUSES, STATE_TEXT, TOOLS


def esc(value, limit: int | None = None, pretty: bool = False) -> str:
    if isinstance(value, str):
        text = value
    else:
        text = json.dumps(value, ensure_ascii=False, indent=2 if pretty else None, default=str)
    if limit and len(text) > limit:
        text = text[:limit].rstrip() + " …"
    return html.escape(text)


def _safe_url(value) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parts = urlsplit(value)
    except ValueError:
        return None
    return value if parts.scheme in {"http", "https"} and parts.netloc else None


def empty_note(text: str) -> str:
    return f'<div class="mn-empty">{html.escape(text)}</div>'


def _dot(state: str) -> str:
    return f'<span class="mn-dot s-{state}" aria-hidden="true"></span>'


# ------------------------------------------------------------------ status
def new_lamp_state() -> dict:
    return {"llm": "idle", "mcp": "idle", "tools": {}, "mcp_tools": None}


def render_lamps(state: dict | None) -> str:
    state = state or new_lamp_state()
    mcp_tools = state.get("mcp_tools")
    rows = [
        ("Model Gemini", "", state.get("llm", "idle")),
        ("Server MCP", "", state.get("mcp", "idle")),
    ]
    for name, label, origin in TOOLS:
        st = state.get("tools", {}).get(name, "idle")
        if origin == "MCP" and mcp_tools is not None and name not in mcp_tools:
            st = "off"
        rows.append((label, origin, st))
    body = "".join(
        f'<div class="mn-lamp">{_dot(st)}<span class="mn-lamp-name">{html.escape(label)}'
        f'{f" <em>{origin}</em>" if origin else ""}</span>'
        f'<span class="mn-lamp-state">{STATE_TEXT.get(st, st)}</span></div>'
        for label, origin, st in rows
    )
    return f'<div class="mn-lamps" role="status" aria-live="polite">{body}</div>'


# -------------------------------------------------------------------- jejak
def render_trace(rows: list[dict] | None) -> str:
    if not rows:
        return empty_note("Jejak kerja agen akan muncul di sini: tiap alat yang dipanggil, argumennya, dan hasilnya.")
    parts = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        action = row.get("aksi") or "?"
        status = str(row.get("status") or "")
        state = "ok" if status in OK_STATUSES else "error"
        latency = row.get("latensi_ms")
        lat = f" · {latency / 1000:.1f} dtk" if isinstance(latency, (int, float)) else ""
        title = (f'{_dot(state)}Langkah {esc(str(row.get("langkah", "?")))} · '
                 f'{esc(ACTION_LABEL.get(action, action))} · {esc(status)}{lat}')
        body = ""
        if row.get("argumen"):
            body += f'<div class="mn-k">Aksi (argumen)</div><pre>{esc(row["argumen"], 800, True)}</pre>'
        if row.get("observasi"):
            body += f'<div class="mn-k">Observasi</div><pre>{esc(row["observasi"], 1800, True)}</pre>'
        bukti = row.get("bukti")
        if bukti:
            ids = ", ".join(bukti) if isinstance(bukti, list) else str(bukti)
            body += f'<div class="mn-k">ID bukti</div><div class="mn-ids">{esc(ids)}</div>'
        parts.append(f'<details class="mn-card"><summary>{title}</summary>{body or empty_note("Tanpa rincian.")}</details>')
    return "".join(parts) or empty_note("Belum ada langkah.")


# ------------------------------------------------------------------- sumber
_FIELDS = (
    ("organisasi", "Organisasi"),
    ("penulis", "Penulis"),
    ("chunk", "Potongan"),
    ("status", "Status"),
    ("sumber", "Katalog"),
    ("keterangan", "Keterangan"),
)


def render_sources(sources: list[dict] | None) -> str:
    if not sources:
        return empty_note("Belum ada sumber. Dokumen atau buku yang dipakai agen akan tampil di sini.")
    cited = sum(1 for s in sources if s.get("dipakai_dalam_jawaban") is True)
    head = f'<div class="mn-count">{cited} dirujuk jawaban dari {len(sources)} sumber ditemukan</div>'
    cards = []
    for s in sources:
        used = s.get("dipakai_dalam_jawaban")
        badge = ('<span class="mn-badge used">dirujuk jawaban</span>' if used is True
                 else '<span class="mn-badge">dibaca agen</span>' if used is False else "")
        title = str(s.get("judul") or s.get("dokumen") or s.get("jenis") or "Sumber")
        url = _safe_url(s.get("url"))
        title_html = (f'<a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{esc(title)}</a>'
                      if url else esc(title))
        meta = "".join(
            f'<div class="mn-field"><span>{label}</span>{esc(str(s[key]))}</div>'
            for key, label in _FIELDS if s.get(key) not in (None, "")
        )
        quote = s.get("kutipan")
        quote_html = f'<blockquote>{esc(quote, 700)}</blockquote>' if isinstance(quote, str) and quote.strip() else ""
        bukti = esc(str(s.get("bukti") or "?"))
        kind = esc(str(s.get("jenis") or ""))
        cards.append(
            f'<details class="mn-card{" used" if used is True else ""}"{" open" if used is True else ""}>'
            f'<summary><b>[{bukti}]</b> {title_html} {badge}</summary>'
            f'<div class="mn-kind">{kind}</div>{meta}{quote_html}</details>'
        )
    return head + "".join(cards)
