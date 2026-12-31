
# Evaluasi RAG, Relevansi, dan Groundedness

## 1. Metode dan Hasil Retrieval

Korpus lokal `mnemolib_milestone3_hybrid` berisi 49 chunk dari 12 dokumen. Evaluasi menggunakan 10 query in-domain dan 5 query out-of-domain (OOD).

Label Q03 dan Q07 menerima beberapa SOP yang relevan karena pertanyaannya ambigu atau menyebut alternatif secara eksplisit. Label multi-dokumen tersimpan di `data/rag_relevance_cases.json`.

### 1.1 Hasil Retrieval

| Pemeriksaan | Hasil |
|---|---:|
| Hit@1 setelah penyesuaian bobot | 10/10 |
| Hit@5 | 10/10 |
| Klasifikasi in-domain/OOD | 15/15 |
| Penolakan query OOD | 5/5 |

### 1.2 Penyesuaian Bobot Hybrid Retrieval

Bobot hybrid diubah dari:

- Semantic: 0.65
- Lexical: 0.20
- Title: 0.15

Menjadi:

- Semantic: 0.55
- Lexical: 0.35
- Title: 0.10

Pada label single-document lama, Hit@1 meningkat dari 7/10 menjadi 9/10. Setelah peninjauan relevansi Q03 dan Q07, baseline lama menghasilkan 9/10 dan konfigurasi baru menghasilkan 10/10.

Hasil ini berasal dari himpunan evaluasi yang sama. Bobot masih bersifat provisional dan belum membuktikan generalisasi atau optimalitas pada dataset yang lebih luas.

### 1.3 Menjalankan Retrieval Benchmark

Jalankan perintah berikut dari direktori proyek:

```powershell
$env:HF_HUB_OFFLINE = "1"
D:\mnemolib\milestone-04\.venv\Scripts\python.exe D:\mnemolib\milestone-05\tests\evaluate_retrieval.py
```

Pemeriksaan langsung terhadap query `prosedur peminjaman buku` menghasilkan status `IN-DOMAIN` dan dokumen teratas `PELAYANAN-PEMINJAMAN-MANUAL.pdf`, chunk 3.

Kutipan chunk tersebut mendukung langkah mencari atau mengambil buku serta penerimaan buku dan KTM.

Ambang klasifikasi OOD tetap 0.30.

## 2. Evaluasi Pencarian Buku

### 2.1 Metode Evaluasi

Evaluasi pencarian buku menggunakan lima query publik:

1. `machine learning`
2. `artificial intelligence`
3. `database systems`
4. `python programming`
5. `information retrieval`

Setiap query memiliki snapshot ID Open Library yang ditinjau secara manual dan label relevansi 0–2 di `data/book_search_review.json`.

Keterangan penilaian:

- 2 = sangat relevan.
- 1 = terkait.
- 0 = tidak relevan.

Script evaluasi menghitung macro Precision@5, nDCG@5, dan MRR@5 terhadap snapshot relevansi tersebut dengan hasil API terkini.

### 2.2 Hasil Evaluasi

| Metrik | Hasil |
|---|---:|
| Jumlah query | 5 |
| Macro Precision@5 | 0.92 |
| Macro nDCG@5 | 0.9857 |
| Macro MRR@5 | 1.00 |

Snapshot mencakup hasil seperti *Life 3.0*, yang dinilai terkait tetapi bukan kecocokan judul langsung, serta *Black Hat Python*, yang berkaitan dengan Python tetapi berfokus pada keamanan.

Open Library merupakan katalog publik, bukan inventaris perpustakaan IT Del. Oleh karena itu, metrik ini tidak mengukur ketersediaan buku di kampus.

Kedua hasil yang berlabel terkait berada di luar kecocokan utama pada query `artificial intelligence` dan `python programming`.

Hasil pencarian dapat berubah mengikuti pembaruan data Open Library.

### 2.3 Menjalankan Book Search Evaluation

```powershell
D:\mnemolib\milestone-04\.venv\Scripts\python.exe D:\mnemolib\milestone-05\tests\evaluate_book_search.py
```

## 3. Evaluasi Groundedness

Fixture review manual `data/groundedness_review.json` memuat tiga klaim yang dievaluasi berdasarkan dukungan sumber:

1. Dua klaim didukung oleh SOP peminjaman buku, chunk 3.
2. Satu klaim mengenai masa peminjaman tidak didukung oleh sumber.

Ketiga klaim dipetakan terhadap dokumen dan chunk yang tepat. Klaim yang tidak didukung tidak diberikan ID sitasi.

Fixture ini menguji pencocokan ID bukti dan menyimpan contoh penilaian. Pengujian tersebut bukan output live Gemini dan bukan pengukuran otomatis entailment.

