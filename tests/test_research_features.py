"""Kiểm thử toàn diện Gói B (5 bảng Excel, SQLite cục bộ, hàng chờ về/MOQ, Excel/PDF) và Gói A (3 kịch bản, Naive, Lễ/Tết, Permutation Importance, Độ nhạy Hình 3)."""

from __future__ import annotations

from datetime import date
from io import BytesIO
from pathlib import Path
import tempfile
from unittest import TestCase

from fastapi.testclient import TestClient
import openpyxl

from backend.app import create_app
from backend.settings import AppSettings
from data_pipeline.five_tables import build_sample_five_table_workbook
from forecasting.holidays import week_calendar_info
from forecasting.models import FEATURE_NAMES, MODELS
from inventory import reviews as review_store


class ResearchFeaturesTests(TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_reviews_db = review_store.DATABASE
        review_store.DATABASE = self.tmp / "reviews.sqlite3"
        self.app = create_app(
            AppSettings(
                environment="Testing",
                app_db=self.tmp / "app.sqlite3",
                auth_secret="test-secret-research",
                admin_user="admin",
                admin_password="AdminPassword1!",
            )
        )
        self.client = TestClient(self.app)
        login = self.client.post("/api/v1/auth/login", json={"username": "admin", "password": "AdminPassword1!"})
        self.token = login.json()["accessToken"]
        self.auth = {"Authorization": f"Bearer {self.token}"}

    def tearDown(self):
        review_store.DATABASE = self.prev_reviews_db

    def test_vietnam_tet_calendar_feature(self):
        # Mùng 1 Tết 2026 là 17/02/2026 (thứ Ba), tuần bắt đầu thứ Hai 16/02/2026
        work_tet, is_hol_tet = week_calendar_info(date(2026, 2, 16))
        self.assertEqual(is_hol_tet, 1)
        self.assertLess(work_tet, 5)
        work_norm, is_hol_norm = week_calendar_info(date(2026, 3, 9))
        self.assertEqual(is_hol_norm, 0)
        self.assertEqual(work_norm, 5)

    def test_five_table_excel_template_upload_and_quality_table(self):
        tpl = self.client.get("/api/v1/datasets/template-5-tables.xlsx")
        self.assertEqual(tpl.status_code, 200)
        xlsx = tpl.content
        self.assertTrue(xlsx.startswith(b"PK"))

        up = self.client.post(
            "/api/v1/datasets/upload-excel",
            headers={**self.auth, "Content-Type": "application/octet-stream"},
            content=xlsx,
        )
        self.assertEqual(up.status_code, 201, up.text)
        body = up.json()
        ds_id = body["id"]
        self.assertEqual(body["items"], 3)
        self.assertEqual(body["weeks"], 60)
        self.assertEqual(len(body["metadata"]["qualityTable"]), 4)

        # Kiểm tra bộ dữ liệu đã lưu cục bộ trong SQLite và mở được trên overview + item
        cat = self.client.get("/api/v1/datasets")
        self.assertEqual(cat.status_code, 200)
        self.assertTrue(any(row["id"] == ds_id and row["sourceKind"] == "excel-5" for row in cat.json()))

        ov = self.client.post(f"/api/v1/{ds_id}/overview", json={})
        self.assertEqual(ov.status_code, 200)
        self.assertEqual(ov.json()["sourceKind"], "excel-5")
        self.assertEqual(len(ov.json()["qualityTable"]), 4)
        # VT01 có 1 đơn hàng chờ về (60 chiếc) từ bảng DonDatHang
        vt01 = next(item for item in ov.json()["items"] if item["code"] == "VT01")
        self.assertEqual(vt01["pendingQty"], 60)

    def test_three_scenarios_pending_orders_and_moq(self):
        base = self.client.post("/api/v1/demo/item?code=VT01").json()
        self.assertEqual(len(base["predictionsLow"]), len(base["predictions"]))
        self.assertEqual(len(base["predictionsHigh"]), len(base["predictions"]))
        for lo, mid, hi in zip(base["predictionsLow"], base["predictions"], base["predictionsHigh"]):
            self.assertLessEqual(lo, mid + 1e-6)
            self.assertLessEqual(mid, hi + 1e-6)
        self.assertIn("reason", base["lots"][0])
        self.assertIn(base["lots"][0]["status"], {"Quá hạn", "Cao", "Trung bình", "Thấp", "Chưa đủ cơ sở"})

        # Với tồn ít và MOQ lớn, lượng đề xuất khi > 0 phải >= MOQ
        with_moq = self.client.post(
            "/api/v1/demo/item?code=VT01",
            json={"lead": 4, "pack": 10, "reserve": 300, "shelf": 12, "target": 0.95, "cost": 1800, "moq": 250, "pending": []},
        ).json()
        self.assertGreaterEqual(with_moq["suggestions"]["A"], 250)
        self.assertGreaterEqual(with_moq["suggestions"]["C"], 250)

        # Thêm hàng chờ về lớn -> lượng đề xuất phải giảm xuống
        with_pending = self.client.post(
            "/api/v1/demo/item?code=VT01",
            json={"lead": 4, "pack": 10, "reserve": 300, "shelf": 12, "target": 0.95, "cost": 1800, "moq": 0,
                  "pending": [{"weeksAway": 1, "quantity": 500}]},
        ).json()
        self.assertLess(with_pending["suggestions"]["C"], with_moq["suggestions"]["C"])
        self.assertEqual(with_pending["pendingInbound"], 500)

    def test_evaluation_subgroups_permutation_importance_and_local_research_run(self):
        run = self.client.post(
            "/api/v1/research/runs",
            json={"kind": "evaluation", "dataset": "demo", "code": "VT01", "periods": 13, "tune": False},
        )
        self.assertEqual(run.status_code, 200, run.text)
        data = run.json()
        res = data["result"]
        model_names = [m["Mô hình"] for m in res["metrics"]]
        self.assertEqual(tuple(model_names), MODELS)
        self.assertIn("Ngây thơ (tuần trước)", model_names)
        self.assertIsNotNone(res["scenarioCoverage"])
        self.assertEqual(len(res["subgroups"]), 2)
        self.assertEqual(len(res["permutationImportance"]), len(FEATURE_NAMES))
        self.assertIn("demandGroup", res["trainingProfile"])

        # Tải lại hồ sơ nghiên cứu đã lưu từ SQLite
        fetched = self.client.get(f"/api/v1/research/runs/{data['id']}")
        self.assertEqual(fetched.status_code, 200)
        self.assertEqual(fetched.json()["id"], data["id"])

    def test_sensitivity_analysis_and_excel_pdf_exports(self):
        sens = self.client.post(
            "/api/v1/demo/item/sensitivity?code=VT01",
            json={
                "periods": 13,
                "opening": 100,
                "settings": {"lead": 2, "pack": 10, "reserve": 15, "shelf": 8, "target": 0.95, "cost": 1800},
            },
        )
        self.assertEqual(sens.status_code, 200, sens.text)
        sbody = sens.json()
        self.assertGreaterEqual(len(sbody["reserveSweep"]), 3)
        self.assertGreaterEqual(len(sbody["leadSweep"]), 2)
        self.assertGreaterEqual(len(sbody["shelfSweep"]), 2)

        # Xuất Excel Bảng 15.1 -> 15.6
        xlsx_res = self.client.post("/api/v1/demo/reports/excel", json={})
        self.assertEqual(xlsx_res.status_code, 200)
        wb = openpyxl.load_workbook(BytesIO(xlsx_res.content))
        self.assertEqual(
            wb.sheetnames,
            [
                "Bang_15_1_DacDiem",
                "Bang_15_2_ChatLuong",
                "Bang_15_3_DuBao",
                "Bang_15_4_NhomNhuCau",
                "Bang_15_5_TonDu3KichBan",
                "Bang_15_6_MoPhongABC",
                "Bang_15_7_ThuNghiemSUS",
            ],
        )
        self.assertGreater(wb["Bang_15_3_DuBao"].max_row, 5)

        # Xuất Phiếu đề xuất PDF
        pdf_res = self.client.post("/api/v1/demo/reports/pdf", json={})
        self.assertEqual(pdf_res.status_code, 200)
        self.assertTrue(pdf_res.content.startswith(b"%PDF-"))
        self.assertGreater(len(pdf_res.content), 2000)

    def test_usability_sus_submission_and_table_15_7(self):
        kit = self.client.get("/api/v1/usability/kit?dataset=demo")
        self.assertEqual(kit.status_code, 200)
        self.assertEqual(len(kit.json()["scenarios"]), 5)
        self.assertEqual(len(kit.json()["susQuestions"]), 10)

        # Không cho ghi họ tên có khoảng trắng (yêu cầu mã hóa Mục 14.12)
        bad = self.client.post(
            "/api/v1/usability/submissions",
            json={
                "participantCode": "Nguyen Van A",
                "roleTitle": "Cán bộ kho",
                "datasetId": "demo",
                "durationSeconds": 180,
                "selectedIndices": [0, 2, 0, 1, 1],
                "susAnswers": [5, 1, 5, 1, 5, 1, 5, 1, 5, 1],
            },
        )
        self.assertEqual(bad.status_code, 422)

        sub1 = self.client.post(
            "/api/v1/usability/submissions",
            json={
                "participantCode": "CB01",
                "roleTitle": "Dược sĩ khoa Dược",
                "datasetId": "demo",
                "durationSeconds": 210,
                "selectedIndices": [2, 2, 0, 1, 1],
                "susAnswers": [5, 1, 5, 1, 5, 1, 5, 1, 5, 1],
                "openUseful": "Cảnh báo lô trực quan",
            },
        )
        self.assertEqual(sub1.status_code, 201, sub1.text)
        self.assertEqual(sub1.json()["session"]["susScore"], 100.0)

        sub2 = self.client.post(
            "/api/v1/usability/submissions",
            json={
                "participantCode": "CB02",
                "roleTitle": "Cán bộ kho",
                "datasetId": "demo",
                "durationSeconds": 240,
                "selectedIndices": [2, 2, 0, 1, 1],
                "susAnswers": [4, 2, 4, 2, 4, 2, 4, 2, 4, 2],
            },
        )
        self.assertEqual(sub2.status_code, 201)
        self.assertEqual(sub2.json()["session"]["susScore"], 75.0)
        self.assertEqual(sub2.json()["summary"]["count"], 2)
        self.assertEqual(sub2.json()["summary"]["medianSus"], 87.5)

    def test_system_profile_budget_summary_and_fefo_schedule(self):
        prof = self.client.get("/api/v1/system/profile")
        self.assertEqual(prof.status_code, 200)
        self.assertIn("unitName", prof.json())

        # Khách không được sửa thông tin đơn vị
        denied = self.client.put(
            "/api/v1/system/profile",
            json={"unitName": "BV A", "departmentName": "Khoa Dược", "defaultDatasetLabel": "Kho 2026"},
        )
        self.assertEqual(denied.status_code, 401)

        updated = self.client.put(
            "/api/v1/system/profile",
            headers=self.auth,
            json={"unitName": "Bệnh viện Hữu nghị", "departmentName": "Khoa Dược", "defaultDatasetLabel": "Kho 2026"},
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["unitName"], "Bệnh viện Hữu nghị")

        ov = self.client.post("/api/v1/demo/overview", json={}).json()
        self.assertIn("budgetSummary", ov)
        self.assertIn("budgetC", ov["budgetSummary"])

        det = self.client.post("/api/v1/demo/item?code=VT01").json()
        self.assertIn("lotSchedule", det)
        self.assertTrue(len(det["lotSchedule"]["VT01-A"]) > 0)

    def test_new_item_cold_start_lots_transactions_persistent_settings_and_backup(self):
        # 1. Thêm vật tư mới chưa từng có trong hệ thống (VT05) kèm lô đầu tiên
        created = self.client.post(
            "/api/v1/demo/catalog/items",
            headers=self.auth,
            json={
                "code": "VT05",
                "name": "Khẩu trang N95",
                "unit": "chiếc",
                "pack": 20,
                "cost": 12000,
                "moq": 40,
                "leadWeeks": 2,
                "reserve": 20,
                "shelf": 12,
                "initialDemand": 35,
                "initialLotCode": "VT05-L01",
                "initialLotQty": 100,
                "initialLotExpiry": "2027-02-01",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)

        # 2. Kiểm tra chế độ Cold-start hoạt động bình thường trên Overview & Item detail (không lỗi 52 tuần)
        ov = self.client.post("/api/v1/demo/overview", json={}).json()
        vt05 = next((i for i in ov["items"] if i["code"] == "VT05"), None)
        self.assertIsNotNone(vt05)
        self.assertEqual(vt05["forecastMode"], "cold-start")
        self.assertEqual(vt05["available"], 100)
        self.assertAlmostEqual(vt05["prediction"], 35.0, places=1)

        # 3. Nhập thêm lô mới và ghi giao dịch xuất sử dụng (tự động trừ FEFO)
        lot2 = self.client.post(
            "/api/v1/demo/catalog/items/VT05/lots",
            headers=self.auth,
            json={"lotCode": "VT05-L02", "quantity": 50, "expiry": "2027-06-01", "cost": 12000},
        )
        self.assertEqual(lot2.status_code, 201)

        tx = self.client.post(
            "/api/v1/demo/catalog/items/VT05/transactions",
            headers=self.auth,
            json={"lotCode": "AUTO", "txDate": "2026-12-01", "txType": "xuất sử dụng", "quantity": 30, "note": "Khoa Cấp cứu"},
        )
        self.assertEqual(tx.status_code, 201)

        det = self.client.post("/api/v1/demo/item?code=VT05").json()
        self.assertEqual(det["available"], 120)
        self.assertEqual(det["observedWeeks"], 1)
        self.assertEqual(len(det["transactions"]), 1)

        # 4. Kiểm định ML trên mã mới (<52 tuần) phải trả 422 giải thích rõ Mục 14.3
        ev = self.client.get("/api/v1/demo/item/evaluation?code=VT05&periods=13")
        self.assertEqual(ev.status_code, 422)
        self.assertIn("52 tuần", ev.json()["detail"])

        # 5. Lưu cố định cấu hình vật tư xuống DB
        saved = self.client.put(
            "/api/v1/demo/items/VT05/settings",
            headers=self.auth,
            json={"lead": 3, "pack": 20, "reserve": 40, "shelf": 16, "target": 0.96, "cost": 12000, "moq": 40, "pending": []},
        )
        self.assertEqual(saved.status_code, 200)
        det_after = self.client.post("/api/v1/demo/item?code=VT05").json()
        self.assertTrue(det_after["settingsPersisted"])
        self.assertEqual(det_after["settings"]["lead"], 3)
        self.assertEqual(det_after["settings"]["reserve"], 40)

        # 6. Excel NCKH vẫn xuất thành công khi có mã mới (< 52 tuần)
        ex = self.client.post("/api/v1/demo/reports/excel", json={})
        self.assertEqual(ex.status_code, 200)

        # 7. Admin tải được bản sao lưu SQLite hợp lệ
        bk = self.client.get("/api/v1/system/backup", headers=self.auth)
        self.assertEqual(bk.status_code, 200)
        self.assertTrue(bk.content.startswith(b"SQLite format 3"))

        # 8. Sửa thông tin vật tư mới, xóa lô nhập bổ sung, xóa vật tư mới & bảo vệ mã gốc
        patched = self.client.patch(
            "/api/v1/demo/catalog/items/VT05",
            headers=self.auth,
            json={"name": "Khẩu trang N95 chuẩn y tế", "initialDemand": 50},
        )
        self.assertEqual(patched.status_code, 200)
        self.assertEqual(patched.json()["name"], "Khẩu trang N95 chuẩn y tế")

        del_lot = self.client.delete("/api/v1/demo/catalog/items/VT05/lots/VT05-L02", headers=self.auth)
        self.assertEqual(del_lot.status_code, 200)
        det_after_lot = self.client.post("/api/v1/demo/item?code=VT05").json()
        self.assertEqual(det_after_lot["available"], 70)

        # Không cho xóa mã gốc VT01
        protect_base = self.client.delete("/api/v1/demo/catalog/items/VT01", headers=self.auth)
        self.assertEqual(protect_base.status_code, 422)

        # Xóa vật tư mới VT05
        del_item = self.client.delete("/api/v1/demo/catalog/items/VT05", headers=self.auth)
        self.assertEqual(del_item.status_code, 200)
        ov_after = self.client.post("/api/v1/demo/overview", json={}).json()
        self.assertFalse(any(i["code"] == "VT05" for i in ov_after["items"]))
