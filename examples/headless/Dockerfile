# Tier 1 demo client — containerised so `docker compose --profile demo up` needs nothing
# on the host but Docker itself (no Python, no venv, no ffmpeg).
FROM python:3.12-slim

# git: the SDK is installed straight from its public repo (see requirements.txt).
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py mp4_writer.py sample_audio_16k.wav ./

# Written to a bind-mounted ./out on the host so the result survives the container.
ENV OUT_MP4=/out/avatar.mp4
CMD ["python", "main.py"]
