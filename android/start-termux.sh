#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

PROJECT_DIR="$HOME/clipper-ai"
if [ ! -f "$PROJECT_DIR/backend/app.py" ]; then
  echo "Folder Clipper AI belum ditemukan. Jalankan setup-termux.sh terlebih dahulu."
  exit 1
fi

if ! command -v ffmpeg >/dev/null 2>&1 || ! command -v ffprobe >/dev/null 2>&1; then
  echo "FFmpeg belum terpasang. Jalankan setup-termux.sh terlebih dahulu."
  exit 1
fi

export CLIPPER_WORK_DIR="$HOME/clipper-ai-data"
export CLIPPER_PROCESS_TIMEOUT_SECONDS="14400"
export CLIPPER_FFMPEG_PRESET="ultrafast"
cd "$PROJECT_DIR/backend"
echo "Clipper AI berjalan di http://127.0.0.1:8000"
echo "Biarkan Termux tetap terbuka saat video diproses."
echo "Tekan CTRL+C untuk menghentikan server."
exec python -m uvicorn app:app --host 127.0.0.1 --port 8000 --timeout-keep-alive 60
