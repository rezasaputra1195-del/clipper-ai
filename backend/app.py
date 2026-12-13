"""Clipper AI backend: real MP4 trimming and aspect-ratio rendering.

Requires FFmpeg and FFprobe installed on the host. This first backend stage
performs deterministic trimming. Optional speech transcription uses an open-source
Whisper model when its separate requirements are installed; AI highlight ranking
remains a separate, unimplemented feature.
"""
from __future__ import annotations

import json
import math
import re
import os
import shutil
import subprocess
import tempfile
import textwrap
import threading
import uuid
import zipfile
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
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
PROCESS_TIMEOUT_SECONDS = int(os.getenv("CLIPPER_PROCESS_TIMEOUT_SECONDS", "14400"))
FFMPEG_PRESET = os.getenv("CLIPPER_FFMPEG_PRESET", "veryfast")
TRANSCRIPTION_MODEL = None
TRANSCRIPTION_MODEL_LOCK = threading.Lock()

ALLOWED_RATIOS = {
    "9:16": (1080, 1920),
    "4:5": (1080, 1350),
    "3:4": (1080, 1440),
    "1:1": (1080, 1080),
}



def build_aspect_filter(width: int, height: int, crop_position: str) -> str:
    """Fill the target frame and choose which vertical part to retain."""
    vertical_offsets = {
        "atas": "0",
        "tengah": "(ih-oh)/2",
        "bawah": "ih-oh",
    }
    if crop_position not in vertical_offsets:
        raise HTTPException(status_code=422, detail="Posisi pemotongan video tidak valid.")
    return (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height}:(iw-ow)/2:{vertical_offsets[crop_position]},setsar=1"
    )


def require_binary(name: str) -> str:
    binary = shutil.which(name)
    if not binary:
        raise HTTPException(status_code=503, detail=f"{name} belum terpasang di server.")
    return binary


def normalize_batch_segments(raw_segments: str) -> list[tuple[float, float]]:
    """Validate untrusted JSON clip ranges before creating any files or running FFmpeg."""
    try:
        segments = json.loads(raw_segments)
    except (TypeError, json.JSONDecodeError):
        raise HTTPException(status_code=422, detail="Daftar klip harus berupa JSON yang valid.")
    if not isinstance(segments, list) or not 1 <= len(segments) <= 20:
        raise HTTPException(status_code=422, detail="Pilih antara 1 sampai 20 klip.")

    normalized = []
    total_duration = 0.0
    for item in segments:
        if not isinstance(item, dict):
            raise HTTPException(status_code=422, detail="Format setiap klip tidak valid.")
        start_value = item.get("start_seconds")
        duration_value = item.get("duration_seconds")
        if type(start_value) not in (int, float) or type(duration_value) not in (int, float):
            raise HTTPException(status_code=422, detail="Waktu mulai dan durasi setiap klip harus berupa angka.")
        start = float(start_value)
        duration = float(duration_value)
        if not math.isfinite(start) or not math.isfinite(duration):
            raise HTTPException(status_code=422, detail="Waktu dan durasi setiap klip harus berupa angka yang valid.")
        if start < 0 or duration < 900 or duration > 7200:
            raise HTTPException(status_code=422, detail="Durasi setiap klip minimal 15 menit dan maksimal 2 jam.")
        total_duration += duration
        normalized.append((start, duration))
    if total_duration > 7200:
        raise HTTPException(status_code=422, detail="Total durasi seluruh hasil maksimal 2 jam per proses.")
    return normalized



SRT_TIMESTAMP = re.compile(r"^\s*(\d{2}):([0-5]\d):([0-5]\d)[,.](\d{3})\s*-->\s*(\d{2}):([0-5]\d):([0-5]\d)[,.](\d{3})(?:\s+.*)?$")
ENGAGEMENT_TERMS = (
    "ternyata", "rahasia", "jangan", "penting", "kenapa", "bagaimana", "tips", "cara",
    "salah", "benar", "fakta", "percaya", "akhirnya", "bukti", "masalah", "solusi",
    "gratis", "terbaik", "pertama", "nomor", "persen", "rugi", "untung", "uang",
    "berhasil", "gagal", "stop", "ingat", "hati-hati", "wajib", "harus", "kesalahan",
    "pelajaran", "mengejutkan", "awas", "berbahaya", "mudah", "susah", "why", "how",
    "secret", "important", "mistake", "never", "best", "truth", "proof",
)


