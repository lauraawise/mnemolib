"""Penyimpanan riwayat percakapan di sisi UI (sidebar).

Setiap percakapan memiliki session backend sendiri, sehingga konteks multi-turn
tetap utuh saat pengguna berpindah antar percakapan.
"""
from __future__ import annotations

import uuid
from typing import Any

from config import DEFAULT_TITLE, MAX_CONVERSATIONS, PENDING_PREFIX

TITLE_MAX = 38
INTERRUPTED = "_Dihentikan sebelum selesai._"


def new_store() -> dict[str, Any]:
    return {"order": [], "convs": {}, "current": None}


def new_conversation(store: dict, session: dict | None) -> str:
    cid = uuid.uuid4().hex[:8]
    store["convs"][cid] = {
        "title": DEFAULT_TITLE,
        "messages": [],
        "session": session,
        "sources": [],
        "trace": [],
        "sysmd": "",
        "meta": "",
        "lamps": None,
    }
    store["order"].insert(0, cid)
    store["current"] = cid
    while len(store["order"]) > MAX_CONVERSATIONS:
        store["convs"].pop(store["order"].pop(), None)
    return cid


def make_title(text: str) -> str:
    one_line = " ".join((text or "").split())
    if len(one_line) <= TITLE_MAX:
        return one_line or DEFAULT_TITLE
    return one_line[: TITLE_MAX - 1].rstrip() + "…"


def clean_messages(messages: list[dict] | None) -> list[dict]:
    """Ganti balasan yang masih 'berjalan' (mis. karena dihentikan) dengan catatan."""
    out = []
    for m in messages or []:
        m = dict(m)
        content = m.get("content")
        if m.get("role") == "assistant" and isinstance(content, str) and content.startswith(PENDING_PREFIX):
            m["content"] = INTERRUPTED
        out.append(m)
    return out


def save_current(store: dict, messages: list[dict] | None, session: dict | None) -> None:
    """Simpan isi chat yang sedang tampil ke percakapan aktif (jika ada)."""
    cid = store.get("current")
    if cid and cid in store["convs"]:
        conv = store["convs"][cid]
        conv["messages"] = clean_messages(messages)
        conv["session"] = session


def conv_choices(store: dict) -> list[tuple[str, str]]:
    return [(store["convs"][cid]["title"], cid) for cid in store["order"] if cid in store["convs"]]


def delete_current(store: dict) -> None:
    cid = store.get("current")
    if cid:
        store["convs"].pop(cid, None)
        store["order"] = [c for c in store["order"] if c != cid]
    store["current"] = None
