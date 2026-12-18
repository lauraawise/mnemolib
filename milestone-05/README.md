# MnemoLib - Milestone 5 (T05)

Milestone 5 mengemas pipeline agen cerdas Milestone 1-4 ke dalam dashboard web interaktif berbasis Gradio. Dashboard dirancang untuk demo layanan perpustakaan dengan interaksi multi-turn serta transparansi sumber dan aktivitas tool.

## Fitur

- Antarmuka Gradio menggunakan `gr.Blocks` dan `gr.Chatbot`.
- Area percakapan mendukung konteks multi-turn.
- Panel sumber jawaban menampilkan dokumen, chunk/kutipan, dan ID bukti yang dipakai jawaban.
- Accordion aktivitas agen menampilkan ringkasan action, argumen, status, observasi, bukti, dan latensi. Ini adalah ringkasan execution trace, bukan chain-of-thought privat.
- Status sistem merangkum model, MCP, katalog, ketersediaan, dan RAG.
- Jawaban ditampilkan bertahap di UI. Implementasi saat ini menggunakan progressive display setelah jawaban selesai dibuat, bukan native token streaming dari LLM.

Entry point `app.py` dan komponen UI merupakan tanggung jawab workstream UI. Branch ini berisi pekerjaan Data & Knowledge Engineer untuk RAG, grounded sources, status, trace, dan evaluasi.

## Cakupan Data & Knowledge Engineer

- `services/source_service.py`: memetakan evidence ID ke sumber yang berasal dari observasi tool yang sama serta membedakan sumber yang benar-benar dirujuk jawaban final.
- `services/status_service.py`: memformat status sistem dan hasil pemanggilan tool.
- `utils/formatter.py`: memformat kutipan, metadata sumber, dan tautan HTTP/HTTPS.
- `tests/`: tes RAG dan pemetaan sumber, benchmark relevansi, review manual groundedness, serta laporan hasil evaluasi.
- `milestone-03/src/semantic_search.py`: bobot hybrid semantic/lexical/title disesuaikan berdasarkan evaluasi retrieval; hasilnya masih provisional karena dataset kecil.

## Luaran Milestone 5

1. Aplikasi Gradio yang dapat dijalankan secara lokal dengan `python app.py` setelah file UI tersedia di checkout.
2. Fitur chat, konteks multi-turn, sumber jawaban, ringkasan aktivitas agen, serta status MCP/RAG.
3. Video demo maksimal 3 menit untuk skenario bisnis perpustakaan; unggah ke Google Drive atau YouTube Unlisted.
4. Laporan teknis PDF bernama `Grup{KodeKelompok}-Tugas05.pdf`.
5. Petunjuk setup dan peluncuran lokal di repository.

## Persiapan dan peluncuran lokal

Dari direktori root repository, buat virtual environment dan pasang dependensi:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r milestone-05\requirements.txt
```

Requirements Milestone 5 mewarisi requirements Milestone 4, yang juga menyertakan dependensi Milestone 3, lalu menambahkan Gradio. Siapkan `GEMINI_API_KEY` di `milestone-04\.env` (gunakan `.env.example` sebagai acuan). Jangan commit file `.env` atau data katalog privat.

Pastikan indeks ChromaDB tersedia. Jika belum, ikuti petunjuk ingestion di [README Milestone 3](../milestone-03/README.md). Jalankan aplikasi dari folder Milestone 5 setelah entry point UI tersedia:

```powershell
Set-Location milestone-05
python app.py
```

Secara default, Gradio berjalan di `http://127.0.0.1:7860`. Model embedding mungkin perlu diunduh pada pemakaian pertama; `HF_HUB_OFFLINE=1` hanya dapat dipakai bila model sudah ada di cache.

## Pengujian dan evaluasi

Jalankan tes terarah dari root repository:

```powershell
python -m pytest milestone-05\tests\test_rag_sources.py -q
```

Benchmark retrieval menggunakan indeks lokal:

```powershell
$env:HF_HUB_OFFLINE = "1"
python milestone-05\tests\evaluate_retrieval.py
```

Evaluasi pencarian buku mengakses Open Library dan memerlukan internet:

```powershell
python milestone-05\tests\evaluate_book_search.py
```

Hasil, label relevansi, dan keterbatasan pengujian dicatat di [tests/evaluation.md](tests/evaluation.md). Angka Hit@1 retrieval berasal dari dataset kecil yang juga dipakai saat penyesuaian bobot. Review groundedness adalah contoh manual, bukan evaluasi entailment otomatis atas jawaban live Gemini.

## Kriteria penilaian modul

| Komponen | Bobot |
|---|---:|
| Desain interaksi Human-AI dan UX | 30% |
| Kelengkapan fitur cerdas dan transparansi | 40% |
| Stabilitas integrasi ujung-ke-ujung | 30% |