def parse_srt_cues(source: str) -> list[tuple[float, float, str]]:
    cues = []
    for block in re.split(r"\n\s*\n", source.replace("\r\n", "\n").replace("\r", "\n")):
        lines = block.strip().splitlines()
        time_line = next((line for line in lines if "-->" in line), None)
        if not time_line:
            continue
        match = SRT_TIMESTAMP.search(time_line)
        if not match:
            continue
        values = [int(value) for value in match.groups()]
        start = values[0] * 3600 + values[1] * 60 + values[2] + values[3] / 1000
        end = values[4] * 3600 + values[5] * 60 + values[6] + values[7] / 1000
        text = " ".join(re.sub(r"<[^>]+>", " ", line) for line in lines[lines.index(time_line) + 1:]).strip()
        text = re.sub(r"\s+", " ", text)
        if end > start and text:
            cues.append((start, end, text))
    return cues


def score_transcript(text: str) -> float:
    normalized = text.lower()
    score = sum(2.5 for term in ENGAGEMENT_TERMS if re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", normalized))
    score += min(len(re.findall(r"\d+", normalized)), 3) * 0.8
    score += min(text.count("?"), 2) * 1.2
    score += min(text.count("!"), 2) * 0.6
    words = len(normalized.split())
    if 8 <= words <= 65:
        score += 1.0
    return score

CONTEXT_OPENERS = (
    "jadi", "nah", "karena", "sebab", "tetapi", "tapi", "namun", "padahal",
    "ternyata", "akhirnya", "misalnya", "contohnya", "intinya", "kesimpulannya",
)
PERSONAL_STORY_TERMS = (
    "saya", "aku", "kami", "dulu", "pernah", "pengalaman", "waktu itu",
    "menurut saya", "jujur", "rasanya",
)
EMOTION_TERMS = (
    "senang", "sedih", "marah", "takut", "kaget", "terkejut", "bangga",
    "menyesal", "khawatir", "bahagia", "lucu", "heran",
)


CAPTION_STOPWORDS = {
    "yang", "dan", "atau", "untuk", "dengan", "dari", "dalam", "pada", "adalah",
    "itu", "ini", "juga", "karena", "kalau", "kalo", "jadi", "nah", "saya",
    "aku", "kami", "kita", "kamu", "anda", "dia", "mereka", "ada", "akan",
    "sudah", "belum", "bisa", "dapat", "lebih", "sangat", "seperti", "agar",
    "saat", "ketika", "waktu", "yang", "kan", "kok", "sih", "aja", "saja",
    "nya", "lah", "pun", "dulu", "tadi", "terus", "masih", "memang", "secara",
}


def build_content_pack(transcript: str) -> dict:
    """Create copy suggestions strictly from words present in the selected transcript."""
    clean = re.sub(r"\s+", " ", transcript).strip()
    sentences = [part.strip(" \t-") for part in re.split(r"(?<=[.!?…])\s+", clean) if part.strip()]
    if sentences:
        hook_source = max(sentences, key=lambda part: (("?" in part) * 2 + ("!" in part), min(len(part.split()), 18)))
    else:
        hook_source = clean
    hook = hook_source
    if len(hook) > 110:
        hook = hook[:107].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"
    if len(hook.split()) < 3:
        hook = clean[:107].rsplit(" ", 1)[0].rstrip(" ,;:-") + ("…" if len(clean) > 110 else "")

    caption_source = " ".join(sentences[:3]) if sentences else clean
    if len(caption_source) > 480:
        caption = caption_source[:480].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"
    else:
        caption = caption_source
    words = re.findall(r"[^\W\d_][^\W_]{3,}", clean.lower(), flags=re.UNICODE)
    counts = {}
    for word in words:
        if word not in CAPTION_STOPWORDS:
            counts[word] = counts.get(word, 0) + 1
    ranked = sorted(counts, key=lambda word: (-counts[word], -len(word), word))
    hashtags = ["#" + word for word in ranked[:5]]
    if not hashtags:
        hashtags = ["#Video"]
    return {
        "hook": hook,
        "caption": caption,
        "hashtags": hashtags,
        "source": "transkrip_klip",
        "note": "Disusun dari teks subtitle klip ini. Periksa ejaan/nama dan sesuaikan dengan konteks sebelum dipublikasikan.",
    }


def score_context_window(cues: list[tuple[float, float, str]]) -> tuple[float, list[str]]:
    """Rank a subtitle window using transparent conversational-structure heuristics."""
    if not cues:
        return 0.0, []
    text = " ".join(cue[2] for cue in cues)
    normalized = text.lower()
    score = score_transcript(text)
    reasons = []

    # Prefer windows that contain a complete spoken thought rather than a fragment.
    endings = sum(bool(re.search(r"[.!?…][\"')\]]*$", cue[2].strip())) for cue in cues)
    if endings:
        score += min(endings, 3) * 0.9
        reasons.append("kalimat selesai")

    # A question followed shortly by another speaker/statement often forms a useful exchange.
    question_indices = [i for i, cue in enumerate(cues) if "?" in cue[2]]
    if any(i + 1 < len(cues) and cues[i + 1][0] - cues[i][1] <= 3.0
           for i in question_indices):
        score += 2.2
        reasons.append("pola tanya-jawab")

    if any(re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", normalized)
           for term in CONTEXT_OPENERS):
        score += 1.2
        reasons.append("peralihan atau penjelasan topik")

    if any(term in normalized for term in PERSONAL_STORY_TERMS):
        score += 1.3
        reasons.append("cerita atau pengalaman pribadi")

    if any(term in normalized for term in EMOTION_TERMS):
        score += 1.1
        reasons.append("ungkapan emosi")

    # Penalize isolated captions and large gaps: they are less likely to form one coherent moment.
    if len(cues) >= 2:
        gaps = [max(0.0, cues[i + 1][0] - cues[i][1]) for i in range(len(cues) - 1)]
        if max(gaps, default=0.0) <= 1.8:
            score += 1.0
            reasons.append("dialog berkesinambungan")
        elif max(gaps, default=0.0) >= 5.0:
            score -= 1.5

    return max(0.0, score), reasons



def ass_timestamp(seconds: float) -> str:
    centiseconds = max(0, round(seconds * 100))
    hours, remainder = divmod(centiseconds, 360000)
    minutes, remainder = divmod(remainder, 6000)
    secs, centis = divmod(remainder, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"


def write_styled_ass(source_srt: str, destination: Path, clip_start: float,
                     clip_duration: float, font_size: int, position: str,
                     color: str) -> None:
    alignments = {"atas": 8, "tengah": 5, "bawah": 2}
    colors = {"putih": "&H00FFFFFF", "kuning": "&H0000FFFF"}
    if position not in alignments or color not in colors:
        raise HTTPException(status_code=422, detail="Pengaturan subtitle tidak valid.")
    margin_v = 150 if position == "bawah" else 110
    lines = [
        "[Script Info]", "ScriptType: v4.00+", "WrapStyle: 2",
        "ScaledBorderAndShadow: yes", "PlayResX: 1080", "PlayResY: 1920", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,Arial,{font_size},{colors[color]},&H000000FF,&H00101010,&H99000000,1,0,0,0,100,100,0,0,3,2,0,{alignments[position]},70,70,{margin_v},1",
        "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for start, end, text in parse_srt_cues(source_srt):
        relative_start = max(0.0, start - clip_start)
        relative_end = min(clip_duration, end - clip_start)
        if relative_end <= relative_start:
            continue
        safe_text = text.replace("{", chr(92) + "{").replace("}", chr(92) + "}")
        wrapped = (chr(92) + "N").join(textwrap.wrap(safe_text, width=30, break_long_words=True, break_on_hyphens=False))
        lines.append(f"Dialogue: 0,{ass_timestamp(relative_start)},{ass_timestamp(relative_end)},Default,,0,0,0,,{wrapped}")
    destination.write_text(chr(10).join(lines) + chr(10), encoding="utf-8")


@app.post("/clips/suggest")
async def suggest_clips(
    subtitles: UploadFile = File(...),
    video_duration: float = Form(..., gt=0),
    clip_duration: float = Form(900, ge=900, le=7200),
    max_clips: int = Form(10, ge=1, le=20),
):
    """Suggest promising time ranges from a user-provided SRT transcript using transparent keyword heuristics."""
    if not math.isfinite(video_duration) or video_duration <= 0:
        raise HTTPException(status_code=422, detail="Durasi video tidak valid.")
    if video_duration < 900:
        raise HTTPException(status_code=422, detail="Video sumber harus berdurasi minimal 15 menit agar dapat dibuat menjadi klip.")
    if video_duration > 24 * 3600:
        raise HTTPException(status_code=422, detail="Durasi video maksimal 24 jam untuk analisis subtitle.")
    max_clips = min(max_clips, max(1, int(7200 // clip_duration)))
    if Path(subtitles.filename or "").suffix.lower() != ".srt":
        await subtitles.close()
        raise HTTPException(status_code=415, detail="Unggah subtitle berformat .srt.")
    try:
        raw = await subtitles.read(10 * 1024 * 1024 + 1)
        if len(raw) > 10 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Ukuran subtitle maksimal 10 MB.")
        source = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(status_code=422, detail="Subtitle harus menggunakan encoding UTF-8.")
    finally:
        await subtitles.close()
    cues = [
        (start, min(end, video_duration), text)
        for start, end, text in parse_srt_cues(source)
        if start < video_duration and end > 0
    ]
    if not cues:
        raise HTTPException(status_code=422, detail="Tidak ditemukan dialog bertimestamp yang valid di dalam durasi video.")
    usable_duration = min(clip_duration, video_duration)
    max_start = max(0.0, video_duration - usable_duration)
    candidates = []
    seen_starts = set()
    for cue_start, cue_end, cue_text in cues:
        # Snap candidate starts to a subtitle boundary so clips are less likely to begin mid-sentence.
        start = min(max(0.0, cue_start), max_start)
        start_key = round(start, 1)
        if start_key in seen_starts:
            continue
        seen_starts.add(start_key)
        end = start + usable_duration
        window_cues = [(begin, finish, text) for begin, finish, text in cues
                       if finish > start and begin < end]
        text_window = " ".join(item[2] for item in window_cues)
        score, reasons = score_context_window(window_cues)
        if score > 0 and text_window:
            candidates.append({
                "start_seconds": round(start, 2),
                "duration_seconds": round(usable_duration, 2),
                "score": round(score, 2),
                "reasons": reasons[:4],
                "preview": text_window[:220],
                "content": build_content_pack(text_window),
            })
    candidates.sort(key=lambda item: item["score"], reverse=True)
    selected = []
    for candidate in candidates:
        start = candidate["start_seconds"]
        end = start + candidate["duration_seconds"]
        if any(not (end <= item["start_seconds"] or start >= item["start_seconds"] + item["duration_seconds"]) for item in selected):
            continue
        selected.append(candidate)
        if len(selected) >= max_clips:
            break
    selected.sort(key=lambda item: item["start_seconds"])
    return {"method": "conversation_structure_heuristic", "is_ai": False, "count": len(selected), "suggestions": selected,
            "note": "Peringkat menggabungkan kata kunci, batas kalimat, kesinambungan dialog, pola tanya-jawab, peralihan topik, cerita pribadi, dan ungkapan emosi. Ini heuristik berbasis subtitle, bukan model AI; periksa hasil dan kecocokan visual secara manual."}

@app.get("/health")
def health():
    try:
        import importlib.util
        whisper_ready = importlib.util.find_spec("faster_whisper") is not None
    except (ImportError, ValueError):
        whisper_ready = False
    ffmpeg_ready = shutil.which("ffmpeg") is not None
    ffprobe_ready = shutil.which("ffprobe") is not None
    return {
        "status": "ok",
        "service": "clipper-ai",
        "ffmpeg_ready": ffmpeg_ready,
        "ffprobe_ready": ffprobe_ready,
        "transcription_package_ready": whisper_ready,
        "video_render_ready": ffmpeg_ready and ffprobe_ready,
        "stage": "real_mp4_trimming",
        "ai_highlight_detection": "heuristic_subtitle_only",
        "platform_link_import": "not_implemented",
        "limits": {
            "max_upload_bytes": MAX_UPLOAD_BYTES,
            "max_transcription_seconds": 7200,
            "min_clip_seconds": 900,
            "max_clip_seconds": 7200,
            "max_batch_clips": 20,
            "max_batch_output_seconds": 7200,
        },
    }



def format_srt_time(seconds: float) -> str:
    milliseconds = max(0, round(seconds * 1000))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


@app.post("/clips/transcribe")
async def transcribe_video(video: UploadFile = File(...)):
    """Create Indonesian SRT subtitles using the optional open-source faster-whisper CPU model."""
    global TRANSCRIPTION_MODEL
    if Path(video.filename or "").suffix.lower() not in {".mp4", ".mov", ".m4v", ".webm", ".mkv"}:
        await video.close()
        raise HTTPException(status_code=415, detail="Format video belum didukung.")
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        await video.close()
        raise HTTPException(
            status_code=503,
            detail="Modul transkripsi belum dipasang di server. Instal backend/requirements-transcription.txt terlebih dahulu.",
        )

    INPUT_DIR.mkdir(parents=True, exist_ok=True)
    job_dir = Path(tempfile.mkdtemp(prefix="transcribe-", dir=str(INPUT_DIR)))
    source_path = job_dir / (f"source{Path(video.filename or 'video.mp4').suffix.lower()}")
    audio_path = job_dir / "audio.wav"
    try:
        size = 0
        with source_path.open("wb") as destination:
            while chunk := await video.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="Ukuran video melebihi batas server.")
                destination.write(chunk)

        ffmpeg = require_binary("ffmpeg")
        ffprobe = require_binary("ffprobe")
        probe = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(source_path)],
            capture_output=True, text=True, timeout=120, check=False,
        )
        try:
            video_duration = float(probe.stdout.strip())
        except ValueError:
            raise HTTPException(status_code=422, detail="Durasi video tidak terbaca atau file rusak.")
        if probe.returncode != 0 or not math.isfinite(video_duration) or video_duration <= 0:
            raise HTTPException(status_code=422, detail="File video tidak dapat dibaca.")
        if video_duration > 2 * 3600:
            raise HTTPException(status_code=413, detail="Transkripsi otomatis dibatasi maksimal 2 jam per video.")

        audio = subprocess.run(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(source_path),
             "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(audio_path)],
            capture_output=True, text=True, timeout=3600, check=False,
        )
        if audio.returncode != 0 or not audio_path.exists():
            raise HTTPException(status_code=422, detail="Audio video tidak dapat diekstrak.")

        if TRANSCRIPTION_MODEL is None:
            with TRANSCRIPTION_MODEL_LOCK:
                if TRANSCRIPTION_MODEL is None:
                    model_name = os.getenv("CLIPPER_WHISPER_MODEL", "tiny")
                    try:
                        TRANSCRIPTION_MODEL = WhisperModel(model_name, device="cpu", compute_type="int8")
                    except Exception as exc:
                        raise HTTPException(status_code=503, detail=f"Model transkripsi gagal dimuat: {str(exc)[:180]}")

        try:
            # Serialize inference because one CPU model instance is shared by requests.
            with TRANSCRIPTION_MODEL_LOCK:
                segments, info = TRANSCRIPTION_MODEL.transcribe(
                    str(audio_path), language="id", beam_size=5, vad_filter=True
                )
                output = []
                for segment in segments:
                    text = segment.text.strip()
                    if text and segment.end > segment.start:
                        output.append(f"{len(output) + 1}\n{format_srt_time(segment.start)} --> {format_srt_time(segment.end)}\n{text}\n")
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Transkripsi gagal: {str(exc)[:180]}")

        if not output:
            raise HTTPException(status_code=422, detail="Ucapan tidak terdeteksi. Pastikan audio terdengar jelas.")
        return {
            "srt": "\n".join(output),
            "segments": len(output),
            "duration_seconds": round(video_duration, 2),
            "language": getattr(info, "language", "id"),
            "model": os.getenv("CLIPPER_WHISPER_MODEL", "tiny"),
            "note": "Transkripsi memakai model open-source Whisper tiny di CPU. Hasil bahasa Indonesia perlu diperiksa ulang; waktu proses bergantung pada kemampuan server.",
        }
    finally:
        await video.close()
        shutil.rmtree(job_dir, ignore_errors=True)

@app.post("/clips/process")
async def process_clip(
    video: UploadFile = File(...),
    start_seconds: float = Form(..., ge=0),
    duration_seconds: float = Form(..., ge=900, le=7200),
    aspect_ratio: Literal["9:16", "4:5", "3:4", "1:1"] = Form("9:16"),
    crop_position: Literal["atas", "tengah", "bawah"] = Form("tengah"),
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

        if not math.isfinite(source_duration) or source_duration <= 0:
            raise HTTPException(status_code=422, detail="Durasi video tidak valid atau file rusak.")

        if start_seconds + duration_seconds > source_duration:
            raise HTTPException(
                status_code=422,
                detail=f"Rentang klip melewati durasi video ({source_duration:.1f} detik).",
            )

        width, height = ALLOWED_RATIOS[aspect_ratio]
        # Scale to fill the requested frame and retain the selected vertical area.
        vf = build_aspect_filter(width, height, crop_position)
        result = subprocess.run(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
             "-ss", str(start_seconds), "-i", str(source_path),
             "-t", str(duration_seconds), "-vf", vf,
             "-c:v", "libx264", "-preset", FFMPEG_PRESET, "-crf", "23",
             "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
             str(output_path)],
            capture_output=True, text=True, timeout=PROCESS_TIMEOUT_SECONDS, check=False,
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
    crop_position: Literal["atas", "tengah", "bawah"] = Form("tengah"),
    subtitles: UploadFile | None = File(None),
    subtitle_mode: Literal["track", "burn"] = Form("track"),
    subtitle_font_size: int = Form(42, ge=24, le=60),
    subtitle_position: Literal["atas", "tengah", "bawah"] = Form("bawah"),
    subtitle_color: Literal["putih", "kuning"] = Form("putih"),
):
    """Create a ZIP of MP4 segments with optional selectable or burned-in subtitles."""
    ffmpeg = require_binary("ffmpeg")
    ffprobe = require_binary("ffprobe")

    suffix = Path(video.filename or "source.mp4").suffix.lower()
    if suffix not in {".mp4", ".mov", ".m4v", ".webm", ".mkv"}:
        raise HTTPException(status_code=415, detail="Format video belum didukung.")

    normalized = normalize_batch_segments(segments_json)

    INPUT_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    job_id = uuid.uuid4().hex
    source_path = INPUT_DIR / f"{job_id}{suffix}"
    subtitle_path = INPUT_DIR / f"{job_id}.srt" if subtitles else None
    subtitle_text = None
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
            subtitle_text = subtitle_bytes.decode("utf-8-sig")
            if not parse_srt_cues(subtitle_text):
                raise HTTPException(status_code=422, detail="Tidak ditemukan dialog bertimestamp yang valid di SRT.")
            subtitle_path.write_bytes(subtitle_bytes)
        if subtitle_mode == "burn" and not subtitle_text:
            raise HTTPException(status_code=422, detail="Unggah atau buat subtitle SRT untuk menempelkan teks ke video.")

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
        if not math.isfinite(source_duration) or source_duration <= 0:
            raise HTTPException(status_code=422, detail="Durasi video tidak valid atau file rusak.")
        if any(start + duration > source_duration for start, duration in normalized):
            raise HTTPException(status_code=422, detail="Ada rentang klip yang melewati durasi video.")

        width, height = ALLOWED_RATIOS[aspect_ratio]
        base_vf = build_aspect_filter(width, height, crop_position)
        rendered = []
        for index, (start, duration) in enumerate(normalized, start=1):
            clip_path = job_dir / f"clip-{index:02d}.mp4"
            vf = base_vf
            command = [
                ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                "-ss", str(start), "-i", str(source_path),
            ]
            if subtitle_path and subtitle_mode == "track":
                # Shift source-timeline SRT timestamps so each clip starts at 00:00.
                command.extend(["-itsoffset", str(-start), "-i", str(subtitle_path)])
            if subtitle_path and subtitle_mode == "burn":
                ass_path = job_dir / f"clip-{index:02d}.ass"
                write_styled_ass(subtitle_text, ass_path, start, duration, subtitle_font_size, subtitle_position, subtitle_color)
                escaped_ass_path = str(ass_path).replace(chr(92), "/").replace(":", chr(92) + ":")
                vf = vf + f",ass={escaped_ass_path}"
            command.extend(["-t", str(duration), "-vf", vf])
            if subtitle_path and subtitle_mode == "track":
                command.extend(["-map", "0:v:0", "-map", "0:a?", "-map", "1:0"])
            else:
                command.extend(["-map", "0:v:0", "-map", "0:a?"])
            command.extend([
                "-c:v", "libx264", "-preset", FFMPEG_PRESET, "-crf", "23",
                "-c:a", "aac", "-b:a", "128k",
            ])
            if subtitle_path and subtitle_mode == "track":
                command.extend(["-c:s", "mov_text"])
            command.extend(["-movflags", "+faststart", str(clip_path)])
            result = subprocess.run(
                command, capture_output=True, text=True, timeout=PROCESS_TIMEOUT_SECONDS, check=False,
            )
            if result.returncode != 0 or not clip_path.exists():
                if subtitle_mode == "burn" and ("No such filter: 'ass'" in result.stderr or "libass" in result.stderr.lower()):
                    raise HTTPException(status_code=503, detail="FFmpeg di server belum mendukung subtitle tempel (filter libass/ass). Gunakan mode trek subtitle atau pasang FFmpeg dengan libass.")
                raise HTTPException(status_code=500, detail=f"Gagal membuat klip nomor {index}. Periksa dukungan codec dan kapasitas server.")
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

# Serve the phone-friendly web interface from the same local FastAPI server.
STATIC_DIR = Path(__file__).resolve().parent / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="frontend")
