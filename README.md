# MnemoLib

## Sistem Katalog Perpustakaan Cerdas Berbasis Contextual Match & Semantic Search untuk Identifikasi Buku dan Jurnal Melalui Potongan Ingatan Pengguna

[![Python](https://img.shields.io/badge/Python-3.11%20%7C%203.12%20%7C%203.13-blue.svg)](https://www.python.org/)
[![Manajer Paket](https://img.shields.io/badge/Manajer%20Paket-Astral%20uv-purple.svg)](https://github.com/astral-sh/uv)
[![Pengujian](https://img.shields.io/badge/Pengujian-pytest-yellow.svg)](https://pytest.org)
[![Lisensi](https://img.shields.io/badge/Lisensi-MIT-green.svg)](LICENSE)
[![Kampus](https://img.shields.io/badge/Kampus-Institut%20Teknologi%20Del-004B87.svg)](https://www.del.ac.id/)

---

> **Grup 12 — Status: Milestone 4 (T04).** Implementasi agen berbasis terminal telah mengintegrasikan UCS, CSP, ChromaDB, Gemini, dan FastMCP. Gradio, streaming, dan session memory merupakan ruang lingkup Milestone 5.
>
> [Panduan Milestone 3](milestone-03/README.md) · [Panduan Milestone 4](milestone-04/README.md)

# 1. Latar Belakang

MnemoLib merupakan sistem katalog perpustakaan cerdas berbasis Artificial Intelligence yang membantu civitas akademika **Institut Teknologi Del (IT Del)** menemukan buku atau jurnal berdasarkan potongan ingatan.

Pengguna sering kali hanya mengingat sebagian informasi seperti:

- potongan judul
- karakter cerita
- topik buku
- konteks kejadian
- kata kunci tertentu

Berbeda dengan pencarian katalog konvensional yang membutuhkan keyword lengkap, MnemoLib dirancang untuk memahami informasi parsial pengguna menggunakan pendekatan **Contextual Match** dan **Semantic Search**.

---

# 2. Anggota Kelompok

| Nama | GitHub | Peran di Tim |
|---|---|---|
| Laura Awise Sirumapea | [@lauraawise](https://github.com/lauraawise) | **AI Architect & Model Lead** |
| Desnita Pardosi | [@desnitapardosi](https://github.com/desnitapardosi) | **Data & Knowledge Engineer** |
| Mia Sibuea | [@MiaSibuea](https://github.com/MiaSibuea) | **Integration & Interface Engineer** |

---

# 3. Problem Statement

Masalah utama:

1. Pengguna sulit menemukan buku ketika hanya mengingat sebagian informasi.
2. Sistem pencarian konvensional membutuhkan keyword yang spesifik.
3. Informasi berupa cerita atau konteks sulit digunakan pada pencarian tradisional.
4. Dibutuhkan sistem yang mampu mencari berdasarkan kemiripan makna dengan waktu respon cepat.

---

# 4. Spesifikasi Formal PEAS

PEAS berikut adalah sasaran rancangan awal M1, bukan capaian pengujian M4. Target akurasi, waktu respons, stok dan lokasi rak kampus belum tervalidasi terhadap inventaris IT Del.

| Komponen PEAS | Rincian |
|---|---|
| **Performance Measure (Ukuran Kinerja)** | - **Akurasi Pencarian (*Search Accuracy*)**: ≥85%<br>- **Relevansi Hasil (*Result Relevance*)**<br>- **Waktu Respons (*Response Time*)**: <1,5 detik<br>- **Latensi Penelusuran (*Search Traversal Latency*)**: ≤50 ms<br>- **Kepuasan Pengguna (*User Satisfaction*)** |
| **Environment (Lingkungan)** | Lingkungan Perpustakaan IT Del yang terdiri dari koleksi buku fisik, jurnal ilmiah, metadata koleksi, basis data (*database*) perpustakaan, serta masukan informasi parsial pengguna. |
| **Actuators (Aktuator / Aksi Keluaran)** | Menampilkan hasil pencarian, memberikan rekomendasi buku/jurnal, serta menampilkan nomor rak penyimpanan dan detail metadata koleksi. |
| **Sensors (Sensor / Masukan)** | Masukan teks pengguna berupa potongan ingatan judul, deskripsi cerita, karakter, lokasi kejadian, topik, dan kata kunci pencarian. |


### Klasifikasi Sifat Lingkungan (Russell & Norvig)

1. **Partially Observable (Dapat Diamati Sebagian)**
   - **Artinya:** Sistem tidak memperoleh informasi lingkungan secara utuh/penuh.
   - **Konteks MnemoLib:** Agen hanya menerima potongan ingatan atau informasi samar dari pengguna, bukan informasi bibliografis lengkap (seperti judul persis atau ISBN).

2. **Single Agent (Agen Tunggal)**
   - **Artinya:** Hanya ada satu agen cerdas yang beroperasi di dalam sistem.
   - **Konteks MnemoLib:** MnemoLib bertindak secara mandiri dalam mencari dan memproses data, tanpa ada agen lain yang bersaing (*competitive*) maupun berkoordinasi langsung di lingkungan tersebut.

3. **Stochastic (Stokastik / Mengandung Ketidakpastian)**
   - **Artinya:** Hasil atau keadaan berikutnya tidak dapat dipastikan 100% dari tindakan saat ini saja.
   - **Konteks MnemoLib:** Karena input ingatan pengguna bersifat subjektif dan ambigu, proses pencocokan semantik menghasilkan probabilitas kemiripan, bukan kepastian mutlak.

4. **Sequential (Sekuensial / Berkelanjutan)**
   - **Artinya:** Tindakan saat ini mempengaruhi keputusan atau langkah pada tahap berikutnya.
   - **Konteks MnemoLib:** Proses pencarian dilakukan melalui beberapa tahapan berurutan (mulai dari validasi kueri, ekstraksi konteks, identifikasi elemen cerita, hingga penelusuran katalog).

5. **Dynamic (Dinamis / Berubah-ubah)**
   - **Artinya:** Lingkungan dapat mengalami perubahan sewaktu agen sedang memproses data.
   - **Konteks MnemoLib:** Kondisi koleksi perpustakaan dapat berubah sewaktu-waktu, misalnya ketersediaan buku di rak fisik, status peminjaman, atau pembaruan katalog data.

6. **Discrete (Diskrit / Terbatas dan Terpisah)**
   - **Artinya:** State, persepsi, dan tindakan memiliki nilai-nilai yang terpisah secara tegas (bukan analog/kontinu).
   - **Konteks MnemoLib:** Data buku, nomor rak, ID koleksi, metadata, dan langkah-langkah pencarian memiliki keadaan yang berhingga dan terhitung secara pasti.

---

# 5. Diagram Arsitektur Sistem

### 5.1 Rancangan awal M1

Diagram ini merupakan rancangan konseptual, bukan bukti akses inventaris IT Del.

```mermaid
flowchart TD

subgraph SENSORS["1. Masukan (Sensors)"]
    S1["Kueri Pengguna: Potongan Ingatan / Konteks"]
    S2["Katalog Buku & Metadata Perpustakaan IT Del"]
end

subgraph ENGINE["2. Mesin Pencari MnemoLib"]
    E1["Validasi Kueri & Ekstraksi Makna"]
    E2["Formulasi Ruang Keadaan (X, A, T, G, C)"]
    E3["Pencarian Jalur Optimal UCS (heapq)"]

    S1 --> E1
    S2 --> E2
    E1 --> E2
    E2 --> E3
end

subgraph ACTUATORS["3. Keluaran (Actuators)"]
    A1["Rekomendasi Judul Buku / Jurnal"]
    A2["Informasi Nomor Rak di Perpustakaan IT Del"]
    A3["Sinopsis Singkat & Alasan Rekomendasi"]

    E3 --> A1
    E3 --> A2
    E3 --> A3
end
```

---

### 5.2 Arsitektur terintegrasi M4

```mermaid
flowchart TD
    U["Pengguna / CLI"] --> A["ReAct Agent"]
    A <--> L["Gemini / Google GenAI SDK"]
    L --> Q["Rate limiter, retry, timeout dan logging"]
    A --> V["Validasi JSON / Pydantic"]
    V --> P["plan_search / UCS dan CSP"]
    V --> R["rag_search / Hybrid Retrieval"]
    V --> M["FastMCP Client / STDIO"]
    R <--> C[("ChromaDB / SOP M3")]
    M <--> S["FastMCP Server"]
    S <--> O["Open Library / SQLite resmi jika tersedia"]
    P --> A
    R --> A
    M --> A
    A --> F["Jawaban bersitasi / penolakan aman"]
    A --> T["Trace aksi, observasi dan latensi"]
```

Agen memilih alat berdasarkan input dan observasi, dengan maksimum enam iterasi. Hasil perencanaan UCS/CSP bukan bukti katalog. Klaim faktual menggunakan bukti retrieval atau katalog.

---

# 6. Formulasi Ruang Keadaan Formal (X, A, T, G, C)

Proses pencarian MnemoLib diformulasikan menjadi lima elemen:

## X (State Space)

Kumpulan kondisi sistem:

- `start` : Memulai pencarian.
- `query_received` : Sistem menerima masukan pengguna.
- `identify_title_author` : Mengecek kemungkinan judul atau penulis.
- `extract_context` : Mengekstraksi konteks cerita.
- `identify_story_elements` : Mengidentifikasi tokoh, latar, dan alur.
- `apply_filters` : Penyaringan kategori dan tahun.
- `catalog_lookup` : Pencarian pada database katalog.
- `results_presented` : Goal state ketika hasil ditemukan.

---

## A (Actions)

Aksi yang dilakukan sistem:

- menerima query pengguna
- ekstraksi judul
- ekstraksi konteks
- pemasangan filter
- pencarian katalog
- penyajian hasil rekomendasi

---

## T (Transition Model)

Model perubahan keadaan:

\[
T(s,a) \rightarrow s'
\]

Setiap aksi akan menghasilkan perubahan status baru hingga mencapai kondisi tujuan.

---

## G (Goal Test)

Pencarian berhasil apabila:

- sistem mencapai state `results_presented`
- ditemukan minimal satu koleksi yang relevan

---

## C (Step Cost)

Estimasi bobot graf awal (bukan latensi API terukur):

| Transisi | Cost |
|---|---:|
| start → query_received | 5 ms |
| query_received → identify_title_author | 20 ms |
| query_received → extract_context | 45 ms |
| query_received → apply_filters | 15 ms |
| identify_title_author → catalog_lookup | 30 ms |
| extract_context → identify_story_elements | 20 ms |
| identify_story_elements → catalog_lookup | 50 ms |
| apply_filters → catalog_lookup | 40 ms |
| catalog_lookup → results_presented | 10 ms |

---

# 7. Algoritma Pencarian & Pemecahan Masalah

### 7.1 Milestone 01: Uniform Cost Search (UCS) Baseline
Pada Milestone 01, MnemoLib menggunakan **Uniform Cost Search (UCS)** untuk menentukan jalur keputusan dengan total biaya latensi terendah pada graf ruang keadaan ingatan pengguna.

Implementasi:
```text
src/mnemolib/search/
├── ucs.py
└── mnemolib_graph.py
```

### 7.2 Milestone 02: Constraint Satisfaction Problem (CSP) Solver
Pada Milestone 02, MnemoLib mengimplementasikan **Constraint Satisfaction Problem (CSP)** untuk memecahkan sub-masalah keputusan bisnis terikat batasan (*resource & pipeline activation constraints*).
- **Pemodelan Formal**: $\langle X, D, C \rangle$ dengan batasan uniter (fitur kueri), batasan biner dependensi ($X_3 \implies X_2$), dan batasan global kuota kapasitas.
- **Propagasi Batasan AC-3**: Memangkas domain inkonsisten sebelum dan selama pencarian untuk deteksi dini kegagalan.
- **Backtracking Search dengan MRV**: Heuristik *Minimum Remaining Values* untuk meminimalkan *branching factor*.

Implementasi:
```text
src/mnemolib/search/csp/
├── __init__.py
├── constraints.py
├── ac3.py
├── mrv.py
└── solver.py
```

---

### 7.3 Milestone 03: Enterprise Knowledge Base dan Hybrid Retrieval

- Korpus pengujian: 12 PDF SOP Universitas Riau; 49 chunk pada ingestion yang diamati.
- Word-aware chunking: 140 kata dengan overlap 30 kata.
- Embedding: `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`.
- ChromaDB persisten; hybrid ranking dengan bobot 0,65 semantic, 0,20 lexical dan 0,15 title.
- Ambang relevansi OOD 0,30 merupakan baseline, bukan probabilitas.
- Pada M4, retrieval SOP diperluas menggunakan konteks chunk dari dokumen yang sama tanpa melewati guardrail OOD.

### 7.4 Milestone 04: Enterprise AI Agent (LLM + RAG + MCP)

| Komponen | Implementasi |
|---|---|
| ReAct | Keputusan JSON, action, observation, final answer, maksimum 6 iterasi |
| LLM | SDK resmi `google-genai`; model aktual `gemini-3.5-flash-lite` |
| Symbolic AI | CSP memilih modul, UCS mencari jalur kompatibel |
| RAG | ChromaDB M3, perluasan konteks SOP, evidence ID |
| MCP | FastMCP STDIO, `search_books`, `check_availability` |
| Guardrails | Validasi Pydantic, evidence ID, self-correction, penolakan aman |
| API reliability | Batas lokal 12 RPM / 450 request per 24 jam, serialisasi per instance, retry, timeout dan usage logging |

Panduan T04 menyebut `gemini-2.5-flash`. Model yang benar-benar digunakan dan dilaporkan API pada pengujian adalah `gemini-3.5-flash-lite`. Persetujuan substitusi model oleh dosen belum terkonfirmasi.

### 7.5 Hasil pengujian T04 (12 Desember 2026)

| Skenario | Hasil teramati |
|---|---|
| Unit test seluruh kode final lokal | 53/53 lulus dalam 2,57 detik |
| Self-correction | Query kosong → query alternatif → hasil katalog → jawaban bersitasi |
| UCS/CSP | Jalur konteks dan cerita kompatibel; biaya graf 130 (estimasi) |
| FastMCP live | Dua buku machine learning dari Open Library |
| RAG keanggotaan sebelum perbaikan | Sitasi tersedia, tetapi prosedur tidak terjawab; 16,43 detik |
| RAG keanggotaan setelah perbaikan | Dua percobaan menjawab prosedur dengan chunk 3 dan 4; 36,63 dan 28,39 detik |
| RAG + MCP setelah perbaikan | Dua buku dan prosedur peminjaman; 48,84 detik |
| Usage logging lokal | 14 percobaan API: 13 OK, 1 ERROR; 39.071 token tercatat dari 13 respons |

Hasil ini merupakan pengujian lokal, bukan benchmark rata-rata atau jaminan performa. Suite 53 tes mencakup file validasi MCP yang belum disertakan pada commit implementasi utama `cb75a58`; jumlah tes pada branch dapat berbeda. Review dan penggabungan kontribusi anggota perlu diverifikasi terpisah.

### 7.6 Batasan sistem

- Open Library merupakan katalog publik, bukan inventaris IT Del. Stok dan lokasi rak kampus tidak diketahui tanpa data resmi berizin.
- SOP yang digunakan berasal dari Universitas Riau, bukan SOP IT Del.
- Kecocokan isi buku dengan potongan ingatan belum tentu dapat diverifikasi dari metadata.
- Validasi ID bukti tidak menjamin kebenaran semantik semua klaim; verifikasi tetap diperlukan.
- UI Gradio, streaming dan session memory termasuk M5.

---

# 8. Struktur Repositori

```text
mnemolib/
├── README.md
├── LICENSE
├── pyproject.toml
│
├── docs/
│   ├── milestone-01/
│   │   ├── problem-framing.md
│   │   ├── peas.md
│   │   └── state_space.md
│   └── milestone-02/
│       ├── csp-model.md              # Pemodelan matematis formal X, D, C
│       ├── algorithm.md              # Penjelasan AC-3, MRV & Backtracking
│       ├── testing.md                # Matriks pengujian & kasus ekstrem (21 tests)
│       ├── sensitivity-analysis.md   # Benchmark empiris skala & konvergensi
│       └── integration.md            # Integrasi UCS (M1) -> CSP (M2)
│
├── scripts/
│   ├── benchmark.py                  # Skrip benchmark empiris modul CSP
│   └── benchmark_scaling.py          # Skrip uji skalabilitas (N=8 s.d. 256)
│
├── src/
│   └── mnemolib/
│       ├── __init__.py               # CLI terpadu MnemoLib
│       ├── __main__.py               # Entrypoint modul
│       └── search/
│           ├── __init__.py
│           ├── ucs.py                # Algoritma UCS (Milestone 01)
│           ├── mnemolib_graph.py     # Graf ruang keadaan
│           └── csp/                  # Modul CSP (Milestone 02)
│               ├── __init__.py
│               ├── constraints.py    # Definisi X, D, C & batasan
│               ├── ac3.py            # Propagasi konsistensi busur
│               ├── mrv.py            # Heuristik MRV
│               └── solver.py         # Solver Backtracking terintegrasi
│
├── tests/                           # Pengujian M1–M2
│   ├── test_ucs.py
│   └── test_csp.py
├── milestone-03/
│   ├── ingest.py
│   ├── search.py
│   ├── benchmark.py
│   ├── src/
│   └── README.md
└── milestone-04/
    ├── main.py                      # CLI dan routing alat
    ├── agent_core.py                # ReAct dan evidence
    ├── llm_client.py                # Gemini
    ├── symbolic.py                  # UCS/CSP
    ├── rag_engine.py                # RAG M3
    ├── mcp_server.py                # FastMCP
    ├── mcp_handlers.py              # Validasi alat
    ├── catalog.py                   # API publik / SQLite
    ├── import_catalog.py
    ├── schemas.py                   # Pydantic
    ├── api_usage.py                 # Kuota dan logging
    ├── api_reliability.py           # Retry dan timeout
    ├── data/catalog_template.csv
    ├── tests/
    ├── requirements.txt
    ├── .env.example
    └── README.md
```

---

# 9. Panduan Menjalankan Program

## Clone Repository

```bash
git clone --branch milestone-04 https://github.com/lauraawise/mnemolib.git
cd mnemolib
```

## Install Dependency & Mode Editable

```bash
pip install -e .
# Atau jika menggunakan astral uv:
uv sync
```

## Menjalankan Automated Testing (Pytest)

```bash
pytest -v
# Pengujian UCS dan CSP dari root repository
```

## Menjalankan Analisis Sensitivitas & Benchmark

```bash
python scripts/benchmark_scaling.py
```

## Menjalankan Demo Interaktif (CLI)

```bash
python -m mnemolib
# atau
mnemolib
```

---

## Menjalankan M4 (Windows PowerShell)

Untuk instalasi baru, jalankan dari root repository:

```powershell
cd milestone-04
uv venv --python 3.11
.\.venv\Scripts\Activate.ps1
uv pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

Isi `GEMINI_API_KEY` di `.env` lokal. Jika indeks belum tersedia, siapkan korpus sesuai [panduan M3](milestone-03/README.md), lalu jalankan `python ../milestone-03/ingest.py` dari folder M4. Lewati instalasi dan ingestion apabila sudah tersedia.

```powershell
python -m pytest tests -q
python main.py --mcp-only "machine learning"
python main.py "Bagaimana prosedur menjadi anggota perpustakaan berdasarkan SOP yang tersedia?"
python main.py "Carikan dua buku tentang machine learning dan jelaskan prosedur peminjaman buku berdasarkan SOP yang tersedia."
python api_usage.py
```

Jika embedding sudah di-cache, gunakan `$env:HF_HUB_OFFLINE="1"` bila diperlukan. Gemini dan Open Library tetap membutuhkan internet.

Trace lokal: `milestone-04/logs/agent_trace.jsonl`. Statistik API: `milestone-04/logs/api_usage.sqlite3`. Trace memuat tindakan, observasi, bukti dan latensi, bukan chain-of-thought privat. Jangan commit API key, data privat, virtual environment atau log mentah.

Dokumentasi teknis: [Milestone 4](milestone-04/README.md).

---

# 10. Lisensi

Proyek ini menggunakan **MIT License**.

Hak Cipta (c) 2026 Institut Teknologi Del - Program Studi Sarjana Sistem Informasi.