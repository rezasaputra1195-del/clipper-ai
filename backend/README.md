# Clipper AI Backend — Tahap pengembangan

Backend FastAPI untuk pemotongan video MP4 menggunakan FFmpeg. Fitur ini memerlukan server yang menjalankan FFmpeg; GitHub Pages saja tidak dapat memproses dan mengekspor video.

## Fitur yang sudah tersedia di kode

- Pemeriksaan kesiapan layanan: `GET /health`, termasuk status FFmpeg/FFprobe, paket transkripsi opsional, batas unggahan, dan batas pemrosesan.
- Saran rentang klip dari subtitle SRT melalui `POST /clips/suggest`, memakai heuristik transparan yang menilai kata kunci, batas kalimat, kesinambungan dialog, pola tanya-jawab, peralihan topik, cerita pribadi, dan ungkapan emosi.
- Pembuatan saran hook, caption, dan hashtag untuk setiap rentang klip langsung dari teks subtitle yang masuk ke endpoint saran; hasil ditampilkan di frontend dan dapat disalin.
- Endpoint opsional `POST /clips/transcribe` untuk membuat file SRT bahasa Indonesia dari suara video memakai Faster-Whisper (model Whisper tiny, CPU/int8).
- Pemotongan satu klip MP4: `POST /clips/process`.
- Pemotongan beberapa klip MP4 dari rentang waktu pilihan pengguna: `POST /clips/batch`.
- Rasio keluaran 9:16, 4:5, 3:4, dan 1:1.
- Posisi crop manual `atas`, `tengah` (default), atau `bawah` untuk memilih bagian vertikal yang dipertahankan saat mengubah rasio.
- Hasil batch dikemas menjadi satu file ZIP berisi MP4.
- Ekspor batch dapat menyertakan trek subtitle yang dapat diaktifkan atau membakar subtitle langsung ke gambar video. Mode bakar mendukung pilihan ukuran, posisi, dan warna serta memerlukan FFmpeg dengan filter libass.
- Antarmuka web sudah memiliki pilihan klip tunggal dan batch, pengaturan jumlah klip serta durasi, pembagian rentang waktu berurutan (termasuk opsi membuat sebanyak mungkin sesuai durasi pilihan), dan unduhan ZIP.
- File sumber dan file sementara dibersihkan setelah proses.
- Validasi waktu menolak nilai angka yang tidak valid.
- CORS memiliki daftar asal bawaan terbatas; sesuaikan `CLIPPER_CORS_ORIGINS` untuk domain frontend yang dipercaya.
- Frontend menyimpan alamat API backend secara lokal di browser perangkat agar pengguna HP tidak perlu memasukkannya ulang; tersedia tombol untuk menghapus alamat tersimpan.

Pembagian waktu otomatis saat ini hanya membuat rentang berurutan dari awal video berdasarkan jumlah dan durasi yang dipilih. Fitur ini **bukan** deteksi momen menarik dengan AI.

## Pengujian otomatis

Dari folder `backend`, pasang dependensi utama lalu jalankan:

```bash
pip install -r requirements.txt
python -m unittest discover -s tests -v
```

Terdapat 21 kasus uji logika: 3 untuk filter crop dan rasio keluaran, 9 untuk parsing SRT, validasi timestamp, pemformatan waktu, penilaian konteks dialog, pembuatan hook/caption/hashtag, ekspor subtitle ASS, dan pembatasan saran klip, serta 6 untuk validasi daftar klip batch (tipe angka, nilai non-finite, jumlah klip, rentang durasi, dan batas total keluaran). Kasus uji ini belum mencakup pengujian render video penuh atau pengujian endpoint pada server produksi.

## Pemasangan di HP Android

Antarmuka web menyediakan manifest aplikasi dan service worker agar dapat ditambahkan ke layar utama melalui browser yang mendukung PWA. Buka situs melalui HTTPS, lalu gunakan tombol **Pasang di HP** atau menu browser **Tambahkan ke layar utama / Instal aplikasi**.

