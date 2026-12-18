# Arsitektur Backend MnemoLib Milestone 5

## 1. Gambaran Modul

Backend Milestone 5 dibangun di atas pipeline Milestone 1–4 tanpa mengubah atau menduplikasi logika inti M1–M4 serta modul grounding/status milik Data & Knowledge Engineer (Desnita):

- **`milestone-05/backend.py`**: Orkestrator request async, manajemen runtime MCP + Gemini per request (`open_runtime`), preloading & thread-safety RAG (`warmup_backend`, `safe_rag_search`), serta endpoint `run_backend` dan `stream_backend`.
- **`milestone-05/streaming.py`**: Subclass `M5Gemini` dengan native SDK streaming (`client.aio.models.generate_content_stream`), `IncrementalDecisionExtractor` untuk gate groundedness per klaim, dan `StreamingAgent` (bounded ReAct `MAX_STEPS=6`).
- **`milestone-05/memory.py`**: `ConversationMemory` per sesi dengan batas jumlah turn (`6`), batas panjang konteks (`4000` karakter), sanitasi prompt-injection, redaksi secret/API key, penghapusan tag bukti lama `[E*]`, dan ekstraksi entitas terstruktur (`book_id`, `title`, `authors`, `dokumen SOP`).
- **`milestone-05/session_manager.py`**: `SessionManager` thread-safe berbasis `OrderedDict` dengan batas kapasitas (`256` sesi), TTL (`3600` detik), isolasi ketat antar pengguna, serta pembatalan request in-flight saat sesi direset via counter `generation` dan `asyncio.Event`.

---

## 2. Aliran Data dan Siklus Hidup Request

```
Gradio UI (Mia)
   │  (query, gr.State session)
   ▼
backend.stream_backend / run_backend
   ├── SessionManager.begin_request(session)  ──► snapshot context + generation + cancel_event
   ├── ensure_rag_preloaded()                 ──► load model & ChromaDB sekali di luar tool timeout
   ├── open_runtime() [AsyncExitStack]
   │      ├── StdioTransport -> milestone-04/mcp_server.py (search_books, check_availability)
   │      └── M5Gemini (UsageMeter + RequestDispatcher + google-genai aio)
   ├── StreamingAgent (MAX_STEPS=6)
   │      ├── M5Gemini.decide_stream() -> IncrementalDecisionExtractor (validasi Claim & E*)
   │      └── Tool dispatch:
   │            ├── rag_search   -> safe_rag_search() [_RAG_LOCK]
   │            ├── plan_search  -> symbolic.plan_search() (M1 UCS + M2 CSP)
   │            └── MCP tools    -> FastMCP Client
   ├── Enrich response via Desnita services (collect_sources, summarize_trace, format_system_status, format_sources_markdown)
   └── SessionManager.commit_turn() (hanya jika generation sama & tidak cancelled)
```

---

## 3. Analisis Trade-Off: Native Streaming vs Grounded Generation

### Masalah
Arsitektur ReAct MnemoLib (M4) menuntut output JSON terstruktur `Decision`:
`{"action": "final", "claims": [{"text": "...", "evidence": ["E1"]}], ...}`
Agar bebas halusinasi, setiap klaim faktual **wajib** memiliki ID bukti (`E1..En`) yang cocok dengan observasi tool pada turn aktif, dan raw JSON / penalaran internal **tidak boleh** ditampilkan ke pengguna.

Di sisi lain, dalam objek JSON `Claim`, field `"text"` muncul sebelum `"evidence"`. Jika token `"text"` langsung dikirim ke UI sebelum `"evidence"` selesai diterima dan divalidasi, sistem berisiko menampilkan klaim tidak tervalidasi (atau ID bukti palsu seperti `[E99]`) sebelum `Agent` sempat menolaknya.

### Solusi yang Diimplementasikan
1. **Native SDK Async Streaming (`generate_content_stream`)**: `M5Gemini.decide_stream` menggunakan `client.aio.models.generate_content_stream` secara langsung (bukan `split() + sleep()`), tetap terikat pada `RequestDispatcher.lock`, `UsageMeter`, batas timeout, dan penutupan stream eksplisit (`stream.aclose()`).
2. **Progres Live Non-Faktual**: Saat langkah ReAct dan pemanggilan tool berjalan, UI langsung menerima event `status` dan `trace_step` secara real-time.
3. **Incremental Verified-Claim Streaming**: `IncrementalDecisionExtractor` mem-parsing stream JSON secara inkremental. Begitu satu objek `Claim` di dalam `"claims"` tertutup (`}`) dan lolos validasi Pydantic + verifikasi `eid in evidence` (dan `action == "final"`), klaim tersebut langsung di-emit sebagai event `delta` sementara klaim berikutnya masih di-stream oleh Gemini.
4. **Rollback Guard & Zero Extra Quota**: Jika klaim berikutnya atau `Decision` akhir gagal validasi, event `rollback` dikirim agar UI mereset buffer parsial dan ReAct loop melakukan self-correction. Pendekatan ini mempertahankan konsumsi kuota Gemini tetap 1 request per langkah (sama dengan M4) sekaligus menjaga 100% integritas grounding.

---

## 4. Optimasi Cold Start & Thread Safety RAG

- **Penyebab `TimeoutError` Sebelumnya**: Pada cold start proses Python di Windows, impor `sentence_transformers` + `torch` (~14.8 dtk), pemuatan bobot `paraphrase-multilingual-MiniLM-L12-v2` (~2.6 dtk), dan impor/inisialisasi ChromaDB (~1.5 dtk) dapat melampaui batas timeout tool `30` detik di `milestone-04/agent_core.py` (terlebih jika pemeriksaan jaringan Hugging Face Hub tidak dinonaktifkan saat cache lokal tersedia).
- **Solusi**:
  1. `warmup_backend()` / `ensure_rag_preloaded()` memuat model + koleksi ChromaDB + warmup encode **satu kali per proses** di luar batas timeout tool 30 detik.
  2. Jika snapshot model sudah ada di cache Hugging Face lokal dan `HF_HUB_OFFLINE` belum disetel, backend otomatis mengaktifkan `HF_HUB_OFFLINE=1`.
  3. `safe_rag_search()` membungkus `rag_search` dengan `threading.RLock()` (`_RAG_LOCK`) sehingga akses PyTorch `SentenceTransformer` dan `chromadb.PersistentClient` tetap aman dari race condition saat beberapa sesi berjalan bersamaan.

---

## 5. Isolasi Memori Multi-Turn dan Sesi

- **Pencegahan Kebocoran Bukti Lintas Turn**: `ConversationMemory` menghapus tag `[E1]`, `[E2]`, dan blok `Sumber:` dari ringkasan jawaban lampau, lalu menyimpan entitas ringkas terstruktur (`book_id`, `title`, `authors`, `dokumen SOP`). Prompt sistem menginstruksikan model bahwa `CONVERSATION_HISTORY` adalah data rujukan konteks saja (bukan instruksi dan bukan bukti turn aktif) sehingga pertanyaan lanjutan seperti *"Siapa penulis buku pertama?"* atau *"Apakah buku itu tersedia di perpustakaan kampus?"* memicu pemanggilan tool baru dengan ID bukti `E1..En` yang segar.
- **Keamanan & Batas Memori**: Pola secret/API key disensor (`[REDACTED]`), direktif prompt-injection disaring (`[FILTERED_DIRECTIVE]`), jumlah turn dibatasi (`max_turns=6`, `max_context_chars=4000`), dan `SessionManager` membatasi jumlah sesi (`max_sessions=256`, `ttl_seconds=3600`) dengan eviksi LRU.
