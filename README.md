# AutoClip AI Video Editor

Editor video berbasis web yang dirancang untuk digunakan dari browser Android.

## Fitur yang tersedia pada cabang pengembangan
- Pratinjau video lokal.
- Pilihan hook berdasarkan topik yang dimasukkan (template, bukan analisis AI).
- Pengaturan durasi, jumlah klip, rasio 9:16 / 16:9 / 1:1 / 4:5, dan resolusi.
- Pemotongan video menjadi beberapa bagian berurutan di browser.
- Ekspor hasil klip dalam format WebM.
- Overlay teks hook dan teks subtitle yang diketik pengguna.
- Pembuatan caption sederhana.

## Cara mencoba
1. Buka `index.html` melalui hosting web statis yang mendukung HTTPS.
2. Gunakan Chrome Android versi terbaru.
3. Pilih video dari perangkat.
4. Atur durasi dan rasio, lalu tekan **Mulai potong & ekspor video**.
5. Tunggu proses selesai dan simpan setiap klip WebM.

## Batasan penting
Fitur potong dan ekspor menggunakan MediaRecorder dan Canvas di browser. Untuk video panjang atau resolusi tinggi, proses dapat berat dan browser bisa menghentikan tab. Mulailah dengan video pendek dan resolusi 720p.

Belum tersedia: analisis isi video oleh AI, deteksi momen terbaik, transkripsi subtitle otomatis dari audio, pengambilan video langsung dari tautan platform, transisi yang dirender ke file, ekspor MP4, akun pengguna, dan penyimpanan cloud. Fitur-fitur tersebut memerlukan backend, layanan AI, dan pengujian/deployment tambahan.

**Status:** prototipe web dalam pengembangan; belum dinyatakan siap produksi atau sudah online.
