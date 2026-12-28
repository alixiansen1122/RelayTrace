import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from relaytrace.gateway import make_app
from relaytrace.history import History


class ApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = TemporaryDirectory()
        cls.client = TestClient(
            make_app(8787, History(Path(cls.folder.name) / "test.db")),
            base_url="http://127.0.0.1:8787",
        )

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        cls.folder.cleanup()

    def request(self, path, body=None, headers=None):
        reply = self.client.request(
            "GET" if body is None else "POST",
            path,
            content=body,
            headers={"Content-Type": "application/json", **(headers or {})},
        )
        self.assertEqual(reply.headers["cache-control"], "no-store")
        return reply.status_code, reply.json()

    def test_demo_and_analyze(self):
        status, sample = self.request("/api/demo")
        self.assertEqual(status, 200)
        status, result = self.request("/api/analyze", json.dumps(sample))
        self.assertEqual(status, 200)
        self.assertEqual(len(result["sessions"]), 10)

    def test_route_recomputes_decision(self):
        payload = {
            "code": "rollback",
            "log": "A R 1 START v2\nA R 2 BOOT v2",
            "device": "A",
            "run": "R",
            "question": "自动回滚了",
        }
        status, result = self.request("/api/route", json.dumps(payload))
        self.assertEqual(status, 200)
        self.assertEqual(result["observed"], "缺少平台确认")

    def test_missing_session(self):
        status, _ = self.request("/api/route", json.dumps({"log": "A R 1 START v2"}))
        self.assertEqual(status, 400)

    def test_bad_request(self):
        for body in [b"{", b"[]", b"{}", b"\xff", b'{"log":"a"}']:
            self.assertEqual(self.request("/api/analyze", body)[0], 400)

    def test_unsupported_media_and_size(self):
        self.assertEqual(
            self.request("/api/analyze", "x", {"Content-Type": "text/plain"})[0], 415
        )
        self.assertEqual(
            self.request("/api/analyze", "x", {"Content-Length": "800000"})[0], 413
        )

    def test_same_origin_only(self):
        for headers in [{"Origin": "https://example.org"}, {"Host": "example.org"}]:
            self.assertEqual(self.request("/api/demo", headers=headers)[0], 403)

    def test_restricted_assets(self):
        self.assertEqual(self.request("/../README.md")[0], 404)

    def test_evaluation(self):
        self.assertEqual(self.request("/api/eval")[1]["size"], 32)
