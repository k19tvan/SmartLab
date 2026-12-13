"""Archive the camera's H.264 stream as independently playable video clips."""
import csv
import fcntl
import os
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path("output/camera_web/recordings")
RETENTION_MS = 7 * 24 * 3600 * 1000
NAME = re.compile(r"(\d{13})-(\d{13})\.mp4")


def clips(root, now_ms, prune=False):
    cutoff = now_ms - RETENTION_MS
    result = []
    for path in root.glob("*.mp4"):
        match = NAME.fullmatch(path.name)
        if match:
            start, end = map(int, match.groups())
            if end <= cutoff:
                if prune:
                    path.unlink(missing_ok=True)
            elif start < end:
                result.append((start, end))
    return sorted(result)


def cleanup():
    while True:
        try:
            clips(ROOT, time.time_ns() // 1000000, prune=True)
        except OSError as exc:
            print(f"Retention: {type(exc).__name__}", flush=True)
        time.sleep(60)


def main():
    from src.vision.camera import camera_url

    ROOT.mkdir(parents=True, exist_ok=True)
    lock = (ROOT / ".writer.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    work = ROOT / ".pending"
    work.mkdir(exist_ok=True)
    for partial in work.glob("part-*.mp4"):
        partial.unlink()
    threading.Thread(target=cleanup, daemon=True).start()
    url = camera_url()
    if any(c in url for c in "'\r\n"):
        raise ValueError("Unsupported camera URL quoting")
    # Keep credentials out of process listings and FFmpeg diagnostics.
    with tempfile.TemporaryFile(mode="w+") as source:
        source.write(f"ffconcat version 1.0\nfile '{url}'\noption rtsp_transport tcp\noption timeout 10000000\n")
        source.seek(0)
        command = ["ffmpeg", "-nostdin", "-loglevel", "quiet", "-protocol_whitelist",
                   "file,rtsp,tcp,udp,rtp", "-f", "concat", "-safe", "0", "-i",
                   f"/proc/self/fd/{source.fileno()}", "-map", "0:v:0", "-c:v", "copy",
                   "-f", "segment", "-segment_time", "30", "-reset_timestamps", "1",
                   "-segment_list", "pipe:1", "-segment_list_type", "csv", "part-%08d.mp4"]
        with subprocess.Popen(command, cwd=work, pass_fds=(source.fileno(),),
                              stdout=subprocess.PIPE, text=True) as process:
            origin = None
            for filename, begin, finish in csv.reader(process.stdout):
                start, end = round(float(begin) * 1000), round(float(finish) * 1000)
                if origin is None:
                    origin = time.time_ns() // 1000000 - end
                if end > start and re.fullmatch(r"part-\d+\.mp4", filename):
                    os.replace(work / filename, ROOT / f"{origin + start}-{origin + end}.mp4")
            raise SystemExit(process.wait() or 1)


if __name__ == "__main__":
    main()
