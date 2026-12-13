import contextlib
import io
import json
import tempfile
from pathlib import Path
import threading
import time
import unittest
import urllib.error
import urllib.request
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np

from src.vision.detector import Detection, PersonBox
from src.vision.live_camera import LiveCamera, render_preview
from web.camera_viewer.server import ViewerServer


def detection(count=1):
    return Detection(tuple(PersonBox((40, 40, 140, 180), 0.9) for _ in range(count)), 95.0)


def camera():
    detector = SimpleNamespace(imgsz=1280, conf=0.35, warmup=Mock(), detect=Mock(return_value=detection()))
    result = LiveCamera("rtsp://private-camera.invalid/stream", detector)
    result.inference_state = "running"
    return result


class LiveCameraTests(unittest.TestCase):
    def test_true_zero_is_valid_and_snapshot_has_count_overlay(self):
        source = camera()
        frame = source.receive(np.zeros((240, 320, 3), dtype=np.uint8))
        self.assertTrue(source.publish(frame, detection(0)))
        status = source.status()
        self.assertTrue(status["online"])
        self.assertEqual(status["raw_count"], 0)
        self.assertEqual(status["smoothed_count"], 0.0)
        preview = cv2.imdecode(np.frombuffer(source.snapshot().jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
        self.assertGreater(preview.sum(), 0)
        self.assertEqual(frame.image.sum(), 0)

    def test_stale_frame_clears_counts_instead_of_showing_empty_room(self):
        source = camera()
        frame = source.receive(np.zeros((240, 320, 3), dtype=np.uint8))
        source.publish(frame, detection())
        with patch('src.vision.live_camera.time.monotonic', return_value=frame.captured_at + 4):
            self.assertIsNone(source.snapshot())
            status = source.status()
        self.assertFalse(status["online"])
        self.assertIsNone(status["raw_count"])
        self.assertIsNone(status["smoothed_count"])

    def test_reconnect_discards_in_flight_result_from_old_connection(self):
        source = camera()
        old = source.receive(np.zeros((240, 320, 3), dtype=np.uint8))
        source.disconnected()
        current = source.receive(np.zeros((240, 320, 3), dtype=np.uint8))
        self.assertFalse(source.publish(old, detection(3)))
        self.assertTrue(source.publish(current, detection(1)))
        self.assertEqual(source.status()["raw_count"], 1)

    def test_reconnect_starts_fresh_median_and_fps(self):
        source = camera()
        image = np.zeros((240, 320, 3), dtype=np.uint8)
        with patch("src.vision.live_camera.time.monotonic", return_value=source._started + 0.1):
            source.publish(source.receive(image), detection(3))
            source.disconnected()
            source.publish(source.receive(image), detection(0))
            status = source.status()
            self.assertEqual(status["smoothed_count"], 0)
            self.assertIsNone(status["inference_fps"])

    def test_inference_fails_after_successful_count(self):
        source = camera()
        image = np.zeros((240, 320, 3), dtype=np.uint8)
        source.publish(source.receive(image), detection(3))
        source.receive(image)
        source.detector.detect.side_effect = RuntimeError("inference failed")
        with contextlib.redirect_stdout(io.StringIO()):
            source._infer()
        source.detector.detect.assert_called_once()
        self.assertIsNone(source.snapshot())
        self.assertTrue(source.publish(source.receive(image)))
        status = source.status()
        self.assertTrue(status["online"])
        self.assertEqual(status["inference_state"], "error")
        self.assertIsNone(status["raw_count"])
        self.assertIsNone(status["smoothed_count"])

    def test_median_samples_once_per_second_despite_faster_inference(self):
        source = camera()
        start = time.monotonic()
        source._started = start
        for offset, count, expected in ((0.1, 1, 1.0), (0.5, 5, 1.0), (1.1, 3, 2.0)):
            with patch('src.vision.live_camera.time.monotonic', return_value=start + offset):
                frame = source.receive(np.zeros((240, 320, 3), dtype=np.uint8))
                source.publish(frame, detection(count))
                self.assertEqual(source.status()["raw_count"], count)
                self.assertEqual(source.status()["smoothed_count"], expected)

    def test_preview_scales_boxes_after_inference_without_modifying_source(self):
        image = np.zeros((1520, 2688, 3), dtype=np.uint8)
        result = Detection((PersonBox((1000, 500, 1400, 1000), 0.9),), 95.0)
        jpeg = render_preview(image, result, 1.0)
        decoded = cv2.imdecode(np.frombuffer(jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
        self.assertEqual(decoded.shape[:2], (724, 1280))
        self.assertGreater(decoded[300:400, 474:479, 1].max(), 180)
        self.assertEqual(image.sum(), 0)

    def test_inference_error_keeps_raw_video_without_stale_counts_or_secret_messages(self):
        source = camera()
        source.detector.warmup.side_effect = RuntimeError("secret camera URL must not escape")
        with contextlib.redirect_stdout(io.StringIO()) as log:
            source._infer()
        frame = source.receive(np.zeros((240, 320, 3), dtype=np.uint8))
        self.assertTrue(source.publish(frame))
        status = source.status()
        self.assertEqual(status["inference_state"], "error")
        self.assertTrue(status["online"])
        self.assertIsNone(status["raw_count"])
        self.assertIsNone(status["inference_fps"])
        self.assertNotIn("secret", log.getvalue() + json.dumps(status))

    def test_old_raw_render_cannot_overwrite_inferred_frame(self):
        source = camera()
        frame = source.receive(np.zeros((240, 320, 3), dtype=np.uint8))
        source.publish(frame, detection(2))
        self.assertFalse(source.publish(frame))
        self.assertEqual(source.status()["raw_count"], 2)


class ViewerHTTPTests(unittest.TestCase):
    def setUp(self):
        self.camera = camera()
        frame = self.camera.receive(np.zeros((240, 320, 3), dtype=np.uint8))
        self.camera.publish(frame, detection(2))
        self.server = ViewerServer(("127.0.0.1", 0), self.camera)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.camera.close()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def test_status_and_snapshot_share_published_inference_without_private_source(self):
        with urllib.request.urlopen(self.base + "/api/status", timeout=2) as response:
            data = response.read()
            self.assertEqual(json.loads(data)["raw_count"], 2)
            self.assertNotIn(b"rtsp", data)
            self.assertNotIn(b"private-camera", data)
        with urllib.request.urlopen(self.base + "/snapshot.jpg", timeout=2) as response:
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertEqual(response.read(), self.camera.snapshot().jpeg)

    def test_playback_ranges(self):
        now = int(time.time() * 1000)
        name = f"{now - 30000}-{now}.mp4"
        url = self.base + "/recordings/" + name
        with tempfile.TemporaryDirectory() as tmp, patch("src.recordings.ROOT", Path(tmp)):
            (Path(tmp) / name).write_bytes(b"0123456789")
            for span, expected in [("2-4", b"234"), ("-3", b"789"), ("8-", b"89")]:
                req = urllib.request.Request(url, headers={"Range": "bytes=" + span})
                with urllib.request.urlopen(req, timeout=2) as reply:
                    self.assertEqual(reply.status, 206)
                    self.assertEqual(reply.read(), expected)
            for span in ("10-", "4-3", "-", "-0", "0-1,3-4"):
                req = urllib.request.Request(url, headers={"Range": "bytes=" + span})
                with self.assertRaises(urllib.error.HTTPError) as error:
                    urllib.request.urlopen(req, timeout=2)
                self.assertEqual(error.exception.code, 416)
                self.assertEqual(error.exception.headers["Content-Range"], "bytes */10")
                error.exception.close()

    def test_two_stream_clients_reuse_the_same_inferred_jpeg(self):
        for _ in range(2):
            with urllib.request.urlopen(self.base + "/stream.mjpg", timeout=2) as response:
                self.assertEqual(response.readline().strip(), b"--frame")
                self.assertEqual(response.readline().strip(), b"Content-Type: image/jpeg")
                length = int(response.readline().split(b":")[1].strip())
                self.assertEqual(response.readline(), b"\r\n")
                self.assertEqual(response.read(length), self.camera.snapshot().jpeg)
        self.assertEqual(self.camera.sequence, 1)
        self.camera.detector.detect.assert_not_called()

    def test_camera_offline_returns_503_and_no_count(self):
        self.camera.disconnected()
        with self.assertRaises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(self.base + "/snapshot.jpg", timeout=2)
        self.assertEqual(error.exception.code, 503)
        error.exception.close()
        with urllib.request.urlopen(self.base + "/api/status", timeout=2) as response:
            self.assertIsNone(json.load(response)["raw_count"])

    def test_page_has_live_count_controls_and_no_filesystem_routes(self):
        with urllib.request.urlopen(self.base, timeout=2) as response:
            page = response.read()
            self.assertIn(b'id="count"', page)
            self.assertIn(b'YOLO26x', page)
        with self.assertRaises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(self.base + "/check_cam.py", timeout=2)
        self.assertEqual(error.exception.code, 404)
        error.exception.close()

    def test_ui_assets_are_served_but_unlisted_source_files_are_not(self):
        for path, mime in (("/viewer.css", "text/css"), ("/viewer.js", "text/javascript"),
                           ("/assets/manrope.ttf", "font/ttf")):
            with urllib.request.urlopen(self.base + path, timeout=2) as response:
                self.assertEqual(response.status, 200)
                self.assertTrue(response.headers["Content-Type"].startswith(mime))
                self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
                self.assertGreater(len(response.read()), 0)
        for path in ("/server.py", "/public_tunnel.py", "/assets/../server.py"):
            with self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(self.base + path, timeout=2)
            self.assertEqual(error.exception.code, 404)
            error.exception.close()


if __name__ == "__main__":
    unittest.main()
