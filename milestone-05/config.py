"""Konfigurasi UI MnemoLib Milestone 5 (label, batas input, contoh pertanyaan)."""
from __future__ import annotations

APP_TITLE = "MnemoLib"
APP_SUBTITLE = "Asisten layanan perpustakaan: cari buku, cek ketersediaan, dan tanyakan prosedur layanan."

SERVER_NAME = "127.0.0.1"
SERVER_PORT = 7860

MAX_INPUT_CHARS = 2000      # sama dengan batas backend (MAX_QUERY_LENGTH)
MAX_CONVERSATIONS = 30      # riwayat percakapan di sidebar
DEFAULT_TITLE = "Percakapan baru"
PENDING_PREFIX = "⏳"       # penanda balasan yang belum selesai

# (nama tool, label tampilan, asal)
TOOLS = [
    ("rag_search", "Dokumen SOP (RAG)", "lokal"),
    ("plan_search", "Perencana pencarian", "lokal"),
    ("search_books", "Katalog buku", "MCP"),
    ("check_availability", "Ketersediaan buku", "MCP"),
]
TOOL_LABEL = {name: label for name, label, _ in TOOLS}
ACTION_LABEL = {**TOOL_LABEL, "final": "Jawaban akhir", "refuse": "Penolakan", "validate": "Validasi", "model": "Model"}

# Status hasil tool yang dianggap berhasil (tool tetap menjawab dengan benar).
OK_STATUSES = {"OK", "UNAVAILABLE", "NOT_FOUND", "NO_RESULTS"}

STATE_TEXT = {
    "idle": "belum dipakai",
    "running": "berjalan",
    "ok": "selesai",
    "error": "gagal",
    "off": "tidak tersedia",
}

EXAMPLES = [
    "Bagaimana prosedur peminjaman buku?",
    "Apa persyaratan untuk menjadi anggota perpustakaan?",
    "Cari buku tentang machine learning",
    "Apakah buku pertama itu tersedia di perpustakaan?",
]
