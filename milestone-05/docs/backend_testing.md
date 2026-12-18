# Dokumentasi Pengujian, Optimasi Latensi, dan Kesiapan Integrasi Backend M5

## 1. Pengukuran Cold Start vs Warm RAG & Optimasi Latensi

### Akar Masalah `TimeoutError` Sebelum Optimasi
Pada pengujian awal Milestone 5, query RAG (`"Bagaimana prosedur peminjaman buku berdasarkan SOP yang tersedia?"`) memakan total **62.584,37 ms** karena `rag_search` mengalami `TimeoutError` pada langkah 1. Pengukuran komponen cold start pada `milestone-04\.venv` (Python 3.11.16, Windows) menunjukkan penyebabnya:

| Tahap Cold Start RAG (`HF_HUB_OFFLINE=1`) | Latensi Terukur (ms) |
|---|---:|
| Import `sentence_transformers` + `torch` + `transformers` | 14.789,95 ms |
| Load bobot `paraphrase-multilingual-MiniLM-L12-v2` | 2.619,05 ms |
| Import `chromadb` | 1.281,49 ms |
| Inisialisasi `get_collection()` | 196,95 ms |
| Encode query pertama | 46,97 ms |
| Total cold `rag_search` (termasuk overhead) | 20.939,02 ms (hingga ~40 dtk saat beban CPU tinggi) |
| Warm `rag_search` berikutnya | 69,12 ms |

Karena `agent_core.py` menetapkan batas timeout per tool `30` detik (`asyncio.wait_for(..., timeout=30)`), cold start di atas 30 detik (atau pemeriksaan jaringan Hugging Face Hub saat cache belum offline) memicu `TimeoutError` pada pemanggilan pertama.

### Solusi & Perbandingan Latensi Sebelum vs Sesudah Optimasi
Dengan `warmup_backend()` / `ensure_rag_preloaded()` (memuat model + ChromaDB sekali di luar batas timeout tool 30 detik), deteksi otomatis `HF_HUB_OFFLINE=1` bila cache lokal tersedia, serta proteksi `_RAG_LOCK` (`threading.RLock`), hasil perbandingan aktual adalah:

| Skenario Uji | Sebelum Optimasi | Sesudah Optimasi (Live `stream_backend`) | Perubahan |
|---|---|---|---|
| Pencarian buku (`"Carikan dua buku tentang machine learning beserta nama penulisnya."`) | `ERROR` (`ClientConnectorDNSError`), 17.511,32 ms | `OK`, **10.942,17 ms** (`reported_model: gemini-3.5-flash-lite`, 3 delta) | Berhasil & ter-ground `[E1]`, `[E2]` |
| Follow-up Turn 2 (`"Siapa penulis buku pertama?"`) | Belum didukung | `OK`, **14.049,41 ms** (fresh `search_books`, `[E1]`) | Multi-turn + bukti baru |
| Follow-up Turn 3 (`"Apakah buku itu tersedia di perpustakaan kampus?"`) | Belum didukung | `OK`, **12.129,24 ms** (MCP `check_availability`, `[E1]`) | Resolusi entitas `OL20709638W` |
| RAG SOP (`"Bagaimana prosedur peminjaman buku berdasarkan SOP yang tersedia?"`) | `OK` setelah `TimeoutError` step 1, **62.584,37 ms** | `OK` tanpa retry/timeout, **17.638,31 ms** (warmup sekali 12.717,13 ms) | **3,55x lebih cepat**, 0 `TimeoutError` |
| `rag_search` pasca-warmup (pemanggilan ke-1 & ke-2) | 20.939,02 ms (cold) | **223,36 ms** (ke-1) / **73,57 ms** (ke-2) | **~94x–285x lebih cepat** pada runtime |

---

## 2. Daftar Pengujian Otomatis & Hasil Aktual

Seluruh unit test berbasis mock terpisah dari pengujian live agar tidak memboroskan kuota Gemini API.

| Suite Pengujian | Perintah Eksekusi | Cakupan | Hasil Aktual |
|---|---|---|---|
| M5 Backend Core & Stability (`milestone-05/tests/test_backend.py`) | `.\milestone-04\.venv\Scripts\python.exe -m pytest milestone-05\tests\test_backend.py -v` | Routing tool, invalid input, secret redaction, timeout cleanup, DNS error, RAG concurrency lock, preload failure isolation, kompatibilitas service Desnita | **12 passed** |
| M5 Native Streaming (`milestone-05/tests/test_streaming.py`) | `.\milestone-04\.venv\Scripts\python.exe -m pytest milestone-05\tests\test_streaming.py -v` | `IncrementalDecisionExtractor`, multi-chunk streaming, rollback klaim ungrounded, cancellation + `aclose()`, rate limit/queue busy, `UsageMeter` (`OK` & `CANCELLED`) | **10 passed** |
| M5 Multi-turn Memory (`milestone-05/tests/test_memory.py`) | `.\milestone-04\.venv\Scripts\python.exe -m pytest milestone-05\tests\test_memory.py -v` | Penghapusan `[E*]` lama, redaksi API key & filter injection, batas turn/karakter, follow-up penulis & ketersediaan kampus, `MemoryAwareLLM` | **4 passed** |
| M5 Session Isolation (`milestone-05/tests/test_session.py`) | `.\milestone-04\.venv\Scripts\python.exe -m pytest milestone-05\tests\test_session.py -v` | Isolasi User A vs User B, 5 sesi konkuren, reset saat request berjalan (`CANCELLED`), eviksi LRU & TTL | **4 passed** |
| M5 RAG & Grounding Desnita (`milestone-05/tests/test_rag_sources.py`) | `.\milestone-04\.venv\Scripts\python.exe -m pytest milestone-05\tests\test_rag_sources.py -v` | Pemetaan sumber, OOD rejection, trace summary, formatter, status service, hybrid search | **13 passed** |
| Regresi M4 (`milestone-04/tests`) | `.\milestone-04\.venv\Scripts\python.exe -m pytest milestone-04\tests -q` | Agent, API reliability, usage meter, catalog, MCP validation/error, symbolic integration | **77 passed** |
| Live Integration Smoke (`milestone-05/tests/live_smoke_test.py`) | `.\milestone-04\.venv\Scripts\python.exe milestone-05\tests\live_smoke_test.py` | Gemini `gemini-3.5-flash-lite` + FastMCP Open Library + ChromaDB preloaded + multi-turn | **4/4 skenario OK** |

