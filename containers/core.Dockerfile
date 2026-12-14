FROM python:3.11-slim AS base
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN pip install --no-cache-dir numpy==2.2.6 opencv-python-headless==4.12.0.88 tzdata
EXPOSE 7474
ENTRYPOINT ["python", "-m", "web.camera_viewer.server", "--runtime-dir", "/data/history", "--port", "7474"]
CMD ["--no-detect"]

FROM base AS gpu
COPY web_demo/requirements.txt .
RUN pip install --no-cache-dir torch==2.6.0 torchvision==0.21.0 --index-url https://download.pytorch.org/whl/cu124 && pip install --no-cache-dir -r requirements.txt
COPY web_demo/src/ src/
COPY web_demo/web/camera_viewer/server.py web/camera_viewer/

FROM base AS staging
COPY web_demo/src/ src/
COPY web_demo/web/camera_viewer/server.py web/camera_viewer/
