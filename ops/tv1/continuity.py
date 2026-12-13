"""Run from the Compose project directory before/after changing the API."""
import argparse
import csv
import io
import json
import os
import subprocess
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen


BASE = "http://127.0.0.1:" + os.getenv("WEB_PORT", "18080")


def get(path, **headers):
    return urlopen(Request(BASE + path, headers=headers), timeout=6)


def read(path):
    with get(path) as response:
        return json.load(response)


def identity(service):
    cid = subprocess.check_output(["docker", "compose", "ps", "-q", service], text=True).strip()
    return subprocess.check_output(["docker", "inspect", "-f", "{{.Id}} {{.State.StartedAt}}", cid],
                                   text=True).strip()


def check_clip(clip):
    path = f"/recordings/{clip[0]}-{clip[1]}.mp4"
    with get(path, Range="bytes=0-31") as response:
        assert response.status == 206 and response.read()[4:8] == b"ftyp"
        size = response.headers["Content-Range"].split("/")[-1]
    try:
        get(path, Range=f"bytes={size}-")
    except HTTPError as error:
        with error:
            assert error.code == 416 and error.headers["Content-Range"] == f"bytes */{size}"
    else:
        raise AssertionError("Out-of-bounds range accepted")


def inspect_stack(expect_offline):
    with get("/api/status") as response:
        release = response.headers["X-Release"]
        status = json.load(response)
    assert release and status["online"] == (not expect_offline)
    assert status["camera_online"] == (not expect_offline)
    if expect_offline or status["inference_state"] != "running":
        assert status["raw_count"] is None and status["smoothed_count"] is None
        if "data_quality" in status:
            assert status["data_quality"] == ("offline" if expect_offline else "unavailable")
    if not expect_offline:
        with get("/snapshot.jpg") as image:
            assert image.read(2) == b"\xff\xd8"
        with get("/stream.mjpg") as stream:
            assert "multipart" in stream.headers["Content-Type"] and b"\xff\xd8" in stream.read(256)
    clips = read("/api/recordings")
    assert clips, "Wait for the recorder to finish a segment"
    check_clip(clips[-1])
    meta = read("/api/history/meta")
    assert not meta["write_error"] and meta["sample_count"]
    with get("/api/history/export.csv") as response:
        rows = list(csv.DictReader(io.TextIOWrapper(response, encoding="utf-8-sig")))
        assert rows and "raw_count" in rows[-1]
    return {"release": release, "core": identity("smartlab-core"), "recorder": identity("smartlab-recorder"),
            "sample": meta["last_ts"], "samples": meta["sample_count"], "clip": clips[-1],
            "online": status["online"], "quality": status.get("data_quality"), "csv_rows": len(rows)}


def compare(old, new, restart):
    for name in ("core", "recorder"):
        assert (old[name] != new[name]) == restart, f"Unexpected lifecycle of {name}"
    if not restart:
        assert old["release"] != new["release"], "Expected a new API release"
    assert new["sample"] > old["sample"] and new["samples"] > old["samples"]
    assert new["clip"][1] > old["clip"][1], "Wait for a new clip"
    check_clip(old["clip"])
    start, end = old["sample"], new["sample"] + 1
    assert read(f"/api/history/rows?start={start}&end={start + 1}")["rows"][0]["ts"] == start
    summary = read(f"/api/history?start={start}&end={end}")
    # Imports outside this interval can increase the global sample count.
    missing = end - start - summary["summary"]["recorded_seconds"]
    print("Missing seconds:", missing)
    assert summary["points"] and missing >= 0 and (restart or missing == 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["before", "after", "restart", "offline", "smoke"])
    parser.add_argument("file", nargs="?", type=Path)
    args = parser.parse_args()
    if args.mode in ("before", "after", "restart") and not args.file:
        parser.error("Provide the baseline file")
    current = inspect_stack(args.mode == "offline")
    print(json.dumps(current, indent=2))
    if args.mode == "before":
        args.file.write_text(json.dumps(current))
    elif args.mode in ("after", "restart"):
        compare(json.loads(args.file.read_text()), current, args.mode == "restart")
