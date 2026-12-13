#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

REPO_URL="https://github.com/rezasaputra1195-del/clipper-ai.git"
BRANCH="pengembangan-clipper-ai"
PROJECT_DIR="$HOME/clipper-ai"

if ! command -v pkg >/dev/null 2>&1; then
  echo "Skrip ini khusus untuk Termux di Android."
  exit 1
fi

echo "Memasang Python, FFmpeg, dan Git (gratis)..."
pkg update -y
pkg install -y python ffmpeg git

if [ -d "$PROJECT_DIR/.git" ]; then
  echo "Memperbarui Clipper AI..."
  git -C "$PROJECT_DIR" fetch --depth 1 origin "$BRANCH"
  git -C "$PROJECT_DIR" checkout "$BRANCH"
  git -C "$PROJECT_DIR" reset --hard "origin/$BRANCH"
else
  echo "Mengunduh Clipper AI..."
  git clone --depth 1 --branch "$BRANCH" "$REPO_URL" "$PROJECT_DIR"
fi

echo "Memasang paket backend ringan untuk Android..."
python -m pip install --no-cache-dir --extra-index-url https://termux-user-repository.github.io/pypi/ -r "$PROJECT_DIR/backend/requirements-termux.txt"

echo
echo "Pemasangan selesai."
echo "Untuk menjalankan Clipper AI, ketik:"
echo "bash ~/clipper-ai/android/start-termux.sh"
