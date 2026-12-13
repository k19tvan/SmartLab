FROM python:3.11-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
COPY web_demo/src/recordings.py src/
COPY web_demo/src/vision/camera.py src/vision/
CMD ["python", "-Bu", "-m", "src.recordings"]
