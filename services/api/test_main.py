import json
import os
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from services.api.main import create_app


def sample(name):
    return json.loads(Path(f"documentations/tv1/samples/{name}.json").read_text())


class StatusTests(unittest.TestCase):
    def client(self, version="v1", force="0", env="staging"):
        with patch.dict(os.environ, CORE_URL="http://core", APP_ENV=env, API_VERSION=version,
                        RELEASE="test-sha", STAGING_FORCE_500=force):
            stack = ExitStack()
            self.addCleanup(stack.close)
            return stack.enter_context(TestClient(create_app()))

    def test_contract(self):
        for version in ("v1", "v2"):
            client = self.client(version)
            for name, quality in (("empty", "valid"), ("offline", "offline"), ("disabled", "unavailable")):
                body = sample(name)
                result = httpx.Response(200, json=body, request=httpx.Request("GET", "http://core"))
                with patch.object(client.app.state.core, "get", return_value=result):
                    response = client.get("/api/status")
                    self.assertEqual(response.headers["X-Release"], "test-sha")
                    self.assertEqual(client.get("/readyz").status_code, 200)
                    if version == "v2":
                        body["data_quality"] = quality
                    self.assertEqual(response.json(), body)
            self.assertIn('le="0.3"', client.get("/metrics").text)

    def test_inference_failure_masks_stale_counts(self):
        client = self.client("v2")
        body = dict(sample("empty"), inference_state="error")
        result = httpx.Response(200, json=body, request=httpx.Request("GET", "http://core"))
        with patch.object(client.app.state.core, "get", return_value=result):
            data = client.get("/api/status").json()
            self.assertEqual(data["data_quality"], "unavailable")
            self.assertIsNone(data["raw_count"])
            self.assertIsNone(data["smoothed_count"])

    def test_failure_codes(self):
        client = self.client()
        for error, code in [(httpx.ReadTimeout("private"), 504), (httpx.ConnectError("private"), 503),
                            (ValueError("private"), 503)]:
            with patch.object(client.app.state.core, "get", side_effect=error):
                response = client.get("/api/status")
                self.assertEqual(response.status_code, code)
                self.assertNotIn("private", response.text)
                self.assertEqual(response.headers["X-Release"], "test-sha")
                self.assertEqual(client.get("/readyz").status_code, 503)
                self.assertEqual(client.get("/livez").status_code, 200)

    def test_fault_is_staging_only(self):
        for version, env in (("v1", "staging"), ("v2", "lab"), ("v2", "")):
            with self.assertRaises(ValueError):
                self.client(version, "1", env)
        client = self.client("v2", "1")
        response = client.get("/api/status")
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.headers["X-Release"], "test-sha")
        self.assertIn('code="500"', client.get("/metrics").text)
