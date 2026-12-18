# MnemoLib — Milestone 4 (T04), Grup 12

Agen CLI berbasis Google GenAI SDK, ReAct, RAG ChromaDB M3, UCS/CSP M1–M2, serta FastMCP STDIO. Tidak mencakup UI Gradio (M5).

## Setup (PowerShell, dari root repo)
```powershell
cd milestone-04
uv venv --python 3.11
.\.venv\Scripts\Activate.ps1
uv pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```
Isi `GEMINI_API_KEY` di `.env` lokal. Jangan commit. Model default dan model yang digunakan dalam pengujian: `gemini-3.5-flash-lite`; `GEMINI_MODEL` dapat diatur di `.env` untuk menggantinya. CLI menampilkan model konfigurasi dan versi yang dilaporkan API jika tersedia; verifikasi output tersebut sebelum mengklaim model yang benar-benar melayani request. Untuk environment yang telah siap, lewati setup dan ingestion berikut; jalankan ingestion hanya ketika indeks belum ada atau korpus berubah.
```powershell
python ../milestone-03/ingest.py
python -m pytest tests -q
python main.py --mcp-only "machine learning"
python main.py "Bagaimana prosedur menjadi anggota perpustakaan berdasarkan SOP yang tersedia?"
python main.py "Carikan dua buku machine learning dan jelaskan prosedur peminjaman buku berdasarkan SOP yang tersedia."
python api_usage.py
```
`tests/test_main_integration.py` menguji alur gabungan planner, pencarian buku, RAG, ketersediaan, sitasi, dan trace dengan Gemini/MCP/RAG dimock; tes ini tidak mengirim request ke layanan eksternal.
Bila embedding sudah ada di cache, `$env:HF_HUB_OFFLINE="1"` dapat dipakai. Gemini dan Open Library tetap memerlukan internet.

## Alur dan implementasi
- `main.py`: CLI, MCP client STDIO subprocess, routing alat, log lokal.
- `agent_core.py`: keputusan JSON, validasi Pydantic, action/observation, evidence ID, self-correction, batas 6 iterasi, timeout tool 30 s/keputusan 45 s.
- `llm_client.py`: Google GenAI, system prompt dan decoding (temperature 0.1, top_p 0.8).
- `symbolic.py`: CSP mengaktifkan modul; UCS memilih jalur kompatibel pada graf M1. Bobot graf adalah estimasi, bukan latensi API. Rencana bukan bukti katalog.
- `rag_engine.py`: M3 hybrid 0.55 semantic + 0.35 lexical + 0.10 title; ambang OOD 0.30. Untuk prosedur dengan satu judul SOP paling cocok, ambil konteks chunk tambahan dari dokumen yang sama (maks. 10 sumber total); sumber tambahan dilabeli `same_document_context`, similarity null karena bukan hit independen. Tidak menembus guardrail OOD.
- `mcp_server.py` / `mcp_handlers.py`: registrasi FastMCP dan validasi fungsi `search_books` serta `check_availability`; query tidak boleh kosong; limit 1–10; ID tidak kosong. `catalog.py` menangani API publik atau SQLite read-only, SQL berparameter, penghapusan duplikasi nama yang hanya berbeda titik/kapitalisasi.
- `api_usage.py`: SQLite lokal, 12 RPM dan 450 per 24 jam, metadata token/outcome; bukan kuota global proyek. `api_reliability.py`: serialisasi per instance, timeout dan retry sementara terbatas, setiap percobaan dihitung.

## Data dan keterbatasan
Korpus M3: 12 PDF SOP Universitas Riau, 49 chunk pada ingestion teramati; bukan SOP IT Del. Katalog publik Open Library (`https://openlibrary.org/dev/docs/api/search`) bukan inventaris IT Del; detail isi buku tidak pasti. `check_availability` mengembalikan UNAVAILABLE bila tidak ada data kampus. Jika memiliki CSV resmi berizin, gunakan `data/catalog_template.csv` dan `python import_catalog.py data/katalog_resmi.csv`; stok adalah snapshot impor, bukan live. Jangan commit data privat.

Setiap klaim final memerlukan ID bukti yang tersedia. Pemeriksaan ID tidak membuktikan entailment semantik; verifikasi manual tetap diperlukan. Trace memuat action, arguments, observation, evidence, latensi, serta jenis exception/status HTTP untuk kegagalan (tanpa pesan exception mentah); bukan chain-of-thought privat. `logs/` dan `.env` tidak untuk Git. Sanitasi bukti sebelum publikasi. Tidak ada fallback LLM lokal otomatis; CLI `--mcp-only` masih berguna tanpa Gemini, dengan koneksi katalog.

## Evaluasi (12 Desember 2026)

- Unit test final pada laptop: 53/53 lulus dalam 2,57 detik. Suite lokal mencakup tes validasi MCP yang tidak disertakan pada commit implementasi utama `cb75a58`.
- MCP live: dua buku machine learning, penulis Aurélien Géron dan Kevin P. Murphy; duplikasi persis pada metadata Murphy tidak muncul lagi.
- RAG keanggotaan sebelum perbaikan: 16.425,09 ms, jawaban belum menjelaskan prosedur.
- Setelah perluasan konteks: dua jawaban prosedural dengan bukti chunk 3 dan 4, latensi 36.627,93 ms dan 28.391,65 ms.
- Integrasi RAG dan MCP: jawaban dua buku serta prosedur peminjaman dengan bukti katalog dan SOP, 48.840,31 ms.
- Statistik API lokal: 14 percobaan, 13 OK, 1 ERROR, 39.071 token tercatat dari 13 respons. Bukan kuota global Google.

Hasil adalah observasi pengujian, bukan jaminan performa. Review validasi MCP dan evaluasi grounded generation anggota perlu diverifikasi sebelum menyatakan kontribusi telah digabungkan. Fitur UI/streaming/memory adalah T05.