---

## 3. Setup dan Cara Menjalankan

1. **Prasyarat Environment:**
   - Gunakan virtual environment `milestone-04\.venv` (Python 3.11.16). Catatan: `gradio>=6.0,<7` tercantum pada `milestone-05\requirements.txt` untuk kebutuhan entry point UI (`app.py`), sedangkan modul backend tidak memiliki ketergantungan pada Gradio.
   - Pastikan `milestone-04\.env` memuat `GEMINI_API_KEY` dan `GEMINI_MODEL=gemini-3.5-flash-lite`.
   - Pastikan indeks ChromaDB tersedia di `milestone-03\chroma_db`.

2. **Menjalankan Semua Unit Test Backend & Regresi M4 (tanpa koneksi eksternal):**
   ```powershell
   .\milestone-04\.venv\Scripts\python.exe -m pytest milestone-05\tests\test_backend.py milestone-05\tests\test_streaming.py milestone-05\tests\test_memory.py milestone-05\tests\test_session.py milestone-05\tests\test_rag_sources.py milestone-04\tests -v
   ```

3. **Menjalankan Smoke Test CLI Backend:**
   ```powershell
   .\milestone-04\.venv\Scripts\python.exe milestone-05\backend.py "Bagaimana prosedur peminjaman buku?" --stream
   ```

4. **Menjalankan Live End-to-End Smoke Test (memerlukan internet & kuota Gemini):**
   ```powershell
   .\milestone-04\.venv\Scripts\python.exe milestone-05\tests\live_smoke_test.py
   ```

---

## 4. Known Limitations

1. **Granularitas Streaming per Klaim Tervalidasi:** Karena skema `Decision` menempatkan `"text"` sebelum `"evidence"` di dalam setiap objek klaim JSON, teks klaim baru di-emit ke UI setelah objek `{text, evidence}` selesai di-stream dari Gemini SDK dan ID buktinya terverifikasi. Ini mencegah kebocoran raw JSON dan klaim halusinasi, namun jika jawaban hanya terdiri dari 1 klaim panjang, seluruh klaim muncul sekaligus dalam 1 delta (plus delta `Sumber:`).
2. **Eksekusi `rag_search` Terserialisasi Ringan:** `_RAG_LOCK` menjaga thread safety PyTorch `SentenceTransformer` dan `chromadb.PersistentClient` dengan menserialisasi panggilan `rag_search` (~70–220 ms hangat). Di bawah beban paralel ekstrem khusus RAG, request mengantre secara aman per 70–220 ms.
3. **Ketersediaan Data Kampus IT Del:** Jika `milestone-04/data/library.db` belum diisi snapshot katalog kampus, `check_availability` secara jujur mengembalikan status `UNAVAILABLE` karena Open Library adalah katalog publik.
4. **Ketergantungan UI pada `gradio`:** Pada `milestone-04\.venv` saat ini paket `gradio` belum terpasang; saat `app.py` (Mia) digabungkan, jalankan `pip install -r milestone-05\requirements.txt` atau `uv pip install "gradio>=6.0,<7"`.

---

## 5. Ringkasan Kontribusi Backend (Laura Awise Sirumapea) untuk `Grup12-Tugas05.pdf`

- **Stabilitas & Optimasi Performa Backend (`backend.py`):** Mengukur akar masalah `TimeoutError` RAG (cold start ~21–40 dtk melewati batas tool 30 dtk), mengimplementasikan preloading model embedding & ChromaDB (`warmup_backend`), deteksi otomatis `HF_HUB_OFFLINE=1`, isolasi kegagalan tool, dan thread-safety lock `_RAG_LOCK` (memangkas total latensi RAG live dari 62,58 dtk menjadi 17,64 dtk tanpa timeout).
- **Native Asynchronous Streaming (`streaming.py`):** Mengimplementasikan `M5Gemini.decide_stream` di atas `google-genai` `client.aio.models.generate_content_stream`, lengkap dengan `IncrementalDecisionExtractor` untuk validasi bukti sebelum teks ditampilkan, mekanisme `rollback`, `UsageMeter`, `RequestDispatcher`, dan penutupan koneksi aman saat pembatalan.
- **Memori Percakapan Multi-Turn (`memory.py`):** Mengimplementasikan `ConversationMemory` terukur (batas turn & karakter), sanitasi prompt-injection, redaksi secret, penghapusan bukti lama `[E*]` agar tidak tercampur lintas turn, serta ekstraksi entitas terstruktur untuk pertanyaan lanjutan (penulis buku dan ketersediaan kampus).
- **Isolasi Sesi & Kontrak Integrasi (`session_manager.py`, `docs/`):** Menyediakan state `gr.State` per pengguna yang terisolasi, mekanisme reset aman saat request in-flight (`CANCELLED`), eviksi LRU/TTL, integrasi langsung dengan modul grounding/status Desnita (`collect_sources`, `summarize_trace`, `format_system_status`, `format_sources_markdown`), serta 30 unit test backend dan live smoke test terverifikasi.
