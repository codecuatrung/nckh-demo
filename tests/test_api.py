"""Kiểm thử tích hợp cho API v1, xác thực JWT/Basic, phân quyền vai trò và nhật ký hệ thống."""

from __future__ import annotations

import base64
from pathlib import Path
import tempfile
from unittest import TestCase

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.settings import AppSettings
from inventory import reviews as review_store


class ApiIntegrationTests(TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_reviews_db = review_store.DATABASE
        review_store.DATABASE = self.tmp / "reviews.sqlite3"
        self.settings = AppSettings(
            environment="Testing",
            app_db=self.tmp / "app.sqlite3",
            auth_secret="unit-test-secret-key",
            admin_user="admin",
            admin_password="AdminPassword1!",
            login_max_failures=3,
            login_lock_seconds=60,
        )
        self.app = create_app(self.settings)
        self.client = TestClient(self.app)

    def tearDown(self):
        review_store.DATABASE = self.prev_reviews_db

    def _login(self, username: str, password: str) -> str:
        res = self.client.post("/api/v1/auth/login", json={"username": username, "password": password})
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()["accessToken"]

    def _bearer(self, token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    def test_system_health_and_meta(self):
        live = self.client.get("/health/live")
        self.assertEqual(live.status_code, 200)
        self.assertEqual(live.json()["status"], "Healthy")
        self.assertIn("x-request-id", live.headers)

        ready = self.client.get("/health/ready")
        self.assertEqual(ready.status_code, 200)
        self.assertEqual(ready.json()["checks"]["appDb"]["status"], "Healthy")

        meta = self.client.get("/api/v1/meta")
        self.assertEqual(meta.status_code, 200)
        self.assertEqual(meta.json()["environment"], "Testing")

    def test_guest_me_and_permission_enforcement(self):
        me = self.client.get("/api/v1/me")
        self.assertEqual(me.status_code, 200)
        body = me.json()
        self.assertFalse(body["authenticated"])
        self.assertEqual(body["role"], "viewer")
        self.assertNotIn("users.manage", body["permissions"])

        # Khách không được truy cập quản trị hoặc lưu quyết định
        for path in ("/api/v1/users", "/api/v1/roles", "/api/v1/audit-logs"):
            res = self.client.get(path)
            self.assertEqual(res.status_code, 401)
            self.assertEqual(res.headers["content-type"], "application/problem+json")
            self.assertIn("traceId", res.json())

    def test_auth_login_throttle_and_password_change_revokes_token(self):
        for _ in range(3):
            bad = self.client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong"})
            self.assertEqual(bad.status_code, 401)

        locked = self.client.post("/api/v1/auth/login", json={"username": "admin", "password": "AdminPassword1!"})
        self.assertEqual(locked.status_code, 429)

        # Reset throttle để kiểm tra đổi mật khẩu
        self.app.state.auth.throttle._failures.clear()
        token = self._login("admin", "AdminPassword1!")
        changed = self.client.post(
            "/api/v1/auth/change-password",
            headers=self._bearer(token),
            json={"currentPassword": "AdminPassword1!", "newPassword": "NewPassword2!"},
        )
        self.assertEqual(changed.status_code, 200)

        # Token cũ phải bị từ chối sau khi đổi mật khẩu
        old_use = self.client.get("/api/v1/users", headers=self._bearer(token))
        self.assertEqual(old_use.status_code, 401)

        new_token = self._login("admin", "NewPassword2!")
        self.assertEqual(self.client.get("/api/v1/users", headers=self._bearer(new_token)).status_code, 200)

    def test_rbac_users_roles_and_last_admin_guard(self):
        admin_token = self._login("admin", "AdminPassword1!")

        # Không thể vô hiệu hóa quản trị viên cuối cùng
        block = self.client.patch(
            "/api/v1/users/admin",
            headers=self._bearer(admin_token),
            json={"isActive": False},
        )
        self.assertEqual(block.status_code, 422)

        # Tạo tài khoản Thủ kho (editor)
        created = self.client.post(
            "/api/v1/users",
            headers=self._bearer(admin_token),
            json={"username": "thukho", "displayName": "Thủ kho A", "role": "editor", "password": "EditorPass1!"},
        )
        self.assertEqual(created.status_code, 201)

        editor_token = self._login("thukho", "EditorPass1!")
        # Editor xem được audit-logs nhưng bị chặn ở users & roles
        self.assertEqual(self.client.get("/api/v1/audit-logs", headers=self._bearer(editor_token)).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/users", headers=self._bearer(editor_token)).status_code, 403)
        self.assertEqual(self.client.get("/api/v1/roles", headers=self._bearer(editor_token)).status_code, 403)

        # Admin xem được ma trận vai trò
        roles = self.client.get("/api/v1/roles", headers=self._bearer(admin_token))
        self.assertEqual(roles.status_code, 200)
        self.assertEqual(len(roles.json()["roles"]), 3)

    def test_planning_overview_item_reviews_and_legacy_alias(self):
        # Kiểm tra cả /api/v1 và /api tương thích ngược (VatTuTieuHao.Cli)
        ov1 = self.client.post("/api/v1/demo/overview", json={})
        self.assertEqual(ov1.status_code, 200)
        self.assertEqual(len(ov1.json()["items"]), 4)

        ov_legacy = self.client.post("/api/demo/overview", json={})
        self.assertEqual(ov_legacy.status_code, 200)
        self.assertEqual(len(ov_legacy.json()["items"]), 4)

        detail = self.client.post("/api/v1/demo/item?code=VT01")
        self.assertEqual(detail.status_code, 200)
        suggested = detail.json()["suggestions"]["C"]
        settings = detail.json()["settings"]

        # Lưu quyết định bằng Basic Auth tương thích ngược
        basic = base64.b64encode(b"admin:AdminPassword1!").decode()
        bad_pack = self.client.post(
            "/api/v1/demo/item/reviews?code=VT01",
            headers={"Authorization": f"Basic {basic}"},
            json={"settings": settings, "approved": suggested + 1, "note": "Thử lẻ"},
        )
        self.assertEqual(bad_pack.status_code, 422)

        ok = self.client.post(
            "/api/v1/demo/item/reviews?code=VT01",
            headers={"Authorization": f"Basic {basic}"},
            json={"settings": settings, "approved": suggested, "note": ""},
        )
        self.assertEqual(ok.status_code, 201)

        hist = self.client.get("/api/v1/demo/item/reviews?code=VT01")
        self.assertEqual(hist.status_code, 200)
        self.assertEqual(hist.json()[0]["reviewer"], "admin")

        # Audit log ghi nhận hành động order.review
        admin_token = self._login("admin", "AdminPassword1!")
        logs = self.client.get("/api/v1/audit-logs?action=order.review", headers=self._bearer(admin_token))
        self.assertEqual(logs.status_code, 200)
        self.assertGreaterEqual(logs.json()["total"], 1)

    def test_default_editor_and_viewer_bootstrap_accounts(self):
        editor_token = self._login("editor", "Editor@12345")
        me_editor = self.client.get("/api/v1/me", headers=self._bearer(editor_token))
        self.assertEqual(me_editor.status_code, 200)
        self.assertEqual(me_editor.json()["role"], "editor")
        self.assertIn("orders.approve", me_editor.json()["permissions"])
        self.assertNotIn("users.manage", me_editor.json()["permissions"])

        viewer_token = self._login("viewer", "Viewer@12345")
        me_viewer = self.client.get("/api/v1/me", headers=self._bearer(viewer_token))
        self.assertEqual(me_viewer.status_code, 200)
        self.assertEqual(me_viewer.json()["role"], "viewer")
        self.assertNotIn("orders.approve", me_viewer.json()["permissions"])
        self.assertEqual(self.client.get("/api/v1/audit-logs", headers=self._bearer(viewer_token)).status_code, 403)
