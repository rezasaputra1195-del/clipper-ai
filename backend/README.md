# Clipper AI Backend — Tahap 1

Backend FastAPI untuk pemotongan video MP4 sungguhan menggunakan FFmpeg.

## Fitur yang sudah disiapkan
- Pemeriksaan kesiapan layanan: `GET /health`
- Unggah video dan render klip: `POST /clips/process`
- Pengaturan titik mulai dan durasi klip.
- Format keluaran 9:16, 4:5, 3:4, dan 1:1.
- Ekspor MP4 H.264/AAC yang dapat diunduh.

## Menjalankan di server
1. Pasang Python 3.11+ dan FFmpeg/FFprobe.
2. Jalankan `pip install -r requirements.txt`.
3. Jalankan `uvicorn app:app --host 0.0.0.0 --port 8000`.

## Contoh permintaan
Kirim multipart form ke `/clips/process` dengan:
- `video`: file video
- `start_seconds`: angka detik mulai
- `duration_seconds`: durasi klip (maksimum 600 detik per permintaan)
- `aspect_ratio`: salah satu dari `9:16`, `4:5`, `3:4`, `1:1`

## Batas tahap ini
Tahap ini memotong klip berdasarkan waktu yang diberikan. Deteksi momen menarik otomatis, transkripsi/subtitle, pemilihan banyak klip, dan pengambilan video dari tautan platform belum diimplementasikan. Itu memerlukan layanan AI dan integrasi sumber yang diizinkan. GitHub Pages sendiri tidak menjalankan backend; API perlu ditempatkan di server yang mendukung FFmpeg.
