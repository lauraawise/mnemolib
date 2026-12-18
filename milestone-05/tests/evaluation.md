# Evaluasi RAG, relevansi, dan groundedness

## Metode dan hasil retrieval

Korpus lokal `mnemolib_milestone3_hybrid` berisi 49 chunk dari 12 dokumen. Evaluasi memakai 10 query in-domain dan 5 query OOD. Label Q03 dan Q07 menerima beberapa SOP yang relevan karena pertanyaannya ambigu atau menyebut alternatif secara eksplisit; label multi-dokumen tersimpan di `data/rag_relevance_cases.json`.

| Pemeriksaan | Hasil |
|---|---:|
| Hit@1 setelah penyesuaian bobot | 10/10 |
| Hit@5 | 10/10 |
| Klasifikasi in-domain/OOD | 15/15 |
| Penolakan query OOD | 5/5 |
| Tes RAG, pemetaan sumber, status, dan formatter Milestone 5 | 13/13 lulus |

Bobot hybrid diubah dari 0.65 semantic + 0.20 lexical + 0.15 title menjadi 0.55 + 0.35 + 0.10. Pada label single-document lama, Hit@1 naik dari 7/10 menjadi 9/10; sesudah review relevansi Q03 dan Q07, baseline lama menjadi 9/10 dan bobot baru 10/10. Hasil ini berasal dari himpunan kecil yang sama dan bobot masih provisional—bukan bukti generalisasi atau bobot optimal.

Jalankan retrieval benchmark dari direktori mana pun:

```powershell
$env:HF_HUB_OFFLINE = "1"
D:\mnemolib\milestone-04\.venv\Scripts\python.exe D:\mnemolib\milestone-05\tests\evaluate_retrieval.py
```

Pemeriksaan langsung `prosedur peminjaman buku` menghasilkan status `IN-DOMAIN` dan dokumen teratas `PELAYANAN-PEMINJAMAN-MANUAL.pdf`, chunk 3. Kutipan chunk tersebut mendukung langkah mencari/mengambil buku serta penerimaan buku dan KTM. Ambang OOD tetap 0.30.

## Evaluasi pencarian buku

Lima query publik (`machine learning`, `artificial intelligence`, `database systems`, `python programming`, `information retrieval`) memiliki snapshot ID Open Library yang ditinjau manual dan label relevansi 0–2 di `data/book_search_review.json` (2 = sangat relevan, 1 = terkait, 0 = tidak relevan). Script menghitung macro Precision@5, nDCG@5, dan MRR@5 terhadap snapshot tersebut dengan hasil API terkini:

```powershell
D:\mnemolib\milestone-04\.venv\Scripts\python.exe D:\mnemolib\milestone-05\tests\evaluate_book_search.py
```

Snapshot mencakup hasil seperti *Life 3.0* (terkait, bukan kecocokan judul langsung) dan *Black Hat Python* (terkait Python tetapi fokus khusus keamanan). Open Library adalah katalog publik, bukan inventaris IT Del; metrik ini tidak mengukur ketersediaan kampus dan dapat berubah ketika hasil API berubah.

Pada pengambilan yang diuji, macro Precision@5 adalah 0.92, macro nDCG@5 0.9857, dan macro MRR@5 1.00. Kedua hasil berlabel terkait berada di luar kecocokan utama pada query artificial intelligence dan python programming.

## Groundedness

Fixture review manual `data/groundedness_review.json` memuat dua klaim yang didukung oleh SOP peminjaman chunk 3 dan satu klaim masa peminjaman yang tidak didukung. Ketiga klaim dipetakan terhadap dokumen/chunk yang tepat; klaim tidak didukung tidak diberi ID sitasi. Fixture ini menguji pencocokan ID bukti dan menyimpan contoh penilaian, bukan output live Gemini atau pengukuran otomatis entailment. Evaluasi groundedness untuk jawaban model nyata masih memerlukan jawaban berlabel manusia.

Tes juga memastikan bukti final dibedakan dari hasil retrieval lain, kutipan sumber dirender, dan hanya tautan HTTP/HTTPS yang dijadikan tautan.