Evaluasi groundedness terhadap jawaban model nyata masih memerlukan jawaban yang diberi label oleh manusia.

Pengujian juga memastikan bahwa:

- Bukti final dibedakan dari hasil retrieval lainnya.
- Kutipan sumber ditampilkan dalam jawaban.
- Hanya tautan HTTP/HTTPS yang dijadikan tautan.
- Klaim final harus menggunakan ID bukti yang valid.

## 4. Automated Testing Milestone 5

Pengujian otomatis dilakukan menggunakan pytest terhadap seluruh test suite Milestone 5.

Perintah pengujian:

```powershell
python -m pytest milestone-05/tests -q
```

Hasil pengujian terbaru:

| Metrik | Hasil |
|---|---:|
| Total pengujian | 43 |
| Passed | 43 |
| Failed | 0 |
| Waktu eksekusi | 19.69 detik |

<PRIVATE_PERSON> seluruh 43 pengujian berhasil dijalankan tanpa kegagalan.

Cakupan pengujian meliputi:

- Backend integration.
- Conversation memory.
- RAG source mapping.
- Session management.
- Native streaming.
- Status dan formatter.
- Validasi bukti dan penanganan respons.

Pengujian ini menunjukkan bahwa komponen yang tercakup dalam test suite dapat berjalan sesuai dengan skenario pengujian yang telah ditentukan.

## 5. Evaluasi Conversation Memory dan Session Management

Milestone 5 mengimplementasikan conversation memory untuk mempertahankan konteks percakapan pengguna pada beberapa giliran interaksi.

Implementasi menggunakan batas default enam giliran percakapan dan maksimum 4.000 karakter konteks.

Mekanisme yang diterapkan meliputi:

1. Penyimpanan riwayat percakapan.
2. Pembatasan jumlah giliran percakapan.
3. Pembatasan ukuran konteks.
4. Sanitasi teks dan penyaringan informasi sensitif.
5. Penyimpanan referensi entitas dari hasil tool.
6. Pemisahan memori antarsesi.
7. Penghapusan riwayat melalui reset sesi.

Session management menggunakan identitas sesi untuk memisahkan konteks setiap percakapan.

Sistem juga menerapkan batas jumlah sesi dan waktu kedaluwarsa sesi yang tidak aktif.

Pengujian automated mencakup pengelolaan sesi, isolasi riwayat, reset percakapan, serta penanganan permintaan yang masih berjalan ketika sesi direset.

## 6. Evaluasi Out-of-Domain

Evaluasi OOD dilakukan untuk memastikan sistem dapat mengenali pertanyaan yang tidak memiliki dukungan dalam korpus atau berada di luar cakupan layanan perpustakaan.

Hasil benchmark menunjukkan:

| Pemeriksaan | Hasil |
|---|---:|
| Query OOD | 5 |
| Query berhasil ditolak | 5 |
| Tingkat penolakan | 100% |

Salah satu pengujian manual menggunakan pertanyaan:

`Bagaimana prosedur pengajuan beasiswa mahasiswa?`

Sistem memberikan respons:

"Maaf, informasi yang diperlukan belum ditemukan atau pertanyaan di luar cakupan perpustakaan."

Sistem tidak menghasilkan klaim atau sitasi yang tidak didukung bukti.

Hasil ini menunjukkan bahwa sistem dapat menolak pertanyaan di luar cakupan berdasarkan skenario evaluasi yang digunakan.

## 7. Kesimpulan Evaluasi

Berdasarkan pengujian Milestone 5, diperoleh hasil sebagai berikut:

1. Sebanyak 43 pengujian otomatis berhasil dijalankan.
2. Retrieval RAG memperoleh Hit@1 sebesar 10/10.
3. Retrieval RAG memperoleh Hit@5 sebesar 10/10.
4. Seluruh lima query OOD berhasil ditolak.
5. Pencarian buku memperoleh Macro Precision@5 sebesar 0.92.
6. Pencarian buku memperoleh Macro nDCG@5 sebesar 0.9857.
7. Pencarian buku memperoleh Macro MRR@5 sebesar 1.00.
8. Fixture groundedness berhasil menguji pemetaan klaim terhadap bukti.
9. Conversation memory dan session management tercakup dalam pengujian otomatis.

Secara keseluruhan, hasil evaluasi menunjukkan bahwa implementasi Milestone 5 memenuhi skenario pengujian yang telah ditetapkan.

Namun, hasil tersebut masih terbatas pada ukuran dataset, snapshot relevansi, fixture, dan skenario pengujian yang digunakan. Evaluasi lebih luas tetap diperlukan untuk mengukur generalisasi sistem terhadap variasi pertanyaan pengguna dan kondisi penggunaan nyata.
