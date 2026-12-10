"""Kiểm thử API Trợ lý AI (/api/v1/ai/status, /api/v1/ai/chat) với Gemini và chế độ dự phòng nội bộ."""

from __future__ import annotations

from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.settings import AppSettings
from inventory import reviews as review_store


class AiChatTests(TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_reviews_db = review_store.DATABASE
        review_store.DATABASE = self.tmp / "reviews.sqlite3"

    def tearDown(self):
        review_store.DATABASE = self.prev_reviews_db

    def _make_client(self, *, gemini_key: str | None = None) -> TestClient:
        settings = AppSettings(
            environment="Testing",
            app_db=self.tmp / ("app_gemini.sqlite3" if gemini_key else "app_local.sqlite3"),
            auth_secret="unit-test-secret-key",
            admin_user="admin",
            admin_password="AdminPassword1!",
            gemini_api_key=gemini_key,
            gemini_model="gemini-2.5-flash",
        )
        return TestClient(create_app(settings))

    def test_status_and_static_module(self):
        local_client = self._make_client(gemini_key=None)
        res = local_client.get("/api/v1/ai/status")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), {"geminiConfigured": False, "mode": "local", "model": "local-rules"})

        js_res = local_client.get("/js/ai-chat.js")
        self.assertEqual(js_res.status_code, 200)
        self.assertIn("initAiChat", js_res.text)

        gemini_client = self._make_client(gemini_key="fake-test-key")
        res_g = gemini_client.get("/api/v1/ai/status")
        self.assertEqual(res_g.status_code, 200)
        self.assertEqual(res_g.json(), {"geminiConfigured": True, "mode": "gemini", "model": "gemini-2.5-flash"})

    def test_local_assistant_grounded_answers(self):
        client = self._make_client(gemini_key=None)

        for prompt, expected_substr in [
            ("Tóm tắt ngân sách dự trù kỳ này", "Phương án C"),
            ("Lô nào có nguy cơ hết hạn cao nhất?", "hạn"),
            ("Phân tích chi tiết mã VT01", "VT01"),
            ("So sánh phương án nhập hàng A, B, C", "FEFO"),
        ]:
            res = client.post(
                "/api/v1/ai/chat",
                json={"message": prompt, "dataset": "demo", "selectedItem": "VT01"},
            )
            self.assertEqual(res.status_code, 200, res.text)
            body = res.json()
            self.assertEqual(body["mode"], "local")
            self.assertIn(expected_substr, body["reply"])
            self.assertTrue(isinstance(body["suggestions"], list) and len(body["suggestions"]) >= 1)

    def test_gemini_success_and_graceful_fallback(self):
        client = self._make_client(gemini_key="fake-test-key")

        with patch("backend.application.ai_assistant._call_gemini", return_value="Phản hồi từ Gemini cho VT01.") as mocked:
            res = client.post(
                "/api/v1/ai/chat",
                json={
                    "message": "Giải thích tình hình VT01",
                    "dataset": "demo",
                    "selectedItem": "VT01",
                    "history": [{"role": "user", "text": "Xin chào"}],
                },
            )
            self.assertEqual(res.status_code, 200, res.text)
            body = res.json()
            self.assertEqual(body["mode"], "gemini")
            self.assertEqual(body["model"], "gemini-2.5-flash")
            self.assertEqual(body["reply"], "Phản hồi từ Gemini cho VT01.")
            self.assertIsNone(body["fallbackReason"])
            mocked.assert_called_once()

        with patch("backend.application.ai_assistant._call_gemini", side_effect=TimeoutError("timeout")):
            res_fb = client.post(
                "/api/v1/ai/chat",
                json={"message": "Tóm tắt ngân sách kỳ này", "dataset": "demo"},
            )
            self.assertEqual(res_fb.status_code, 200, res_fb.text)
            body_fb = res_fb.json()
            self.assertEqual(body_fb["mode"], "local")
            self.assertIn("Phương án C", body_fb["reply"])
            self.assertTrue(body_fb["fallbackReason"])
