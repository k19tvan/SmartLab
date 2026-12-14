"""Shared RTSP/YOLO26 viewer: one capture, one GPU worker, many browser clients."""
from __future__ import annotations

import argparse
import json
import os
import re
import signal
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from src import recordings
from src.history import HistoryImporter, HistoryRecorder, HistoryStore
os.environ.setdefault("OPENCV_FFMPEG_LOGLEVEL", "-8")
os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")

from src.gpu import now, reserve_gpu, write_json
from src.vision.detector import PersonDetector
from src.vision.live_camera import LiveCamera
from src.vision.remote_yolo import RemoteYOLO
from src.vision.camera import camera_url


STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/viewer.css": ("viewer.css", "text/css; charset=utf-8"),
    "/viewer.js": ("viewer.js", "text/javascript; charset=utf-8"),
    "/playback.js": ("playback.js", "text/javascript; charset=utf-8"),
    "/history.js": ("history.js", "text/javascript; charset=utf-8"),
    "/assets/echarts.min.js": ("assets/echarts.min.js", "text/javascript; charset=utf-8"),
    "/assets/echarts-LICENSE.txt": ("assets/echarts-LICENSE.txt", "text/plain; charset=utf-8"),
    "/assets/echarts-NOTICE.txt": ("assets/echarts-NOTICE.txt", "text/plain; charset=utf-8"),
    "/assets/manrope.ttf": ("assets/manrope.ttf", "font/ttf"),
    "/assets/OFL.txt": ("assets/OFL.txt", "text/plain; charset=utf-8"),
}


class ViewerServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, camera, history=None, static_root=None):
        super().__init__(address, Handler)
        self.camera = camera
        self.history = history
        self.static_root = Path(static_root) if static_root is not None else Path(__file__).parent
        self.stream_slots = threading.BoundedSemaphore(16)
        self.history_slots = threading.BoundedSemaphore(2)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, code, mime, body):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        try:
            self.serve()
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass

    def serve(self):
        camera = self.server.camera
        path = urlsplit(self.path).path
        if path in STATIC_FILES:
            filename, mime = STATIC_FILES[path]
            try:
                self.reply(200, mime, (self.server.static_root / filename).read_bytes())
            except FileNotFoundError:
                self.reply(404, "text/plain", b"Not found")
        elif path in ("/livez", "/readyz"):
            self.reply(200, "text/plain", b"ok")
        elif path == "/metrics":
            status = camera.status()
            history = self.server.history
            clips = recordings.clips(recordings.ROOT, time.time_ns() // 1000000)
            metrics = {
                "smartlab_camera_up": int(status["camera_online"]),
                "smartlab_inference_error": int(status["inference_state"] == "error"),
                "smartlab_history_last_commit_seconds": (history.last_commit_at or 0) if history else 0,
                "smartlab_last_clip_end_seconds": clips[-1][1] / 1000 if clips else 0,
            }
            self.reply(200, "text/plain; version=0.0.4",
                       "".join(f"{key} {value}\n" for key, value in metrics.items()).encode())
        elif path == "/api/recordings":
            self.reply(200, "application/json", json.dumps(
                recordings.clips(recordings.ROOT, time.time_ns() // 1000000)).encode())
        elif path.startswith("/recordings/"):
            self.recording(path.removeprefix("/recordings/"))
        elif path == "/api/status":
            status = camera.status()
            if self.server.history is not None:
                history = self.server.history
                status["history"] = {"writer_status": history.writer_status,
                                     "last_commit_at": history.last_commit_at,
                                     "write_error": history.last_error is not None}
            self.reply(200, "application/json", json.dumps(status).encode())
        elif path in ("/api/history", "/api/history/meta", "/api/history/rows", "/api/history/export.csv"):
            self.history(path)
        elif path == "/snapshot.jpg":
            frame = camera.snapshot()
            self.reply(200 if frame else 503, "image/jpeg" if frame else "text/plain",
                       frame.jpeg if frame else b"No fresh camera frame available")
        elif path == "/stream.mjpg":
            self.stream()
        else:
            self.reply(404, "text/plain", b"Not found")

    def recording(self, name):
        match = recordings.NAME.fullmatch(name)
        if not match or int(match[2]) <= time.time_ns() // 1000000 - recordings.RETENTION_MS:
            return self.reply(404, "text/plain", b"Clip unavailable")
        try:
            stream = (recordings.ROOT / name).open("rb")
        except FileNotFoundError:
            return self.reply(404, "text/plain", b"Clip unavailable")
        with stream:
            size = os.fstat(stream.fileno()).st_size
            first, last = 0, size - 1
            requested = self.headers.get("Range")
            if requested is not None:
                span = re.fullmatch(r"bytes=(\d{0,16})-(\d{0,16})", requested)
                if span and span[1]:
                    first = int(span[1])
                    last = min(last, int(span[2])) if span[2] else last
                elif span and span[2]:
                    first = max(0, size - int(span[2]))
                else:
                    first = size
                if first > last:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.end_headers()
                    return
            self.send_response(206 if requested else 200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "private, no-store")
            self.send_header("Content-Length", str(last - first + 1))
            if requested:
                self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
            self.end_headers()
            stream.seek(first)
            remaining = last - first + 1
            while remaining:
                chunk = stream.read(min(65536, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def history(self, path):
        store = self.server.history
        if store is None:
            self.reply(503, "application/json", b'{"error":"History is not enabled"}')
            return
        if not self.server.history_slots.acquire(blocking=False):
            self.reply(429, "application/json", b'{"error":"History is busy; retry shortly"}')
            return
        export_started = False
        try:
            if len(self.path) > 2048:
                raise ValueError("Query is too long")
            query = parse_qs(urlsplit(self.path).query, max_num_fields=10)

            def integer(name, default):
                if name not in query:
                    return default
                if len(query[name]) != 1 or len(query[name][0]) > 12:
                    raise ValueError("Invalid query parameter")
                return int(query[name][0])

            if path == "/api/history/meta":
                result = store.meta()
            else:
                end = min(integer("end", int(time.time()) + 1), int(time.time()) + 1)
                start = integer("start", max(0, end - 3600))
                store.validate_range(start, end)
                if path == "/api/history/export.csv":
                    self.connection.settimeout(15)
                    export_started = True
                    self.send_response(200)
                    self.send_header("Content-Type", "text/csv; charset=utf-8")
                    self.send_header("Content-Disposition", f'attachment; filename="smartlab-history-{start}-{end}.csv"')
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.end_headers()
                    for chunk in store.csv_chunks(start, end):
                        self.wfile.write(chunk)
                    return
                if path == "/api/history/rows":
                    result = store.rows(start, end, integer("before", None), integer("limit", 50))
                else:
                    result = store.query(start, end, integer("max_points", 1000))
            self.reply(200, "application/json; charset=utf-8", json.dumps(result, ensure_ascii=False, allow_nan=False).encode())
        except (ValueError, TypeError):
            if not export_started:
                self.reply(400, "application/json", b'{"error":"Invalid history range or parameters"}')
            else:
                self.close_connection = True
        except sqlite3.Error:
            if not export_started:
                self.reply(503, "application/json", b'{"error":"History storage is temporarily unavailable"}')
            else:
                self.close_connection = True
        finally:
            self.server.history_slots.release()

    def stream(self):
        if not self.server.stream_slots.acquire(blocking=False):
            self.reply(503, "text/plain", b"Viewer capacity reached; retry shortly")
            return
        camera = self.server.camera
        try:
            self.connection.settimeout(15)
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            sequence = -1
            while not camera.stop.is_set():
                with camera.condition:
                    camera.condition.wait_for(lambda: camera.stop.is_set() or camera.sequence != sequence, timeout=5)
                    frame = camera.snapshot()
                    if camera.stop.is_set() or frame is None:
                        return
                    if camera.sequence == sequence:
                        continue
                    sequence = camera.sequence
                self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                 + str(len(frame.jpeg)).encode() + b"\r\n\r\n" + frame.jpeg + b"\r\n")
                self.wfile.flush()
        finally:
            self.server.stream_slots.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=7474)
    parser.add_argument("--camera-config", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--gpu-uuid", action="append", help="Allowed compatible GPU UUID; may be repeated")
    parser.add_argument("--inference-fps", type=float, default=5)
    mode.add_argument("--no-detect", action="store_true", help="Raw camera viewing without reserving a GPU")
    mode.add_argument("--remote-yolo", action="store_true", help="Send frames to YOLO_API_URL")
    parser.add_argument("--runtime-dir", type=Path, default=Path("output/camera_web"))
    parser.add_argument("--static-dir", type=Path, help="Optional local copy of UI assets, independent of shared storage")
    args = parser.parse_args()
    if args.remote_yolo and args.inference_fps > 5:
        parser.error("Remote inference is limited to 5 FPS")
    if not 0 < args.inference_fps <= 10:
        parser.error("--inference-fps must be in (0, 10]")
    args.runtime_dir.mkdir(parents=True, exist_ok=True)
    gpu_lock = server = camera = history = recorder = importer = None
    record = {"status": "starting", "started_at": now(), "pid": os.getpid(),
              "port": args.port, "inference_fps_limit": args.inference_fps}
    try:
        url = camera_url(config=args.camera_config)
        detector = None
        if args.remote_yolo:
            detector = RemoteYOLO.from_env()
            record.update(model="YOLO26x", inference_mode="remote")
        elif args.gpu_uuid:
            gpu, gpu_lock, samples = reserve_gpu(args.gpu_uuid, 4096 + 2048)
            if gpu is None:
                raise RuntimeError("No allowed GPU currently meets the memory budget or is unlocked")
            os.environ["CUDA_VISIBLE_DEVICES"] = gpu["uuid"]
            record.update(gpu=gpu, memory_samples=samples, estimated_peak_mib=4096, reserve_mib=2048,
                          model="yolo26x.pt", imgsz=1280, precision="fp32")
            detector = PersonDetector("models/yolo26x.pt", imgsz=1280, conf=0.35, device="0", threads=2)
        camera = LiveCamera(url, detector, args.inference_fps)
        history = HistoryStore(args.runtime_dir / "history.sqlite3")
        server = ViewerServer((args.host, args.port), camera, history, static_root=args.static_dir)
        camera.start()
        recorder = HistoryRecorder(history, camera.status)
        recorder.start()
        record["history"] = {"database": str(history.path), "sample_seconds": 1,
                             "retention": "all", "import_mode": "background"}
        record["status"] = "serving"
        write_json(args.runtime_dir / "service.json", record)
        print(f"Camera viewer listening on port {args.port}; inference limit={args.inference_fps:g} FPS", flush=True)

        def shutdown(*_):
            threading.Thread(target=server.shutdown, daemon=True).start()

        signal.signal(signal.SIGTERM, shutdown)
        signal.signal(signal.SIGINT, shutdown)
        importer = HistoryImporter(history, args.runtime_dir.parent / "camera_monitor")
        importer.start()
        server.serve_forever(poll_interval=0.25)
        record["status"] = "stopped"
    except Exception as error:
        record.update(status="failed", error_type=type(error).__name__)
        print(f"Viewer failed: {type(error).__name__}", flush=True)
        raise SystemExit(1) from None
    finally:
        history_stopped = True
        if importer is not None:
            try:
                importer.close()
            except RuntimeError:
                history_stopped = False
                print("History importer is still stopping", flush=True)
        if recorder is not None:
            try:
                recorder.close()
            except RuntimeError:
                history_stopped = False
                print("History writer is still stopping", flush=True)
        if camera is not None:
            camera.close()
        if server is not None:
            server.server_close()
        if history is not None and history_stopped:
            history.close()
        if gpu_lock is not None:
            gpu_lock.close()
        record["finished_at"] = now()
        write_json(args.runtime_dir / "service.json", record)


if __name__ == "__main__":
    main()
