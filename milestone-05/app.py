"""MnemoLib Milestone 5 - dashboard web Gradio.

Jalankan dari folder milestone-05:
    python app.py
"""
from __future__ import annotations

import asyncio

import gradio as gr

from backend import create_session_state, reset_session_state, stream_backend, warmup_backend
from config import (DEFAULT_TITLE, MAX_INPUT_CHARS, OK_STATUSES, PENDING_PREFIX,
                    SERVER_NAME, SERVER_PORT, TOOLS)
from ui.components import render_lamps, render_sources, render_trace, new_lamp_state
from ui.layout import CSS_PATH, THEME, build_demo
from utils import session as sess

NO_CHANGE = None  # nilai None pada pack() berarti "jangan ubah komponen ini"


def pack(history=None, msg=None, session=None, store=None, radio=None,
         sources=None, trace=None, lamps=None, sysmd=None, meta=None):
    values = (history, msg, session, store, radio, sources, trace, lamps, sysmd, meta)
    return tuple(gr.update() if v is None else v for v in values)


def _bot(text: str) -> dict:
    return {"role": "assistant", "content": text}


def _radio(store: dict):
    return gr.update(choices=sess.conv_choices(store), value=store.get("current"))


def _tool_state(status) -> str:
    return "ok" if status in OK_STATUSES else "error"


def _final_lamps(resp: dict, rows: list[dict]) -> dict:
    lamp = new_lamp_state()
    lamp["llm"] = "ok" if resp.get("status") in {"OK", "REFUSED", "CUTOFF"} else "error"
    lamp["mcp"] = "ok" if resp.get("mcp_connected") else "error"
    lamp["mcp_tools"] = set(resp.get("mcp_tools") or [])
    for row in rows:
        if isinstance(row, dict) and row.get("aksi") in {t[0] for t in TOOLS}:
            lamp["tools"][row["aksi"]] = _tool_state(row.get("status"))
    return lamp


def _meta_line(resp: dict) -> str:
    seconds = (resp.get("latency_ms") or 0) / 1000
    model = resp.get("reported_model") or resp.get("requested_model") or "-"
    return f"Status agen: **{resp.get('status', '?')}** · {seconds:.1f} detik · model {model}"


