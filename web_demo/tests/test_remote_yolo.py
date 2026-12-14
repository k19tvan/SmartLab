import json
import unittest
from unittest.mock import Mock, patch

import numpy as np

from src.vision.live_camera import LiveCamera
from src.vision.remote_yolo import RemoteInferenceError, RemoteYOLO


class RemoteYOLOTests(unittest.TestCase):
    def setUp(self):
        self.detector = RemoteYOLO("https://lab.example/v1/detect", "test-key")
        self.frame = np.zeros((800, 1600, 3), dtype=np.uint8)
        self.payload = dict(model="YOLO26x", width=1280, height=640, count=1,
                            boxes=[dict(xyxy=[8, 16, 1280, 640], confidence=.8, class_id=0)],
                            inference_ms=23)
        patcher = patch("src.vision.remote_yolo.http.client.HTTPSConnection")
        self.conn = patcher.start().return_value
        self.addCleanup(patcher.stop)
        self.response = self.conn.getresponse.return_value
        self.response.status = 200
        self.response.headers.get_content_type.return_value = "application/json"
        self.response.read.return_value = json.dumps(self.payload).encode()

    def test_jpeg_request_and_original_coordinates(self):
        result = self.detector.detect(self.frame)
        method, path, body, headers = self.conn.request.call_args.args
        self.assertEqual((method, path), ("POST", "/v1/detect"))
        self.assertTrue(body.startswith(b"\xff\xd8"))
        self.assertEqual(headers["Authorization"], "Bearer test-key")
        self.assertEqual(result.boxes[0].xyxy, (10, 20, 1600, 800))
        self.response.read.return_value = json.dumps(dict(self.payload, count=0, boxes=[])).encode()
        self.assertEqual(self.detector.detect(self.frame).raw_count, 0)

    def test_invalid_result_is_never_zero(self):
        for body in (b"not json", b"{}", b"null", b"x"*262145,
                     json.dumps(dict(self.payload, count=0)).encode(),
                     json.dumps(dict(self.payload, inference_ms=float("nan"))).encode(),
                     json.dumps(dict(self.payload, width=1)).encode()):
            self.response.read.return_value = body
            with self.assertRaises(RemoteInferenceError):
                self.detector.detect(self.frame)

    def test_timeout_and_throttle(self):
        self.response.status = 429
        self.response.getheader.return_value = "3"
        with self.assertRaises(RemoteInferenceError) as ctx:
            self.detector.detect(self.frame)
        self.assertEqual(ctx.exception.retry_after, 3)
        self.conn.getresponse.side_effect = TimeoutError
        with self.assertRaises(RemoteInferenceError):
            self.detector.detect(self.frame)
        self.conn.close.assert_called()

    def test_reject_public_http_and_redirect(self):
        with self.assertRaises(ValueError):
            RemoteYOLO("http://example.org/v1/detect", "test-key")
        self.response.status = 307
        with self.assertRaises(RemoteInferenceError):
            self.detector.detect(self.frame)
        self.conn.request.assert_called_once()

    def test_outage_clears_count_then_recovers(self):
        camera = LiveCamera("rtsp://unused", self.detector)
        camera.publish(camera.receive(self.frame), self.detector.detect(self.frame))
        camera.receive(self.frame)
        self.conn.getresponse.side_effect = [TimeoutError(), self.response]
        backoff = []

        def wait(seconds):
            if backoff:
                camera.stop.set()
            elif seconds > 0:
                self.assertEqual(camera.status()["inference_state"], "error")
                self.assertIsNone(camera.status()["raw_count"])
                self.assertGreater(seconds, .8)
                camera.publish(camera.receive(self.frame))
                self.assertTrue(camera.status()["online"])
                backoff.append(seconds)

        camera.stop.wait = Mock(side_effect=wait)
        camera._infer()
        self.assertEqual(camera.status()["inference_state"], "running")
        self.assertEqual(camera.status()["raw_count"], 1)
