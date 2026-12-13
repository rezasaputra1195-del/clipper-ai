"""Telegram interface for Clipper AI.

The bot uses the local FastAPI endpoints in app.py. Set CLIPPER_TELEGRAM_BOT_TOKEN
as a deployment secret; never commit the token to source control.
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import tempfile
from pathlib import Path

import httpx
from telegram import Update
from telegram.ext import Application, ApplicationBuilder, CommandHandler, ContextTypes, MessageHandler, filters

TOKEN = os.getenv("CLIPPER_TELEGRAM_BOT_TOKEN", "").strip()
PORT = os.getenv("PORT", "8000")
API = f"http://127.0.0.1:{PORT}"
TELEGRAM_DOWNLOAD_LIMIT = 19 * 1024 * 1024
TELEGRAM_SEND_LIMIT = 49 * 1024 * 1024
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}
RATIOS = {"9:16", "4:5", "3:4", "1:1"}


def settings(context: ContextTypes.DEFAULT_TYPE) -> dict:
    return context.chat_data.setdefault("clipper", {
        "duration": 60, "count": 5, "ratio": "9:16"
    })


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "Halo! Ini Clipper AI Bot.\n\n"
        "Kirim video sebagai FILE atau VIDEO (maksimal 19 MB untuk versi awal). "
        "Bot akan mencoba membuat beberapa klip berdasarkan transkrip percakapan.\n\n"
        "Pengaturan:\n"
        "/durasi 60 — durasi tiap klip (15–600 detik)\n"
        "/jumlah 5 — jumlah klip (1–20)\n"
        "/format 9:16 — pilihan 9:16, 4:5, 3:4, 1:1\n"
        "/pengaturan — lihat pengaturan saat ini\n\n"
        "Catatan: pemilihan momen saat ini memakai penilaian subtitle berbasis aturan, "
        "belum AI pemahaman video."
    )


async def show_settings(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    s = settings(context)
    await update.message.reply_text(
        f"Durasi klip: {s['duration']} detik\n"
        f"Jumlah maksimal: {s['count']}\nFormat: {s['ratio']}"
    )


async def set_duration(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        value = int(context.args[0])
        if not 15 <= value <= 600:
            raise ValueError
    except (IndexError, ValueError):
        await update.message.reply_text("Gunakan /durasi 60 (15 sampai 600 detik).")
        return
    settings(context)["duration"] = value
    await update.message.reply_text(f"Durasi klip diatur menjadi {value} detik.")


async def set_count(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        value = int(context.args[0])
        if not 1 <= value <= 20:
            raise ValueError
    except (IndexError, ValueError):
        await update.message.reply_text("Gunakan /jumlah 5 (1 sampai 20 klip).")
        return
    settings(context)["count"] = value
    await update.message.reply_text(f"Jumlah maksimal klip diatur menjadi {value}.")


async def set_ratio(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    value = context.args[0] if context.args else ""
    if value not in RATIOS:
        await update.message.reply_text("Gunakan /format 9:16, 4:5, 3:4, atau 1:1.")
        return
    settings(context)["ratio"] = value
    await update.message.reply_text(f"Format video diatur menjadi {value}.")


async def probe_duration(path: str) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", path],
        capture_output=True, text=True, timeout=90, check=False,
    )
    if result.returncode != 0:
        raise ValueError("Video tidak dapat dibaca.")
    duration = float(result.stdout.strip())
    if duration <= 0:
        raise ValueError("Durasi video tidak valid.")
    return duration


async def receive_video(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    media = message.video or message.document
    if not media:
        return
    filename = getattr(media, "file_name", None) or "video.mp4"
    suffix = Path(filename).suffix.lower()
    if message.video:
        suffix = ".mp4"
    if suffix not in VIDEO_EXTENSIONS:
        await message.reply_text("Format belum didukung. Kirim MP4, MOV, M4V, WEBM, atau MKV.")
        return
    if media.file_size and media.file_size > TELEGRAM_DOWNLOAD_LIMIT:
        await message.reply_text(
            "Ukuran file melebihi batas versi awal bot (19 MB). "
            "Telegram Bot API standar membatasi unduhan file bot. "
            "Video panjang/besar belum bisa diproses lewat bot ini."
        )
        return

    status = await message.reply_text("Video diterima. Saya sedang memeriksa file…")
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            temp_path = tmp.name
        telegram_file = await media.get_file()
        await telegram_file.download_to_drive(custom_path=temp_path)
        duration = await probe_duration(temp_path)
        if duration > 2 * 3600:
            await status.edit_text("Durasi video lebih dari 2 jam. Batas versi awal bot adalah 2 jam.")
            return

        s = settings(context)
        await status.edit_text("Video terbaca. Membuat transkrip bahasa Indonesia…")
        timeout = httpx.Timeout(4 * 60 * 60, connect=30)
        async with httpx.AsyncClient(timeout=timeout) as client:
            with open(temp_path, "rb") as source:
                transcribe = await client.post(
                    f"{API}/clips/transcribe",
                    files={"video": (Path(filename).name, source, "application/octet-stream")},
                )
            if transcribe.status_code != 200:
                detail = transcribe.json().get("detail", "Transkripsi belum tersedia di server.")
                await status.edit_text(f"Belum bisa membuat klip otomatis: {detail}")
                return
            transcript = transcribe.json()["srt"]
            await status.edit_text("Transkrip selesai. Mencari bagian percakapan yang menarik…")
            suggestion = await client.post(
                f"{API}/clips/suggest",
                data={
                    "video_duration": str(duration),
                    "clip_duration": str(s["duration"]),
                    "max_clips": str(s["count"]),
                },
                files={"subtitles": ("transcript.srt", transcript.encode("utf-8"), "application/x-subrip")},
            )
            if suggestion.status_code != 200:
                await status.edit_text("Gagal menganalisis subtitle. Coba video lain yang audionya jelas.")
                return
            clips = suggestion.json().get("suggestions", [])
            if not clips:
                await status.edit_text("Belum ditemukan bagian percakapan yang cocok untuk dijadikan klip.")
                return

            await status.edit_text(f"Ditemukan {len(clips)} calon klip. Sedang merender video…")
            batch = await client.post(
                f"{API}/clips/batch",
                data={
                    "segments_json": json.dumps(clips),
                    "aspect_ratio": s["ratio"],
                    "crop_position": "tengah",
                    "subtitle_mode": "burn",
                    "subtitle_font_size": "42",
                    "subtitle_position": "bawah",
                    "subtitle_color": "putih",
                },
                files={
                    "video": (Path(filename).name, open(temp_path, "rb"), "application/octet-stream"),
                    "subtitles": ("transcript.srt", transcript.encode("utf-8"), "application/x-subrip"),
                },
            )
            if batch.status_code != 200:
                try:
                    detail = batch.json().get("detail", "Proses render gagal.")
                except Exception:
                    detail = "Proses render gagal."
                await status.edit_text(f"Gagal membuat video: {detail}")
                return
            archive = batch.content
            if len(archive) > TELEGRAM_SEND_LIMIT:
                await status.edit_text(
                    "Klip berhasil dibuat, tetapi ukuran paket hasil melebihi batas kirim Telegram (49 MB). "
                    "Kurangi jumlah klip atau durasinya."
                )
                return
            await status.edit_text("Selesai. Mengirim hasil klip…")
            await message.reply_document(
                document=io.BytesIO(archive),
                filename="ClipperAI-HasilKlip.zip",
                caption=f"{len(clips)} klip selesai • format {s['ratio']} • subtitle tertanam."
            )
            await status.delete()
    except httpx.ConnectError:
        await status.edit_text("Layanan pemrosesan belum aktif. Bot belum terhubung ke server Clipper AI.")
    except Exception as exc:
        await status.edit_text(f"Terjadi kendala saat memproses video: {str(exc)[:250]}")
    finally:
        if temp_path:
            Path(temp_path).unlink(missing_ok=True)


def main() -> None:
    if not TOKEN:
        print("CLIPPER_TELEGRAM_BOT_TOKEN is not set; Telegram bot is disabled.")
        return
    application: Application = ApplicationBuilder().token(TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("pengaturan", show_settings))
    application.add_handler(CommandHandler("durasi", set_duration))
    application.add_handler(CommandHandler("jumlah", set_count))
    application.add_handler(CommandHandler("format", set_ratio))
    application.add_handler(MessageHandler(filters.VIDEO | filters.Document.ALL, receive_video))
    application.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