# ----------------------------------------------------------------- handlers
async def respond(message, history, session, store):
    message = (message or "").strip()
    if not message:
        yield pack()
        return
    if len(message) > MAX_INPUT_CHARS:
        yield pack(meta=f"⚠️ Pertanyaan terlalu panjang. Batas {MAX_INPUT_CHARS} karakter.")
        return

    history = sess.clean_messages(history)
    store = store or sess.new_store()
    session = session or create_session_state()
    cid = store.get("current")
    if not cid or cid not in store["convs"]:
        cid = sess.new_conversation(store, session)
    conv = store["convs"][cid]
    if conv["title"] == DEFAULT_TITLE:
        conv["title"] = sess.make_title(message)

    history += [{"role": "user", "content": message}, _bot(f"{PENDING_PREFIX} Memproses pertanyaan…")]
    lamp = new_lamp_state()
    rows: list[dict] = []
    sysmd = ""
    yield pack(history, "", session, store, _radio(store), render_sources(None),
               render_trace(None), render_lamps(lamp), "", "Agen sedang bekerja…")

    final = None
    try:
        async for ev in stream_backend(message, session=session):
            kind = ev.get("type")
            if kind == "status":
                stage, action = ev.get("stage"), ev.get("action")
                if stage == "connecting_mcp":
                    lamp["mcp"] = "running"
                elif stage == "thinking":
                    lamp["llm"] = "running"
                elif stage == "tool_start" and action:
                    lamp["llm"] = "idle"
                    lamp["tools"][action] = "running"
                history[-1] = _bot(f"{PENDING_PREFIX} {ev.get('message') or 'Memproses…'}")
                yield pack(history=history, lamps=render_lamps(lamp))
            elif kind == "trace_step":
                row = ev.get("step_summary") or {}
                rows.append(row)
                if row.get("aksi"):
                    lamp["tools"][row["aksi"]] = _tool_state(row.get("status"))
                lamp["mcp"] = "ok" if lamp["mcp"] == "running" else lamp["mcp"]
                sysmd = ev.get("system_status") or sysmd
                yield pack(trace=render_trace(rows), lamps=render_lamps(lamp), sysmd=sysmd)
            elif kind == "delta":
                history[-1] = _bot(ev.get("text") or "")
                yield pack(history=history)
            elif kind == "rollback":
                history[-1] = _bot(f"{PENDING_PREFIX} Memverifikasi ulang bukti…")
                yield pack(history=history)
            elif kind == "final":
                final = ev.get("response") or {}
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # UI tidak boleh crash karena error backend
        history[-1] = _bot("⚠️ Terjadi kesalahan sistem "
                           f"({type(exc).__name__}). Coba kirim ulang pertanyaan beberapa saat lagi.")
        lamp["llm"] = "error"
        conv.update(messages=history, session=session)
        yield pack(history, None, session, store, _radio(store), lamps=render_lamps(lamp),
                   meta="Terjadi kesalahan. Percakapan tetap tersimpan.")
        return

    if final is None:
        history[-1] = _bot("⚠️ Respons tidak lengkap. Coba kirim ulang pertanyaan.")
        conv.update(messages=history, session=session)
        yield pack(history, None, session, store, _radio(store), meta="Respons tidak lengkap.")
        return

    answer = final.get("answer") or "Agen tidak menghasilkan jawaban."
    history[-1] = _bot(answer)
    trace_rows = final.get("trace_summary") or rows
    lamp = _final_lamps(final, trace_rows)
    meta = _meta_line(final)
    conv.update(messages=history, session=session, sources=final.get("sources") or [],
                trace=trace_rows, sysmd=final.get("system_status") or sysmd, meta=meta, lamps=lamp)
    yield pack(history, None, session, store, _radio(store), render_sources(conv["sources"]),
               render_trace(trace_rows), render_lamps(lamp), conv["sysmd"], meta)


def _blank_ui(store, session, meta="Siap digunakan."):
    return pack([], "", session, store, _radio(store), render_sources(None),
                render_trace(None), render_lamps(None), "", meta)


def new_chat(history, session, store):
    store = store or sess.new_store()
    sess.save_current(store, history, session)
    store["current"] = None
    return _blank_ui(store, create_session_state())


def reset_chat(session, store):
    store = store or sess.new_store()
    sess.delete_current(store)
    return _blank_ui(store, reset_session_state(session), "Percakapan direset.")


def switch_chat(cid, history, session, store):
    store = store or sess.new_store()
    if not cid or cid not in store["convs"] or cid == store.get("current"):
        return pack()
    sess.save_current(store, history, session)
    store["current"] = cid
    conv = store["convs"][cid]
    return pack(conv["messages"], "", conv["session"] or create_session_state(), store,
                _radio(store), render_sources(conv["sources"]), render_trace(conv["trace"]),
                render_lamps(conv["lamps"]), conv["sysmd"], conv["meta"] or "Siap digunakan.")


async def warm():
    try:
        info = await warmup_backend()
    except Exception:
        return "⚠️ Model pencarian belum termuat. Pertanyaan pertama bisa lebih lambat."
    if info.get("ready"):
        return "Siap digunakan."
    return "⚠️ Pencarian dokumen belum siap. Pencarian buku tetap bisa dipakai."


class Handlers:
    create_session_state = staticmethod(create_session_state)
    new_store = staticmethod(sess.new_store)
    respond = staticmethod(respond)
    new_chat = staticmethod(new_chat)
    reset_chat = staticmethod(reset_chat)
    switch_chat = staticmethod(switch_chat)
    warm = staticmethod(warm)


demo = build_demo(Handlers)

if __name__ == "__main__":
    demo.queue().launch(server_name=SERVER_NAME, server_port=SERVER_PORT,
                        theme=THEME, css_paths=[CSS_PATH])
