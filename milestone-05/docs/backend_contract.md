# T05 Backend Integration Contract

Dokumen ini mendefinisikan kontrak resmi backend Milestone 5 (`milestone-05/backend.py`, `streaming.py`, `memory.py`, `session_manager.py`) untuk integrasi frontend Gradio (Mia) dan modul grounding/status (Desnita).

## 1. Public Functions (`backend.py`)

Semua fungsi publik dapat diimpor dari `backend.py` (tidak mengimpor atau bergantung pada `gradio`).

### 1.1 `await warmup_backend() -> dict`
- **Tujuan:** Memuat model embedding (`paraphrase-multilingual-MiniLM-L12-v2`) dan koleksi ChromaDB (`milestone-03/chroma_db`) satu kali saat startup aplikasi sehingga pemanggilan `rag_search` pertama tidak terkena tool timeout 30 detik pada `Agent`.
- **Return:** `{"preloaded": bool, "ready": bool, "preload_ms": float | None, "error_type": str | None}`.
- **Catatan:** Jika cache lokal Hugging Face sudah tersedia dan `HF_HUB_OFFLINE` belum disetel, backend otomatis mengaktifkan `HF_HUB_OFFLINE=1`. Kegagalan preload tidak mematikan aplikasi (`search_books` dan `plan_search` tetap berjalan).

### 1.2 `create_session_state(manager=None) -> dict[str, str]`
- **Tujuan:** Membuat state sesi baru yang aman untuk `gr.State`.
- **Return:** `{"session_id": "<random-urlsafe-token>"}`.

### 1.3 `reset_session_state(session=None, manager=None) -> dict[str, str]`
- **Tujuan:** Menghapus riwayat percakapan pada sesi terkait (tombol **New Chat** / Reset).
- **Perilaku saat request sedang berjalan:** Menaikkan `generation` sesi, mengosongkan `ConversationMemory`, memicu `cancel_event` pada request aktif sesi tersebut sehingga streaming berhenti segera dengan status `CANCELLED`, dan membuang hasil lama agar tidak mencemari sesi baru.
- **Return:** `{"session_id": str}` state bersih untuk diperbarui ke `gr.State`.

### 1.4 `await run_backend(query: str, *, runtime_factory=open_runtime, timeout_seconds=180.0, session=None, session_manager=None) -> dict`
- **Tujuan:** Eksekusi non-streaming (satu jawaban lengkap per turn), tetap kompatibel dengan kontrak awal Stage 1.
- **Parameter:**
  - `query`: Pertanyaan pengguna (string tidak kosong, maks 2000 karakter).
  - `session`: Opsional `gr.State` dict `{"session_id": ...}` atau string `session_id`. Jika `None`, berjalan stateless (single-turn).
  - `timeout_seconds`: Batas waktu total request web (default `180.0`).
- **Return:** Response dict lengkap (lihat Bagian 2).

### 1.5 `async for event in stream_backend(query: str, *, runtime_factory=open_runtime, timeout_seconds=180.0, session=None, session_manager=None)`
- **Tujuan:** Asynchronous generator untuk streaming progres, execution trace per langkah, dan delta jawaban tervalidasi secara real-time ke Gradio.
- **Parameter:** Sama dengan `run_backend`.
- **Yield:** Event dict sesuai **Streaming Event Schema** (Bagian 3).

---

## 2. Response Contract (`dict`)

Field wajib M4/M5 (dipertahankan penuh untuk kompatibilitas modul Desnita):

| Field | Tipe | Deskripsi |
|---|---|---|
| `answer` | `str` | Jawaban final tervalidasi + blok `Sumber:` (atau pesan aman saat `REFUSED`/`ERROR`/`RATE_LIMITED`/`BUSY`/`CUTOFF`/`CANCELLED`). |
| `status` | `str` | Salah satu: `OK`, `REFUSED`, `CUTOFF`, `RATE_LIMITED`, `BUSY`, `ERROR`, `CANCELLED`. |
| `trace` | `list[dict]` | Execution trace langkah ReAct (aksi, argumen, status, `evidence_ids`, `observation`, `latency_ms`), tanpa private chain-of-thought. |
| `latency_ms` | `float` | Total waktu eksekusi backend (ms) termasuk setup/cleanup runtime. |
| `mcp_connected` | `bool` | Apakah koneksi dan discovery MCP berhasil pada turn ini. |
| `mcp_tools` | `list[str]` | Daftar nama tool MCP yang ter-discover (`["check_availability", "search_books"]`). |
| `requested_model` | `str \| None` | Model Gemini yang diminta (default `gemini-3.5-flash-lite`). |
| `reported_model` | `str \| None` | `model_version` aktual yang dilaporkan API Gemini. |

Field tambahan M5 (dihitung langsung lewat modul Desnita tanpa duplikasi logika):

| Field | Tipe | Sumber Modul |
|---|---|---|
| `session_id` | `str \| None` | `session_manager.py` |
| `sources` | `list[dict]` | `services.source_service.collect_sources` |
| `sources_markdown` | `str` | `utils.formatter.format_sources_markdown` |
| `trace_summary` | `list[dict]` | `services.source_service.summarize_trace` |
| `system_status` | `str` | `services.status_service.format_system_status` |

---

## 3. Streaming Event Schema

