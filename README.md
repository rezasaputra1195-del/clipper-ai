# Clipper AI

Clipper AI adalah proyek studio kliping video yang sedang dikembangkan. Antarmuka web dapat dibuka melalui browser dan dipasang sebagai PWA, tetapi pemrosesan serta ekspor MP4 saat ini masih membutuhkan backend yang menjalankan FFmpeg.

## Status saat ini

**Belum siap digunakan untuk memproses video dari situs publik.** GitHub Pages hanya menyajikan file website statis dan tidak menjalankan backend FFmpeg.

Yang sudah tersedia di kode:
- Unggah video lokal dan pratinjau.
- Pengaturan waktu mulai dan durasi klip (15–600 detik).
- Pembagian klip manual atau berurutan, maksimal 20 klip dan maksimal 2 jam total hasil.
- Pilihan rasio 9:16, 4:5, 3:4, dan 1:1 serta posisi crop atas/tengah/bawah.
- Pemrosesan MP4 satu klip dan ekspor batch ZIP melalui backend.
- Dukungan subtitle SRT pada ekspor batch, termasuk pilihan trek atau subtitle permanen (memerlukan FFmpeg dengan libass).
- Saran momen, hook, caption, dan hashtag dari subtitle menggunakan heuristik teks.

## Yang belum tersedia

- Backend publik gratis yang sudah aktif dan teruji.
- Pemrosesan MP4 langsung di browser Android tanpa backend.
- Deteksi momen menarik dengan model AI semantik. Saran momen saat ini adalah heuristik subtitle, bukan pemahaman AI.
- Transkripsi otomatis pada server publik. Endpoint transkripsi membutuhkan Faster-Whisper dan model yang dipasang di backend.
- Impor langsung video dari tautan YouTube, TikTok, Instagram, Facebook, atau X.
- Antrean pekerjaan untuk video berdurasi panjang.

## Cara menggunakan saat ini

Website dapat dibuka dari browser dan ditambahkan ke layar utama melalui fitur PWA. Namun, tombol pemrosesan dan ekspor membutuhkan alamat backend yang aktif. Jangan menganggap pemasangan PWA berarti pemrosesan video sudah tersedia secara offline.

Panduan Termux tidak lagi menjadi langkah yang disarankan untuk pengguna proyek ini. Tidak perlu menginstal Termux atau aplikasi terminal lain untuk mengikuti pengembangan.

## Batasan teknis dan biaya

Pengembangan repositori ini tidak memerlukan API AI berbayar, langganan, kartu pembayaran, atau uji coba berbayar. Meski demikian, pemrosesan video tetap memerlukan sumber daya komputasi.

Pemrosesan di browser menggunakan WebAssembly bukan pengganti yang setara untuk FFmpeg native pada perangkat lemah: dokumentasi ffmpeg.wasm mencatat performa yang jauh lebih lambat daripada FFmpeg native dan batas ukuran input WebAssembly. Karena itu, pemrosesan video 1–2 jam langsung di browser Android belum dapat dijanjikan aman atau stabil. Lihat [hasil pengukuran performa ffmpeg.wasm](https://github.com/ffmpegwasm/ffmpeg.wasm/blob/main/apps/website/docs/performance.md) dan [FAQ ffmpeg.wasm](https://github.com/ffmpegwasm/ffmpeg.wasm/blob/main/apps/website/docs/faq.md).

Tidak ada layanan hosting gratis yang diklaim aktif sebelum benar-benar diuji. Jangan memasukkan kartu pembayaran atau mengaktifkan uji coba berbayar untuk proyek ini.

## Pengujian

Pengujian otomatis backend dijalankan melalui GitHub Actions pada cabang pengembangan. Pengujian tersebut memeriksa logika dan validasi, bukan pengujian render video nyata di HP Android.

## Pengembangan

- Cabang pengembangan: `pengembangan-clipper-ai`
- Perubahan tidak digabungkan ke `main` tanpa persetujuan pengguna.
- Lihat [panduan backend](backend/README.md) untuk endpoint, kebutuhan FFmpeg, dan detail pengujian.
