"""Clipper AI backend: real MP4 trimming and aspect-ratio rendering.

Requires FFmpeg and FFprobe installed on the host. This first backend stage
performs deterministic trimming; AI highlight detection/transcription is a
separate integration and is not claimed to be implemented here.
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import tempfile
import uuid
import zipfile
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

app = FastAPI(title="Clipper AI API", version="0.1.0")
# Set CLIPPER_CORS_ORIGINS to a comma-separated list of trusted website origins in production.
allowed_origins = [
    origin.strip()
    for origin in os.getenv(
        "CLIPPER_CORS_ORIGINS",
        "https://rezasaputra1195-del.github.io,http://localhost:8000,http://127.0.0.1:8000",
    ).split(",")
    if origin.strip()
]
app.add_middleware(CORSMiddleware, allow_origins=allowed_origins, allow_methods=["GET", "POST"], allow_headers=["*"])

BASE_DIR = Path(os.getenv("CLIPPER_WORK_DIR", tempfile.gettempdir())) / "clipper-ai"
INPUT_DIR = BASE_DIR / "input"
OUTPUT_DIR = BASE_DIR / "output"
MAX_UPLOAD_BYTES = int(os.getenv("CLIPPER_MAX_UPLOAD_BYTES", str(2 * 1024**3)))
ALLOWED_RATIOS = {
    "9:16": (1080, 1920),
    "4:5": (1080, 1350),
    "3:4": (1080, 1440),
    "1:1": (1080, 1080),
}


def require_binary(name: str) -> str:
    binary = shutil.which(name)
    if not binary:
        raise HTTPException(status_code=503, detail=f"{name} belum terpasang di server.")
    return binary


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "clipper-ai",
        "ffmpeg_ready": shutil.which("ffmpeg") is not None,
        "ffprobe_ready": shutil.which("ffprobe") is not None,
        "stage": "real_mp4_trimming",
        "ai_highlight_detection": "not_implemented_yet",
    }


@app.post("/clips/process")
async def process_clip(
    video: UploadFile = File(...),
    start_seconds: float = Form(..., ge=0),
    duration_seconds: float = Form(..., gt=0, le=600),
    aspect_ratio: Literal["9:16", "4:5", "3:4", "1:1"] = Form("9:16"),
):
    """Upload one source video and return one rendered MP4 clip."""
    ffmpeg = require_binary("ffmpeg")
    ffprobe = require_binary("ffprobe")

    if not math.isfinite(start_seconds) or not math.isfinite(duration_seconds):
        raise HTTPException(status_code=422, detail="Waktu mulai dan durasi harus berupa angka yang valid.")

    suffix = Path(video.filename or "source.mp4").suffix.lower()
    if suffix not in {".mp4", ".mov", ".m4v", ".webm", ".mkv"}:
        raise HTTPException(status_code=415, detail="Format video belum didukung.")

    INPUT_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    job_id = uuid.uuid4().hex
    source_path = INPUT_DIR / f"{job_id}{suffix}"
    output_path = OUTPUT_DIR / f"{job_id}.mp4"

    size = 0
    try:

        with source_path.open("wb") as destination:
            while chunk := await video.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="Ukuran video melebihi batas server.")
                destination.write(chunk)

        probe = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(source_path)],
            capture_output=True, text=True, timeout=60, check=False,
        )
        if probe.returncode != 0:
            raise HTTPException(status_code=422, detail="File video tidak dapat dibaca.")
        try:
            source_duration = float(probe.stdout.strip())
        except ValueError:
            raise HTTPException(status_code=422, detail="Durasi video tidak terbaca.")

        if start_seconds + duration_seconds > source_duration:
            raise HTTPException(
                status_code=422,
                detail=f"Rentang klip melewati durasi video ({source_duration:.1f} detik).",
            )

        width, height = ALLOWED_RATIOS[aspect_ratio]
        # Scale to fill the requested frame, then crop excess edges.
        vf = (
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},setsar=1"
        )
        result = subprocess.run(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
             "-ss", str(start_seconds), "-i", str(source_path),
             "-t", str(duration_seconds), "-vf", vf,
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
             "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
             str(output_path)],
            capture_output=True, text=True, timeout=1800, check=False,
        )
        if result.returncode != 0 or not output_path.exists():
            raise HTTPException(status_code=500, detail="Gagal merender MP4. Periksa codec dan kapasitas server.")

        return FileResponse(
            output_path,
            media_type="video/mp4",
            filename=f"clipper-ai-{job_id}.mp4",
            # Remove the rendered file after the response has finished sending it.
            background=BackgroundTask(output_path.unlink, missing_ok=True),
        )
    except Exception:
        # Remove incomplete output if processing fails before FileResponse is returned.
        output_path.unlink(missing_ok=True)
        raise
    finally:
        await video.close()
        # Always remove the uploaded source after processing.
        source_path.unlink(missing_ok=True)



@app.post("/clips/batch")
async def process_batch(
    video: UploadFile = File(...),
    segments_json: str = Form(...),
    aspect_ratio: Literal["9:16", "4:5", "3:4", "1:1"] = Form("9:16"),
    subtitles: UploadFile | None = File(None),
):
    """Create a ZIP containing MP4 segments and optional synchronized SRT subtitle tracks."""
    ffmpeg = require_binary("ffmpeg")
    ffprobe = require_binary("ffprobe")

    suffix = Path(video.filename or "source.mp4").suffix.lower()
    if suffix not in {".mp4", ".mov", ".m4v", ".webm", ".mkv"}:
        raise HTTPException(status_code=415, detail="Format video belum didukung.")

    try:
        segments = json.loads(segments_json)
    except (TypeError, json.JSONDecodeError):
        raise HTTPException(status_code=422, detail="Daftar klip harus berupa JSON yang valid.")
    if not isinstance(segments, list) or not 1 <= len(segments) <= 20:
        raise HTTPException(status_code=422, detail="Pilih antara 1 sampai 20 klip.")
    normalized = []
    total_duration = 0.0
    for item in segments:
        if not isinstance(item, dict):
            raise HTTPException(status_code=422, detail="Format setiap klip tidak valid.")
        try:
            start = float(item["start_seconds"])
            duration = float(item["duration_seconds"])
        except (KeyError, TypeError, ValueError):
            raise HTTPException(status_code=422, detail="Setiap klip perlu waktu mulai dan durasi.")
        if not math.isfinite(start) or not math.isfinite(duration):
            raise HTTPException(status_code=422, detail="Waktu dan durasi setiap klip harus berupa angka yang valid.")
        if start < 0 or duration <= 0 or duration > 600:
            raise HTTPException(status_code=422, detail="Durasi tiap klip harus di atas 0 dan maksimal 600 detik.")
        total_duration += duration
        normalized.append((start, duration))
    if total_duration > 1800:
        raise HTTPException(status_code=422, detail="Total durasi hasil maksimal 30 menit per proses.")

    INPUT_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    job_id = uuid.uuid4().hex
    source_path = INPUT_DIR / f"{job_id}{suffix}"
    subtitle_path = INPUT_DIR / f"{job_id}.srt" if subtitles else None
    job_dir = OUTPUT_DIR / job_id
    zip_path = OUTPUT_DIR / f"{job_id}.zip"
    job_dir.mkdir(parents=True, exist_ok=True)

    size = 0
    try:
        if subtitles:
            if Path(subtitles.filename or "").suffix.lower() != ".srt":
                raise HTTPException(status_code=415, detail="Subtitle harus berformat .srt.")
            subtitle_bytes = await subtitles.read(10 * 1024 * 1024 + 1)
            if len(subtitle_bytes) > 10 * 1024 * 1024:
                raise HTTPException(status_code=413, detail="Ukuran file subtitle maksimal 10 MB.")
            if not subtitle_bytes.strip():
                raise HTTPException(status_code=422, detail="File subtitle kosong.")
            try:
                subtitle_bytes.decode("utf-8-sig")
            except UnicodeDecodeError:
                raise HTTPException(status_code=422, detail="Simpan subtitle SRT dengan encoding UTF-8.")
            subtitle_path.write_bytes(subtitle_bytes)

        with source_path.open("wb") as destination:
            while chunk := await video.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="Ukuran video melebihi batas server.")
                destination.write(chunk)

        probe = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(source_path)],
            capture_output=True, text=True, timeout=60, check=False,
        )
        if probe.returncode != 0:
            raise HTTPException(status_code=422, detail="File video tidak dapat dibaca.")
        try:
            source_duration = float(probe.stdout.strip())
        except ValueError:
            raise HTTPException(status_code=422, detail="Durasi video tidak terbaca.")
        if any(start + duration > source_duration for start, duration in normalized):
            raise HTTPException(status_code=422, detail="Ada rentang klip yang melewati durasi video.")

        width, height = ALLOWED_RATIOS[aspect_ratio]
        vf = f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1"
        rendered = []
        for index, (start, duration) in enumerate(normalized, start=1):
            clip_path = job_dir / f"clip-{index:02d}.mp4"
            command = [
                ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                "-ss", str(start), "-i", str(source_path),
            ]
            if subtitle_path:
                # Shift source-timeline SRT timestamps so each clip starts at 00:00.
                command.extend(["-itsoffset", str(-start), "-i", str(subtitle_path)])
            command.extend(["-t", str(duration), "-vf", vf])
            if subtitle_path:
                command.extend(["-map", "0:v:0", "-map", "0:a?", "-map", "1:0"])
            command.extend([
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                "-c:a", "aac", "-b:a", "128k",
            ])
            if subtitle_path:
                command.extend(["-c:s", "mov_text"])
            command.extend(["-movflags", "+faststart", str(clip_path)])
            result = subprocess.run(
                command, capture_output=True, text=True, timeout=1800, check=False,
            )
            if result.returncode != 0 or not clip_path.exists():
                raise HTTPException(status_code=500, detail=f"Gagal membuat klip nomor {index}.")
            rendered.append(clip_path)

        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED) as archive:
            for clip_path in rendered:
                archive.write(clip_path, arcname=clip_path.name)

        def cleanup_batch():
            zip_path.unlink(missing_ok=True)
            shutil.rmtree(job_dir, ignore_errors=True)

        return FileResponse(
            zip_path,
            media_type="application/zip",
            filename=f"clipper-ai-{job_id}.zip",
            background=BackgroundTask(cleanup_batch),
        )
    except Exception:
        zip_path.unlink(missing_ok=True)
        shutil.rmtree(job_dir, ignore_errors=True)
        raise
    finally:
        await video.close()
        if subtitles:
            await subtitles.close()
        source_path.unlink(missing_ok=True)
        if subtitle_path:
            subtitle_path.unlink(missing_ok=True)
