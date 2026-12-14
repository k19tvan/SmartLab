"""YOLO26x over HTTPS or the private lab network. No GPU runtime required."""
import http.client
import ipaddress
import json
import math
import os
from pathlib import Path
from urllib.parse import urlsplit

import cv2

from src.vision.detector import Detection, PersonBox


class RemoteInferenceError(Exception):
    def __init__(self, retry_after=1):
        self.retry_after = retry_after


def parse_detection(data, width, height, source_shape):
    def number(value):
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("Invalid numeric field")
        return value

    if (not isinstance(data, dict) or data.get("model") != "YOLO26x"
            or (data.get("width"), data.get("height")) != (width, height)
            or not isinstance(data.get("boxes"), list)
            or type(data.get("count")) is not int or data["count"] != len(data["boxes"])):
        raise ValueError("Invalid detection response")
    latency = number(data["inference_ms"])
    if latency < 0:
        raise ValueError("Invalid latency")
    scale_x, scale_y = source_shape[1] / width, source_shape[0] / height
    boxes = []
    for item in data["boxes"]:
        if not isinstance(item, dict) or item.get("class_id") != 0 or not isinstance(item.get("xyxy"), list):
            raise ValueError("Invalid person record")
        x1, y1, x2, y2 = map(number, item["xyxy"])
        conf = number(item["confidence"])
        if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height and 0 <= conf <= 1):
            raise ValueError("Invalid box or confidence")
        boxes.append(PersonBox((x1 * scale_x, y1 * scale_y, x2 * scale_x, y2 * scale_y), conf))
    return Detection(tuple(boxes), latency)


class RemoteYOLO:
    imgsz = conf = None  # Model parameters are controlled by the inference server.

    def __init__(self, url, key):
        self.url = urlsplit(url)
        host = self.url.hostname
        if (not host or self.url.scheme not in ("https", "http") or self.url.username is not None
                or self.url.query or self.url.fragment or self.url.path != "/v1/detect"
                or self.url.port == 0):
            raise ValueError("Expected a YOLO /v1/detect endpoint")
        if self.url.scheme == "http" and host != "localhost":
            addr = ipaddress.ip_address(host)
            if not (addr.is_loopback or any(addr in ipaddress.ip_network(net)
                    for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))):
                raise ValueError("Use HTTPS outside the lab")
        if not key or not key.isascii() or not key.isprintable() or any(c.isspace() for c in key):
            raise ValueError("Invalid YOLO key")
        self._key = key

    @classmethod
    def from_env(cls):
        path = os.environ.get("YOLO_API_KEY_FILE")
        key = Path(path).read_text().strip() if path else os.environ.pop("YOLO_API_KEY", "")
        return cls(os.environ["YOLO_API_URL"], key)

    def warmup(self):
        # The lab worker loads the model once, before accepting requests.
        pass

    def detect(self, image):
        source_shape = image.shape
        height, width = source_shape[:2]
        if width > 1280:
            height, width = max(1, round(height * 1280 / width)), 1280
            image = cv2.resize(image, (width, height))
        ok, jpeg = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 85])
        if not ok or jpeg.nbytes > 1024 * 1024:
            raise RemoteInferenceError()
        client = http.client.HTTPSConnection if self.url.scheme == "https" else http.client.HTTPConnection
        conn = client(self.url.hostname, self.url.port, timeout=2)
        try:
            conn.request("POST", self.url.path, jpeg.tobytes(), {
                "Content-Type": "image/jpeg", "Authorization": "Bearer " + self._key})
            res = conn.getresponse()
            if res.status == 429:
                delay = res.getheader("Retry-After", "1")
                raise RemoteInferenceError(min(60, max(1, int(delay))))
            if res.status != 200 or res.headers.get_content_type() != "application/json":
                raise RemoteInferenceError()
            body = res.read(262145)
            if len(body) > 262144:
                raise RemoteInferenceError()
            return parse_detection(json.loads(body), width, height, source_shape)
        except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError, OverflowError, RecursionError):
            raise RemoteInferenceError() from None
        finally:
            conn.close()
