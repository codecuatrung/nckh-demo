"""Unit tests cho Security Hardening, Audit Hash Chain, Zip Bomb, LRU Single-Flight Cache, Quality Report & Budget Cap."""

from __future__ import annotations

from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
import tempfile
import threading
import time
import unittest
import zipfile

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.application import datasets, planning
from backend.application.exceptions import ValidationFailed
from backend.infrastructure.security import RateLimiter
from backend.settings import AppSettings
from inventory.stock import Lot


class BackendHardeningTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self._tmp.cleanup()

    def _make_app(self, *, environment: str = "Production") -> tuple[TestClient, object]:
        settings = AppSettings(
            environment=environment,
            app_db=Path(self._tmp.name) / f"app_{environment.lower()}.sqlite3",
            auth_secret="hardening-test-secret-0123456789",
            admin_password="Admin@Test123",
            gemini_api_key=None,
        )
        app = create_app(settings)
        return TestClient(app), app

    def _admin_headers(self, client: TestClient) -> dict[str, str]:
        resp = client.post("/api/v1/auth/login", json={"username": "admin", "password": "Admin@Test123"})
        self.assertEqual(resp.status_code, 200)
        return {"Authorization": f"Bearer {resp.json()['accessToken']}"}

    def test_swagger_disabled_in_production_and_enabled_in_development(self):
        prod_client, _ = self._make_app(environment="Production")
        self.assertEqual(prod_client.get("/docs").status_code, 404)
        self.assertEqual(prod_client.get("/redoc").status_code, 404)
        self.assertEqual(prod_client.get("/openapi.json").status_code, 404)

        dev_client, _ = self._make_app(environment="Development")
        self.assertEqual(dev_client.get("/docs").status_code, 200)
        self.assertEqual(dev_client.get("/openapi.json").status_code, 200)

    def test_rate_limiter_returns_429_rfc9457_with_retry_after(self):
        client, app = self._make_app(environment="Testing")
        app.state.rate_limiters["ai_chat"] = RateLimiter(max_requests=2, window_seconds=60)

        r1 = client.post("/api/v1/ai/chat", json={"message": "Xin chào", "dataset": "demo"})
        r2 = client.post("/api/v1/ai/chat", json={"message": "Ngân sách", "dataset": "demo"})
        r3 = client.post("/api/v1/ai/chat", json={"message": "Quá hạn mức", "dataset": "demo"})

        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r3.status_code, 429)
        self.assertIn("application/problem+json", r3.headers.get("content-type", ""))
        self.assertIn("retry-after", {k.lower() for k in r3.headers.keys()})
        self.assertGreaterEqual(int(r3.headers["Retry-After"]), 1)
        body = r3.json()
        self.assertEqual(body["status"], 429)

    def test_tamper_evident_audit_log_hash_chain_and_verify_endpoint(self):
        client, app = self._make_app(environment="Testing")
        headers = self._admin_headers(client)

        db = app.state.app_db
        db.write_audit(username="admin", action="test.action1", entity="item", entity_id="VT01")
        db.write_audit(username="admin", action="test.action2", entity="item", entity_id="VT02")

        ok_resp = client.get("/api/v1/audit-logs/verify", headers=headers)
        self.assertEqual(ok_resp.status_code, 200)
        ok_data = ok_resp.json()
        self.assertTrue(ok_data["valid"])
        self.assertGreaterEqual(ok_data["checked"], 2)
        self.assertIsNone(ok_data["brokenAtId"])

        # Giả lập chỉnh sửa thủ công 1 dòng trong audit_logs
        with db.connect() as conn:
            row = conn.execute("SELECT id FROM audit_logs ORDER BY id DESC LIMIT 1").fetchone()
            tampered_id = row["id"]
            conn.execute("UPDATE audit_logs SET action = 'tampered.action' WHERE id = ?", (tampered_id,))

        bad_resp = client.get("/api/v1/audit-logs/verify", headers=headers)
        self.assertEqual(bad_resp.status_code, 200)
        bad_data = bad_resp.json()
        self.assertFalse(bad_data["valid"])
        self.assertEqual(bad_data["brokenAtId"], tampered_id)

    def test_excel_magic_bytes_and_zip_bomb_blocked(self):
        # 1. Sai magic bytes
        with self.assertRaises(ValidationFailed):
            datasets.validate_excel_bytes(b"NOT_AN_EXCEL_FILE_12345")

        # 2. Zip Bomb: file nén nhỏ nhưng tổng dung lượng giải nén vượt giới hạn
        buf = BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("xl/worksheets/sheet1.xml", b"0" * (2 * 1024 * 1024))
        bomb_bytes = buf.getvalue()
        self.assertTrue(bomb_bytes.startswith(b"PK\x03\x04"))
        with self.assertRaises(ValidationFailed):
            datasets.validate_excel_bytes(bomb_bytes, max_uncompressed_bytes=512 * 1024)

    def test_quality_report_detects_missing_weeks_anomalies_expired_and_invalid_cost(self):
        start = date(2025, 1, 6)
        weeks = [start + timedelta(days=7 * i) for i in range(12) if i != 5]  # thiếu tuần thứ 5
        demand = {"VT01": [20, 21, 19, 20, 22, 20, 21, 19, 20, 200, 21]}  # 200 là điểm bất thường
        lots = {
            "VT01": [
                Lot("LO-01", 50, start, 1000.0),          # đã hết hạn
                Lot("LO-01", 30, date(2027, 1, 4), 0.0),  # trùng mã lô + đơn giá <= 0
            ]
        }
        report = datasets.build_quality_report(weeks, demand, lots)
        self.assertEqual(report["summary"]["missingWeekCount"], 1)
        self.assertGreaterEqual(report["summary"]["anomalyCount"], 1)
        self.assertGreaterEqual(report["summary"]["expiredOrDuplicateLotCount"], 2)
        self.assertEqual(report["summary"]["invalidUnitCostCount"], 1)

    def test_lru_cache_eviction_and_single_flight(self):
        planning.invalidate_cache()
        old_max = planning._ANALYTICS_CACHE_MAX
        planning._ANALYTICS_CACHE_MAX = 2
        try:
            # Kiểm tra single-flight: 5 luồng gọi đồng thời cùng 1 key chỉ tính đúng 1 lần
            calls = 0
            calls_lock = threading.Lock()

            def slow_compute():
                nonlocal calls
                time.sleep(0.06)
                with calls_lock:
                    calls += 1
                return {"ok": True}

            results = []
            threads = [
                threading.Thread(target=lambda: results.append(planning._analytics_cached("sf", ["same"], slow_compute)))
                for _ in range(5)
            ]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(calls, 1)
            self.assertEqual(len(results), 5)

            # Kiểm tra LRU eviction (maxsize=2): thêm A, B -> truy cập lại A -> thêm C -> B bị loại, A & C còn
            planning.invalidate_cache()
            planning._analytics_cached("lru", ["A"], lambda: "A")
            planning._analytics_cached("lru", ["B"], lambda: "B")
            planning._analytics_cached("lru", ["A"], lambda: "A_recompute")  # chạm lại A -> B là ít dùng nhất
            planning._analytics_cached("lru", ["C"], lambda: "C")
            self.assertEqual(len(planning._ANALYTICS_CACHE), 2)
            # A vẫn hit cache, không bị recompute
            self.assertEqual(planning._analytics_cached("lru", ["A"], lambda: "A_new"), "A")
        finally:
            planning._ANALYTICS_CACHE_MAX = old_max
            planning.invalidate_cache()

    def test_budget_cap_optimizer_and_vendor_cache_header(self):
        client, _ = self._make_app(environment="Testing")
        ov = client.post("/api/v1/demo/overview", json={}).json()
        full_budget = float(ov["budgetSummary"]["budgetC"])
        cap = max(1000.0, round(full_budget * 0.45, 0)) if full_budget > 0 else 100000.0

        resp = client.post("/api/v1/demo/budget-optimize", json={"budgetCap": cap, "configurations": {}})
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertLessEqual(float(data["allocatedTotal"]), cap + 1e-6)
        self.assertAlmostEqual(float(data["allocatedTotal"]) + float(data["remainingBudget"]), cap, places=2)
        ranks = [it["priorityRank"] for it in data["items"]]
        self.assertEqual(ranks, list(range(1, len(ranks) + 1)))

        # Kiểm tra Cache-Control cho /vendor/
        vendor_resp = client.get("/vendor/bootstrap/bootstrap.min.css")
        if vendor_resp.status_code == 200:
            self.assertIn("max-age=604800", vendor_resp.headers.get("cache-control", ""))


if __name__ == "__main__":
    unittest.main()
