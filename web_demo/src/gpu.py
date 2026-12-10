"""Select and lock a GPU for the live viewer."""
from __future__ import annotations

import csv
import fcntl
import io
import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_json(path: Path, value: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def gpu_snapshot() -> dict[str, dict]:
    result = subprocess.run([
        "nvidia-smi", "--query-gpu=index,uuid,name,memory.free,utilization.gpu",
        "--format=csv,noheader,nounits"], check=True, capture_output=True, text=True, timeout=15)
    gpus = {}
    for row in csv.reader(io.StringIO(result.stdout), skipinitialspace=True):
        index, uuid, name, free, utilization = row
        gpus[uuid] = {"index": int(index), "uuid": uuid, "name": name,
                      "free_mib": int(free), "utilization": int(utilization)}
    return gpus


def rank_gpus(samples: list[dict], allowed: list[str], required_mib: int) -> list[dict]:
    """A candidate must meet the budget in every sample, not just its latest one."""
    candidates = []
    for uuid in allowed:
        if not all(uuid in sample for sample in samples):
            continue
        readings = [sample[uuid] for sample in samples]
        minimum = min(item["free_mib"] for item in readings)
        if minimum >= required_mib:
            candidates.append({**readings[-1], "minimum_free_mib": minimum,
                               "maximum_utilization": max(item["utilization"] for item in readings)})
    return sorted(candidates, key=lambda gpu: (-gpu["minimum_free_mib"], gpu["maximum_utilization"], gpu["index"]))


def reserve_gpu(allowed: list[str], required_mib: int):
    samples = []
    for index in range(3):
        samples.append(gpu_snapshot())
        if index < 2:
            time.sleep(2)
    lock_directory = Path(f"/tmp/gpu-dispatch-{os.getuid()}")
    lock_directory.mkdir(exist_ok=True)
    for gpu in rank_gpus(samples, allowed, required_mib):
        lock = (lock_directory / (gpu["uuid"] + ".lock")).open("a")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock.close()
            continue
        try:
            current = gpu_snapshot().get(gpu["uuid"])
            if current and current["free_mib"] >= required_mib:
                applications = subprocess.run([
                    "nvidia-smi", "-i", gpu["uuid"], "--query-compute-apps=pid,used_gpu_memory",
                    "--format=csv,noheader,nounits"], check=True, capture_output=True, text=True, timeout=15)
                gpu.update(free_mib_before=current["free_mib"],
                           existing_compute_processes=len(applications.stdout.strip().splitlines()))
                return gpu, lock, samples
        except BaseException:
            lock.close()
            raise
        lock.close()
    return None, None, samples
