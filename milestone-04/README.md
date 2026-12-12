# MnemoLib — Milestone 4 (T04), Grup 12

Agen CLI berbasis Google GenAI SDK, ReAct, RAG ChromaDB M3, UCS/CSP M1–M2, serta FastMCP STDIO. Tidak mencakup UI Gradio (M5).

## Setup (PowerShell, dari root repo)
```powershell
cd milestone-04
uv venv --python 3.11
.\.venv\Scripts\Activate.ps1
uv pip install -r requirements.txt
Copy-Item .env.example .env
```
Isi `GEMINI_API_KEY` di `.env` lokal. Jangan commit. Model pada panduan: `gemini-2.5-flash`. Model aktual pengujian: `gemini-3.5-flash-lite`; substitusi harus dikonfirmasi dosen. `GEMINI_MODEL` dapat diatur di `.env`. Jangan menyatakan model lain digunakan. Untuk environment yang telah siap, lewati setup dan ingestion berikut; jalankan ingestion hanya ketika indeks belum ada atau korpus berubah.
```powershell
python ../milestone-03/ingest.py
python -m pytest tests -q
python main.py --mcp-only "machine learning"
python main.py "Bagaimana prosedur menjadi anggota perpustakaan berdasarkan SOP yang tersedia?"
python main.py "Carikan dua buku machine learning dan jelaskan prosedur peminjaman buku berdasarkan SOP yang tersedia."
python api_usage.py
```
Bila embedding sudah ada di cache, `$env:HF_HUB_OFFLINE="1"` dapat dipakai. Gemini dan Open Library tetap memerlukan internet.

## Alur dan implementasi
- `main.py`: CLI, MCP client STDIO subprocess, routing alat, log lokal.
- `agent_core.py`: keputusan JSON, validasi Pydantic, action/observation, evidence ID, self-correction, batas 6 iterasi, timeout tool 30 s/keputusan 45 s.
- `llm_client.py`: Google GenAI, system prompt dan decoding (temperature 0.1, top_p 0.8).
- `symbolic.py`: CSP mengaktifkan modul; UCS memilih jalur kompatibel pada graf M1. Bobot graf adalah estimasi, bukan latensi API. Rencana bukan bukti katalog.
- `rag_engine.py`: M3 hybrid 0.65 semantic + 0.20 lexical + 0.15 title; ambang OOD 0.30. Untuk prosedur dengan satu judul SOP paling cocok, ambil konteks chunk tambahan dari dokumen yang sama (maks. 10 sumber total); sumber tambahan dilabeli `same_document_context`, similarity null karena bukan hit independen. Tidak menembus guardrail OOD.
- `mcp_server.py` / `mcp_handlers.py`: registrasi FastMCP dan validasi fungsi `search_books` serta `check_availability`; query tidak boleh kosong; limit 1–10; ID tidak kosong. `catalog.py` menangani API publik atau SQLite read-only, SQL berparameter, penghapusan duplikasi nama yang hanya berbeda titik/kapitalisasi.
- `api_usage.py`: SQLite lokal, 12 RPM dan 450 per 24 jam, metadata token/outcome; bukan kuota global proyek. `api_reliability.py`: serialisasi per instance, timeout dan retry sementara terbatas, setiap percobaan dihitung.

## Data dan keterbatasan
Korpus M3: 12 PDF SOP Universitas Riau, 49 chunk pada ingestion teramati; bukan SOP IT Del. Katalog publik Open Library (`https://openlibrary.org/dev/docs/api/search`) bukan inventaris IT Del; detail isi buku tidak pasti. `check_availability` mengembalikan UNAVAILABLE bila tidak ada data kampus. Jika memiliki CSV resmi berizin, gunakan `data/catalog_template.csv` dan `python import_catalog.py data/katalog_resmi.csv`; stok adalah snapshot impor, bukan live. Jangan commit data privat.

Setiap klaim final memerlukan ID bukti yang tersedia. Pemeriksaan ID tidak membuktikan entailment semantik; verifikasi manual tetap diperlukan. Trace memuat action, arguments, observation, evidence dan latensi; bukan chain-of-thought privat. `logs/` dan `.env` tidak untuk Git. Sanitasi bukti sebelum publikasi. Tidak ada fallback LLM lokal otomatis; CLI `--mcp-only` masih berguna tanpa Gemini, dengan koneksi katalog.

## Evaluasi
36/36 unit test lulus pada laptop sebelum patch final; 53/53 unit test lulus pada salinan kode final di lingkungan pengembangan (tanpa Gemini/FastMCP live). Tes baru memeriksa ekspansi konteks RAG, skema, handler MCP, timeout katalog tiruan, dan deduplikasi konservatif. Ulangi unit test dan smoke test live setelah patch final. Hasil pengujian sebelum patch final ada di `docs/grounded_generation_evaluation.md`; uji live terakhir tetap perlu dicatat. Fitur UI/streaming/memory adalah T05.