Service worker hanya menyimpan shell antarmuka (HTML, manifest, dan ikon) agar halaman dapat dibuka kembali. Video pengguna, hasil ekspor, permintaan API, dan file besar tidak disimpan ke cache. Mode offline tidak dapat menjalankan pemrosesan MP4 atau transkripsi karena keduanya memerlukan backend aktif.

## Menjalankan di server sendiri

1. Pasang Python 3.11+ dan FFmpeg/FFprobe.
2. Jalankan `pip install -r requirements.txt`.
3. Jalankan `uvicorn app:app --host 0.0.0.0 --port 8000`.

## Endpoint satu klip

Kirim multipart form ke `/clips/process`:

- `video`: file video.
- `start_seconds`: waktu mulai dalam detik.
- `duration_seconds`: durasi klip minimal 900 detik (15 menit) dan maksimal 7.200 detik (2 jam).
- `aspect_ratio`: `9:16`, `4:5`, `3:4`, atau `1:1`.
- `crop_position`: `atas`, `tengah`, atau `bawah` (default tengah).

Endpoint satu klip belum menerima opsi subtitle. Untuk ekspor dengan trek subtitle atau subtitle permanen, gunakan endpoint batch `/clips/batch`.

## Endpoint banyak klip

Kirim multipart form ke `/clips/batch`:

- `video`: satu file video sumber.
- `segments_json`: daftar JSON berisi objek `start_seconds` dan `duration_seconds`.
- `crop_position`: `atas`, `tengah`, atau `bawah` (default tengah).
- `aspect_ratio`: `9:16`, `4:5`, `3:4`, atau `1:1`.

Batas batch saat ini: 1–20 klip, minimal 900 detik (15 menit) dan maksimal 7.200 detik (2 jam) per klip, serta total durasi hasil maksimal 7.200 detik (2 jam) per permintaan. Rentang waktu harus berada di dalam durasi video sumber. File subtitle opsional harus berformat SRT UTF-8 dan maksimal 10 MB. Mode trek dapat diaktifkan pada pemutar yang mendukung; mode burn menempelkan teks ke gambar dan memerlukan FFmpeg dengan libass. Mode burn tersedia pada ekspor batch ZIP.

## Transkripsi otomatis opsional

Fitur ini tidak ikut memasang model berat pada instalasi backend standar. Untuk mengaktifkannya, pasang dependensi opsional dengan `pip install -r requirements-transcription.txt`. Endpoint `/clips/transcribe` mengekstrak audio dengan FFmpeg, lalu memakai Faster-Whisper open-source dengan model `tiny` di CPU (`int8`) dan bahasa Indonesia. Model akan diunduh saat pertama kali digunakan; server memerlukan koneksi internet pada pemakaian pertama dan ruang penyimpanan untuk model. Ubah model melalui `CLIPPER_WHISPER_MODEL` bila server memiliki sumber daya memadai.

Transkripsi video dibatasi maksimal 2 jam dan ukuran unggahan mengikuti `CLIPPER_MAX_UPLOAD_BYTES`. Pemrosesan video panjang dapat memakan waktu lama dan membutuhkan RAM/CPU serta ruang disk yang cukup. Model tiny lebih ringan tetapi hasil bahasa Indonesia bisa keliru; selalu periksa subtitle. Ini tidak memakai API AI berbayar, tetapi penggunaan server tetap membutuhkan sumber daya komputasi.

## Saran momen dari subtitle (eksperimental)

Kirim `subtitles` (SRT UTF-8), `video_duration`, `clip_duration`, dan `max_clips` ke `POST /clips/suggest`. Backend menilai jendela dialog dengan beberapa sinyal: kata kunci/angka/tanda baca, kalimat yang selesai, dialog yang berkesinambungan, pola tanya-jawab, peralihan atau penjelasan topik, cerita pribadi, dan ungkapan emosi. Setiap saran menyertakan `score`, `reasons`, cuplikan teks, dan objek `content` berisi `hook`, `caption`, `hashtags`, serta catatan pemeriksaan. Hook dipilih dari kalimat dalam transkrip klip; caption mengambil kalimat dari bagian yang sama; hashtag berasal dari kata bermakna yang ditemukan pada transkrip. Awal klip disejajarkan ke batas subtitle untuk mengurangi pemotongan di tengah kalimat. Frontend menampilkan hasil per klip dan menyediakan tombol salin.

