"""Kiểm thử QA & Reality-Check cho phân tích chuyên sâu, tính nhất quán số liệu và rate limit."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.application import planning
from backend.settings import AppSettings
from backend.app import create_app


class DeepAnalysisAndQaTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        settings = AppSettings(
            app_db=Path(self._tmp.name) / "qa.sqlite3",
            auth_secret="qa-test-secret-0123456789abcdef",
            gemini_api_key=None,
        )
        self.app = create_app(settings)
        self.client = TestClient(self.app)

    def tearDown(self):
        self._tmp.cleanup()

    def test_executive_analysis_and_budget_consistency(self):
        resp = self.client.post("/api/v1/demo/overview", json={})
        self.assertEqual(resp.status_code, 200)
        data = resp.json()

        items = data["items"]
        self.assertGreater(len(items), 0)
        budget = data["budgetSummary"]
        # Kiểm chứng nhất quán: tổng budgetC của từng mã phải khớp tổng toàn kho
        self.assertAlmostEqual(
            sum(float(it["budgetC"]) for it in items),
            float(budget["budgetC"]),
            places=2,
        )
        self.assertAlmostEqual(
            float(budget["budgetA"]) - float(budget["budgetC"]),
            float(budget["savingVsA"]),
            places=2,
        )

        exec_ana = data["executiveAnalysis"]
        self.assertTrue(10 <= exec_ana["healthScore"] <= 100)
        self.assertTrue(exec_ana["healthLabel"])
        self.assertGreater(len(exec_ana["keyInsights"]), 0)

        abc = exec_ana["abcBreakdown"]
        total_abc_count = abc["A"]["count"] + abc["B"]["count"] + abc["C"]["count"]
        self.assertEqual(total_abc_count, len(items))
        total_share = abc["A"]["sharePct"] + abc["B"]["sharePct"] + abc["C"]["sharePct"]
        if float(budget["budgetC"]) > 0 or float(budget["totalStockValue"]) > 0:
            self.assertAlmostEqual(total_share, 100.0, delta=0.5)

        expected_expiry_risk_count = sum(1 for it in items if (it["risk"] or 0) > 0)
        self.assertEqual(exec_ana["riskSummary"]["expiryRiskCount"], expected_expiry_risk_count)

    def test_item_deep_analysis_matches_overview_and_explanation(self):
        ov = self.client.post("/api/v1/demo/overview", json={}).json()
        first_item = ov["items"][0]
        code = first_item["code"]

        resp = self.client.post(f"/api/v1/demo/item?code={code}", json={})
        self.assertEqual(resp.status_code, 200)
        detail = resp.json()

        deep = detail["deepAnalysis"]
        self.assertIn("demandTrend", deep)
        self.assertIn("supplyBalance", deep)
        self.assertIn("expiryAnalysis", deep)
        self.assertGreater(len(deep["recommendations"]), 0)

        sb = deep["supplyBalance"]
        self.assertEqual(sb["available"], detail["available"])
        self.assertEqual(sb["pendingInbound"], detail["pendingInbound"])
        self.assertAlmostEqual(float(sb["budgetC"]), float(first_item["budgetC"]), places=2)
        self.assertEqual(deep["expiryAnalysis"]["riskBaseQty"], first_item["risk"])
        self.assertIn(sb["stockoutRisk"], ("Cao", "Trung bình", "Thấp"))

    def test_executive_analysis_edge_case_empty_and_zero_budget(self):
        empty_res = planning._build_executive_analysis([], {"budgetA": 0, "budgetB": 0, "budgetC": 0, "savingVsA": 0, "totalStockValue": 0})
        self.assertEqual(empty_res["healthScore"], 100)

        zero_rows = [
            {
                "code": "VT99",
                "name": "Vật tư test",
                "available": 100,
                "prediction": 10.0,
                "predictionHigh": 12.0,
                "coverage": 10.0,
                "alerts": 0,
                "risk": 0,
                "riskLow": 0,
                "loss": 0.0,
                "stockValue": 0.0,
                "suggestedC": 0,
                "budgetC": 0.0,
                "demandGroup": "Ổn định (Smooth)",
                "trendPct": 0.0,
            }
        ]
        res = planning._build_executive_analysis(
            zero_rows,
            {"budgetA": 0.0, "budgetB": 0.0, "budgetC": 0.0, "savingVsA": 0.0, "totalStockValue": 0.0},
        )
        self.assertEqual(res["abcBreakdown"]["A"]["count"], 1)
        self.assertEqual(res["riskSummary"]["lossPctOfStock"], 0.0)

    def test_ai_local_uses_deep_analysis_and_health_score(self):
        resp_ov = self.client.post("/api/v1/ai/chat", json={"message": "Tóm tắt tổng quan", "dataset": "demo"})
        self.assertEqual(resp_ov.status_code, 200)
        self.assertIn("Điểm sức khỏe kho", resp_ov.json()["reply"])

        ov = self.client.post("/api/v1/demo/overview", json={}).json()
        code = ov["items"][0]["code"]
        resp_item = self.client.post(
            "/api/v1/ai/chat",
            json={"message": f"Phân tích chi tiết mã {code}", "dataset": "demo", "selectedItem": code},
        )
        self.assertEqual(resp_item.status_code, 200)
        reply = resp_item.json()["reply"]
        self.assertIn("Xu hướng & Đặc trưng nhu cầu", reply)
        self.assertIn("Cân đối cung – cầu", reply)


if __name__ == "__main__":
    unittest.main()
