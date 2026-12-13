# Clipper AI Telegram Bot

## Status
This is an initial Telegram bot integration. It is not live until it is deployed on an always-on server and the Telegram token is configured as a private environment secret.

## What it does
- Accepts an uploaded video file in Telegram.
- Transcribes Indonesian speech with faster-whisper.
- Selects candidate moments using the current subtitle heuristics (not semantic AI).
- Renders a ZIP of vertical MP4 clips with burned-in subtitles.
- Supports per-chat settings: `/durasi 60`, `/jumlah 5`, and `/format 9:16`, `4:5`, `3:4`, or `1:1`.

## Current limitations
- Telegram's standard Bot API download limit means this version accepts files up to 19 MB. This is not suitable for most 1–2 hour source videos.
- The bot sends a ZIP only if it is below approximately 49 MB.
- The first version accepts uploaded files, not YouTube/TikTok/Instagram/Facebook/X links.
- Highlight selection is a transparent subtitle heuristic, not an AI model that understands video scenes.
- First transcription may take longer because the Whisper model is downloaded on first use.
- The bot needs a continuously running server with FFmpeg, sufficient memory/storage, and network access. A sleeping/free web host may stop polling and is not a reliable always-on bot host.

## Configuration
Set `CLIPPER_TELEGRAM_BOT_TOKEN` as a private environment variable in the hosting provider. Never put the token in source code, GitHub commits, screenshots, or this README.

The token is created in Telegram by messaging the official `@BotFather` and using `/newbot`. Keep the token private. Do not send it in this repository or in a public issue.

The container starts the bot only when `CLIPPER_TELEGRAM_BOT_TOKEN` is configured. The FastAPI service remains available without the token.
