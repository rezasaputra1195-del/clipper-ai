# Clipper AI Backend — Tahap pengembangan

Backend FastAPI untuk pemotongan video MP4 menggunakan FFmpeg. Fitur ini memerlukan server yang menjalankan FFmpeg; GitHub Pages saja tidak dapat memproses video.

## Fitur backend yang sudah ada di kode
- Pemeriksaan kesiapan layanan: `GET /health`
- Satu klip MP4: `POST /clips/process`
- Banyak klip MP4 dari daftar waktu pilihan pengguna: `POST /clips/batch`
- Rasio keluaran 9:16, 4:5, 3:4, dan 1:1.
- Hasil batch dikemas menjadi satu file ZIP berisi MP4.
- File sumber dan file sementara dibersihkan setelah proses.

## Menjalankan di server sendiri
1. Pasang Python 3.11+ dan FFmpeg/FFprobe.
2. Jalankan `pip install -r requirements.txt`.
3. Jalankan `uvicorn app:app --host 0.0.0.0 --port 8000`.

## Endpoint satu klip
Kirim multipart form ke `/clips/process`:
- `video`: file video
- `start_seconds`: waktu mulai dalam detik
- `duration_seconds`: durasi klip, lebih dari 0 hingga 600 detik
- `aspect_ratio`: `9:16`, `4:5`, `3:4`, atau `1:1`

## Endpoint banyak klip
Kirim multipart form ke `/clips/batch`:
- `video`: satu file video sumber
- `segments_json`: daftar JSON berisi objek `start_seconds` dan `duration_seconds`
- `aspect_ratio`: `9:16`, `4:5`, `3:4`, atau `1:1`

Batas batch saat ini: 1–20 klip, maksimal 600 detik per klip, dan total durasi hasil maksimal 1.800 detik (30 menit) per permintaan. Rentang waktu harus berada di dalam durasi video sumber. Endpoint ini belum mencari momen menarik secara otomatis; waktu setiap klip masih ditentukan pengguna.

## Status yang belum tersedia
- Deteksi momen menarik otomatis dengan AI.
- Transkripsi dan subtitle otomatis.
- Pengambilan video langsung dari tautan YouTube/TikTok/Instagram/Facebook/X.
- Antrean pekerjaan untuk video panjang dan pemrosesan latar belakang.
- Integrasi antarmuka web dengan endpoint batch.

## Biaya dan keterbatasan
Kode ini tidak mengaktifkan layanan AI berbayar, langganan, atau API berbayar. Namun, menjalankan backend tetap memerlukan komputer/server yang mendukung FFmpeg. Belum ada server gratis yang dikonfirmasi aktif untuk proyek ini, jadi fitur ekspor belum dapat dipakai dari situs publik sampai backend tersedia. Jangan masukkan kartu pembayaran atau kunci API berbayar untuk mengikuti panduan ini.
