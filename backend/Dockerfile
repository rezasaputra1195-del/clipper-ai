FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py .
COPY telegram_bot.py .
COPY static ./static
RUN mkdir -p /data

ENV CLIPPER_WORK_DIR=/data
EXPOSE 8000

# The bot starts only when CLIPPER_TELEGRAM_BOT_TOKEN is configured as a secret.
CMD ["sh", "-c", "python telegram_bot.py & exec uvicorn app:app --host 0.0.0.0 --port ${PORT}"]
