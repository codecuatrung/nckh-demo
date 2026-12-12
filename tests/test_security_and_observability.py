"""Kiểm thử bảo mật HTTP, ẩn bí mật trong log, RateLimiter, chống Formula Injection, diagnostics và báo lỗi CSV."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
import tempfile
from unittest import TestCase

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.infrastructure.logging_setup import redact_sensitive
from backend.infrastructure.security import RateLimiter, TokenService
from backend.settings import AppSettings
from data_pipeline.csv_import import read_csv_files
from inventory import reviews as review_store
from reports.research_export import _safe_excel_cell


class SecurityAndObservabilityTests(TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_reviews_db = review_store.DATABASE
        review_store.DATABASE = self.tmp / "reviews.sqlite3"
        self.secret = "super-secret-signing-key-for-tests-123456"
        self.settings = AppSettings(
            environment="Testing",
            app_db=self.tmp / "app.sqlite3",
            auth_secret=self.secret,
            admin_user="admin",
            admin_password="AdminPassword1!",
            gemini_api_key="AIza-secret-should-never-leak",
        )
        self.client = TestClient(create_app(self.settings))

    def tearDown(self):
        review_store.DATABASE = self.prev_reviews_db

    def _login(self, username: str, password: str) -> str:
        res = self.client.post("/api/v1/auth/login", json={"username": username, "password": password})
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()["accessToken"]

    def test_security_headers_and_request_id_sanitization(self):
        res = self.client.get("/api/v1/meta", headers={"X-Request-Id": "valid-trace.01"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers.get("X-Request-Id"), "valid-trace.01")
        self.assertEqual(res.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(res.headers.get("X-Frame-Options"), "DENY")
        self.assertIn("frame-ancestors 'none'", res.headers.get("Content-Security-Policy", ""))
        self.assertIn("app;dur=", res.headers.get("Server-Timing", ""))
        self.assertTrue(res.headers.get("X-Process-Time-Ms"))

        # Request-Id chứa ký tự độc hại phải bị thay thế bằng ID an toàn mới
        bad = self.client.get("/api/v1/meta", headers={"X-Request-Id": "bad id\r\ninjected"})
        self.assertEqual(bad.status_code, 200)
        self.assertNotIn("injected", bad.headers.get("X-Request-Id", ""))

    def test_diagnostics_rbac_cache_and_no_secret_leak(self):
        # Chưa đăng nhập -> 401
        self.assertEqual(self.client.get("/api/v1/system/diagnostics").status_code, 401)

        # Editor & Viewer -> 403
        editor_token = self._login("editor", "Editor@12345")
        self.assertEqual(
            self.client.get("/api/v1/system/diagnostics", headers={"Authorization": f"Bearer {editor_token}"}).status_code,
            403,
        )
        viewer_token = self._login("viewer", "Viewer@12345")
        self.assertEqual(
            self.client.get("/api/v1/system/diagnostics", headers={"Authorization": f"Bearer {viewer_token}"}).status_code,
            403,
        )

        # Tạo 1 hit cache bằng cách gọi overview 2 lần liên tiếp
        r1 = self.client.post("/api/v1/demo/overview", json={})
        r2 = self.client.post("/api/v1/demo/overview", json={})
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 200)

        # Admin -> 200, Cache-Control: no-store, không lộ bí mật
        admin_token = self._login("admin", "AdminPassword1!")
        diag = self.client.get("/api/v1/system/diagnostics", headers={"Authorization": f"Bearer {admin_token}"})
        self.assertEqual(diag.status_code, 200, diag.text)
        self.assertEqual(diag.headers.get("Cache-Control"), "no-store")
        self.assertNotIn(self.secret, diag.text)
        self.assertNotIn("AIza-secret", diag.text)
        payload = diag.json()
        self.assertEqual(payload["database"]["integrity"], "ok")
        self.assertGreaterEqual(payload["cache"]["overviewHits"], 1)
        self.assertTrue(payload["security"]["authSecretConfigured"])
        self.assertTrue(payload["engines"]["aiAssistant"]["geminiConfigured"])

    def test_log_redaction_rate_limiter_token_and_excel_formula_guard(self):
        redacted = redact_sensitive({
            "username": "admin",
            "password": "plain-password",
            "nested": {"api_key": "k123", "safe": "ok", "accessToken": "jwt.abc.def"},
        })
        self.assertEqual(redacted["username"], "admin")
        self.assertEqual(redacted["password"], "[REDACTED]")
        self.assertEqual(redacted["nested"]["api_key"], "[REDACTED]")
        self.assertEqual(redacted["nested"]["accessToken"], "[REDACTED]")
        self.assertEqual(redacted["nested"]["safe"], "ok")

        limiter = RateLimiter(max_requests=2, window_seconds=60)
        self.assertEqual(limiter.check("1.2.3.4"), 0)
        self.assertEqual(limiter.check("1.2.3.4"), 0)
        self.assertGreater(limiter.check("1.2.3.4"), 0)

        tokens = TokenService("test-secret", 10)
        self.assertIsNone(tokens.verify("invalid.token"))
        self.assertIsNone(tokens.verify("a" * 5000))

        self.assertEqual(_safe_excel_cell("=CMD|' /C calc'!A0"), "'=CMD|' /C calc'!A0")
        self.assertEqual(_safe_excel_cell("+SUM(A1:A2)"), "'+SUM(A1:A2)")
        self.assertEqual(_safe_excel_cell("@SUM(1,2)"), "'@SUM(1,2)")
        self.assertEqual(_safe_excel_cell(-42), -42)
        self.assertEqual(_safe_excel_cell("Vật tư VT01"), "Vật tư VT01")

    def test_csv_row_accurate_error_message(self):
        bad_history = BytesIO(b"week,item,demand\n2025-01-07,VT01,10\n")
        lots = BytesIO(b"item,lot,quantity,expiry,unit_cost\nVT01,LO1,10,2026-01-05,1000\n")
        with self.assertRaisesRegex(ValueError, r"dòng 2 \(VT01\).*không phải thứ Hai"):
            read_csv_files(bad_history, lots)