Setiap event yang di-yield oleh `stream_backend(...)` memiliki key `type` dan `session_id`:

1. **`status`** — Progres tahap saat ini:
   ```json
   {
     "type": "status",
     "session_id": "...",
     "stage": "connecting_mcp | thinking | tool_start",
     "step": 1,
     "action": "rag_search",
     "message": "Menjalankan rag_search...",
     "latency_ms": 120.5
   }
   ```
2. **`trace_step`** — Dikirim segera setelah satu tool selesai dieksekusi:
   ```json
   {
     "type": "trace_step",
     "session_id": "...",
     "step": { ...raw_step... },
     "step_summary": { ...hasil summarize_trace... },
     "system_status": "**LLM:** gagal / belum terverifikasi\n\n...",
     "latency_ms": 480.2
   }
   ```
3. **`delta`** — Teks jawaban tervalidasi bukti yang di-stream secara bertahap dari SDK:
   ```json
   {
     "type": "delta",
     "session_id": "...",
     "delta": "Siapkan KTM untuk verifikasi petugas. [E1]",
     "text": "Siapkan KTM untuk verifikasi petugas. [E1]"
   }
   ```
   - `delta`: potongan teks baru.
   - `text`: akumulasi teks jawaban tervalidasi sejauh ini (siap langsung dipakai pada Gradio `Chatbot`).
4. **`rollback`** — Hanya dikirim jika klaim lanjutan pada stream gagal validasi skema/bukti sehingga loop ReAct melakukan self-correction:
   ```json
   {
     "type": "rollback",
     "session_id": "...",
     "reason": "validation_retry",
     "text": ""
   }
   ```
5. **`final`** — Event terminal yang selalu muncul di akhir stream (baik sukses maupun gagal/dibatalkan):
   ```json
   {
     "type": "final",
     "session_id": "...",
     "response": { ...Response Contract lengkap... }
   }
   ```

---

## 4. Error & Status Codes

| Status | Kapan Terjadi | Pesan ke Pengguna |
|---|---|---|
| `OK` | Jawaban final lolos validasi skema dan bukti `E*`. | Jawaban grounded + daftar `Sumber:`. |
| `REFUSED` | Input tidak valid (`None`/kosong/>2000 char), pertanyaan OOD, atau pencarian katalog 0 hasil setelah pemulihan. | Penjelasan aman tanpa detail internal. |
| `CUTOFF` | Batas `MAX_STEPS = 6` tercapai tanpa jawaban final. | Pemberitahuan batas iterasi. |
| `RATE_LIMITED` | Kuota lokal (`UsageMeter` RPM/RPD) atau provider (`HTTP 429`) tercapai. | Estimasi waktu tunggu (`retry_after_seconds`). |
| `BUSY` | Antrean `RequestDispatcher` penuh (`queue_timeout`). | Ajakan mencoba lagi. |
| `ERROR` | Kegagalan DNS, koneksi, `TimeoutError`, atau respons tidak valid. | Pesan aman; `trace` hanya menyimpan `error_type` (dan `http_code` bila ada), tanpa API key/stack trace/path. |
| `CANCELLED` | Sesi direset (`reset_session_state`) saat request masih berjalan. | `"Permintaan dibatalkan karena sesi direset."` |

---

## 5. Contoh Pemanggilan Asynchronous dari Gradio (UI Mia)

```python
import gradio as gr
from backend import (
    create_session_state,
    reset_session_state,
    stream_backend,
    warmup_backend,
)


async def on_chat_submit(user_message: str, chat_history: list[dict], session_state: dict):
    if not session_state:
        session_state = create_session_state()

    history = list(chat_history or [])
    history.append({"role": "user", "content": user_message})
    history.append({"role": "assistant", "content": "Memproses..."})

    sources_md = "Belum ada sumber."
    trace_rows = []
    sys_status = ""

    async for event in stream_backend(user_message, session=session_state):
        etype = event["type"]
        if etype == "status":
            history[-1] = {"role": "assistant", "content": f"_{event['message']}_"}
            yield history, session_state, sources_md, trace_rows, sys_status
        elif etype == "trace_step":
            trace_rows.append(event["step_summary"])
            sys_status = event["system_status"]
            yield history, session_state, sources_md, trace_rows, sys_status
        elif etype == "delta":
            history[-1] = {"role": "assistant", "content": event["text"]}
            yield history, session_state, sources_md, trace_rows, sys_status
        elif etype == "rollback":
            history[-1] = {"role": "assistant", "content": "_Memverifikasi ulang bukti..._"}
            yield history, session_state, sources_md, trace_rows, sys_status
        elif etype == "final":
            resp = event["response"]
            history[-1] = {"role": "assistant", "content": resp["answer"]}
            sources_md = resp["sources_markdown"]
            trace_rows = resp["trace_summary"]
            sys_status = resp["system_status"]
            yield history, session_state, sources_md, trace_rows, sys_status


def on_new_chat(session_state: dict):
    new_state = reset_session_state(session_state)
    return [], new_state, "Belum ada sumber yang digunakan untuk jawaban ini.", [], ""


with gr.Blocks() as demo:
    session_state = gr.State(create_session_state)
    demo.load(warmup_backend)
```

> **Catatan:** Jangan memanggil `asyncio.run(...)` di dalam callback async Gradio; gunakan `async def` / `async for` langsung pada event loop Gradio.