Penting: ini masih **heuristik berbasis teks subtitle, bukan AI semantik**. Hook/caption/hashtag adalah saran berbasis kata-kata yang benar-benar muncul di transkrip, bukan ringkasan yang memahami makna secara mendalam. Sistem belum memahami intonasi suara, ekspresi wajah, atau kualitas visual. Periksa ejaan, nama, konteks, dan waktu klip sebelum dipublikasikan.

## Belum tersedia

- Deteksi momen menarik dengan model AI yang memahami konteks audio/video.
- Transkripsi otomatis belum tersedia pada server publik; endpoint opsional hanya bekerja setelah dependensi Whisper dipasang di server backend.
- Pengambilan video langsung dari tautan YouTube/TikTok/Instagram/Facebook/X.
- Antrean pekerjaan dan pemrosesan latar belakang untuk video panjang.
- Server backend publik yang sudah aktif untuk menerima dan memproses unggahan.

## Biaya dan keterbatasan

Kode ini tidak mengaktifkan layanan AI berbayar, langganan, atau API berbayar. Namun, menjalankan backend tetap memerlukan komputer/server yang mendukung FFmpeg. Belum ada server gratis yang dikonfirmasi aktif untuk proyek ini, jadi fitur ekspor belum dapat dipakai dari situs publik sampai backend tersedia.

Jangan masukkan kartu pembayaran, memulai uji coba berbayar, atau menambahkan kunci API berbayar untuk mengikuti panduan ini. Pengembangan repositori tetap dilakukan tanpa biaya.


### Pratinjau dan keterbacaan subtitle
- Antarmuka menampilkan pratinjau subtitle yang mengikuti pilihan ukuran, posisi, dan warna.
- Teks ASS dibungkus menjadi baris lebih pendek dan tidak lagi dibatasi hanya tiga baris, agar kata-kata pada cue panjang tidak sengaja dibuang.
- Pratinjau adalah gambaran visual; hasil akhir tetap bergantung pada resolusi video dan dukungan font/rendering FFmpeg.


## Menjalankan Clipper AI langsung di Android (tanpa biaya server)

Mode Android menjalankan antarmuka dan FFmpeg pada HP yang sama. Tidak membutuhkan server cloud, kartu pembayaran, API key, atau layanan AI berbayar. Performa bergantung pada prosesor, RAM, baterai, dan ruang kosong HP; video panjang dapat memerlukan waktu lama.

1. Pasang Termux dari F-Droid atau sumber resmi Termux. Jangan gunakan versi lama dari Play Store.
2. Buka Termux dan jalankan:

```bash
pkg update -y && pkg install -y curl && curl -fsSL https://raw.githubusercontent.com/rezasaputra1195-del/clipper-ai/pengembangan-clipper-ai/android/setup-termux.sh | bash
```

3. Setelah instalasi selesai, jalankan:

```bash
bash ~/clipper-ai/android/start-termux.sh
```

4. Biarkan Termux terbuka. Di Chrome HP, buka **http://127.0.0.1:8000**.
5. Status server akan diperiksa ke alamat lokal secara otomatis. Pilih video dari HP dan gunakan fitur ekspor.
6. Gunakan tombol **Pasang di HP** untuk menambahkan antarmuka lokal ke layar utama.

Server hanya mendengarkan pada 127.0.0.1 (HP itu sendiri), bukan pada jaringan publik. File sementara disimpan di folder privat Termux. Hasil MP4/ZIP diunduh melalui browser.

**Perhatian:** jangan tutup Termux saat pemrosesan berlangsung. Android dapat menghentikan proses latar belakang; bila perlu, atur baterai Termux ke penggunaan tanpa pembatasan. Sisakan ruang penyimpanan yang cukup. Coba dahulu video 15 menit sebelum video 1–2 jam. Tautan YouTube/TikTok/Instagram/Facebook belum dapat diimpor langsung; unggah file video yang sudah tersimpan dan memang boleh kamu olah.
