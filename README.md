# Clipper AI

Aplikasi pemotong video MP4 yang dapat dijalankan langsung di Android menggunakan Termux + FFmpeg, tanpa server cloud berbayar.

## Menjalankan di HP Android

1. Instal Termux dari [sumber resmi Termux](https://github.com/termux/termux-app#installation) (F-Droid atau GitHub; hindari versi lama Play Store).
2. Buka Termux, lalu tempel perintah ini:

```bash
pkg update -y && pkg install -y curl && curl -fsSL https://raw.githubusercontent.com/rezasaputra1195-del/clipper-ai/pengembangan-clipper-ai/android/setup-termux.sh | bash
```

3. Setelah selesai, jalankan:

```bash
bash ~/clipper-ai/android/start-termux.sh
```

4. Biarkan Termux tetap terbuka. Buka Chrome dan kunjungi **http://127.0.0.1:8000**.
5. Server lokal akan terdeteksi otomatis. Pilih video dari HP dan buat klip. Setiap klip minimal 15 menit.
6. Tekan **Pasang di HP** untuk menambahkan aplikasi ke layar utama.

## Fitur kode saat ini

- Unggah video MP4/MOV/MKV/WebM dari penyimpanan HP.
- Ekspor satu klip MP4 atau beberapa klip sekaligus dalam ZIP.
- Durasi setiap klip minimal 15 menit, maksimal 2 jam; total ekspor batch maksimal 2 jam.
- Rasio 9:16, 4:5, 3:4, dan 1:1; posisi crop atas/tengah/bawah.
- Subtitle SRT dapat disertakan pada ekspor batch; subtitle bakar memerlukan FFmpeg dengan libass.
- Transkripsi suara opsional dengan Faster-Whisper perlu instalasi model tambahan.

## Keterbatasan yang perlu diketahui

- Saran momen dan hook/caption/hashtag masih memakai heuristik subtitle, belum AI semantik.
- Impor langsung dari tautan YouTube/TikTok/Instagram/Facebook/X belum tersedia. Gunakan file video yang kamu miliki atau berhak olah.
- Pemrosesan video panjang di HP dapat lambat, menghangatkan perangkat, dan memerlukan ruang penyimpanan besar. Android dapat menghentikan proses jika Termux ditutup atau dibatasi baterainya.
- GitHub Pages hanya menyajikan website; untuk ekspor, jalankan backend lokal dengan Termux seperti petunjuk di atas.

Tidak diperlukan kartu pembayaran, server cloud berbayar, API key, atau langganan untuk menjalankan mode lokal. Lihat [panduan backend](backend/README.md) untuk detail dan pengujian.
