"""Quản lý tài khoản, xác thực phiên JWT/Basic, và nhật ký hệ thống."""

from __future__ import annotations

from dataclasses import dataclass
import logging
import secrets
from secrets import compare_digest

from backend.application import permissions
from backend.application.exceptions import (
    Conflict,
    Forbidden,
    NotFound,
    TooManyRequests,
    Unauthorized,
    ValidationFailed,
)
from backend.infrastructure.app_db import AppDatabase
from backend.infrastructure.security import (
    DUMMY_HASH,
    LoginThrottle,
    TokenService,
    hash_password,
    verify_password,
)
from backend.settings import AppSettings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Principal:
    username: str
    display_name: str
    role: str
    permissions: frozenset[str]
    is_anonymous: bool = False

    def has(self, permission: str) -> bool:
        return permission in self.permissions

    def to_dict(self) -> dict:
        return {
            "username": self.username,
            "displayName": self.display_name,
            "role": self.role,
            "roleName": permissions.ROLES.get(self.role, {}).get("name", self.role),
            "permissions": sorted(self.permissions),
            "authenticated": not self.is_anonymous,
        }


ANONYMOUS = Principal(
    username="guest",
    display_name="Khách (chỉ xem)",
    role="viewer",
    permissions=permissions.permissions_for("viewer"),
    is_anonymous=True,
)


class AuthService:
    def __init__(self, db: AppDatabase, settings: AppSettings):
        self.db = db
        self.settings = settings
        secret = settings.auth_secret or secrets.token_hex(32)
        if not settings.auth_secret:
            logger.warning("INVENTORY_AUTH_SECRET chưa đặt; dùng khóa phiên tạm trong bộ nhớ.")
        self.tokens = TokenService(secret, settings.token_minutes)
        self.throttle = LoginThrottle(settings.login_max_failures, settings.login_lock_seconds)

    def bootstrap(self) -> None:
        self.db.migrate()
        if self.db.count_users() > 0:
            return
        admin_pw = self.settings.admin_password or (
            "Admin@12345" if self.settings.is_development else None
        )
        if admin_pw:
            self.db.insert_user(
                self.settings.admin_user,
                "Quản trị viên",
                "admin",
                hash_password(admin_pw),
            )
            logger.info("Đã khởi tạo tài khoản quản trị mặc định.", extra={"username": self.settings.admin_user})
        elif self.settings.legacy_editor_password:
            self.db.insert_user(
                self.settings.legacy_editor_user,
                "Biên tập viên",
                "editor",
                hash_password(self.settings.legacy_editor_password),
            )
            logger.info("Đã khởi tạo tài khoản biên tập từ biến môi trường.", extra={"username": self.settings.legacy_editor_user})
        else:
            # Chế độ chạy cục bộ nhanh: vẫn có tài khoản admin mặc định nếu chưa cấu hình
            self.db.insert_user(
                self.settings.admin_user,
                "Quản trị viên",
                "admin",
                hash_password("Admin@12345"),
            )
            logger.warning(
                "Khởi tạo tài khoản quản trị mặc định (admin / Admin@12345). "
                "Hãy đặt INVENTORY_ADMIN_PASSWORD hoặc đổi mật khẩu khi triển khai."
            )

    def _principal_from_row(self, row: dict) -> Principal:
        role = row["role"]
        return Principal(
            username=row["username"],
            display_name=row["display_name"],
            role=role,
            permissions=permissions.permissions_for(role),
            is_anonymous=False,
        )

    def authenticate_credentials(self, username: str, password: str, ip: str | None = None) -> Principal:
        username = username.strip()
        key = (username.lower(), ip or "")
        locked = self.throttle.locked_for(key)
        if locked > 0:
            self.db.write_audit(
                username=username, action="auth.login", detail={"reason": "locked", "retryAfter": locked},
                ip=ip, success=False,
            )
            raise TooManyRequests(f"Đăng nhập sai quá nhiều lần. Thử lại sau {locked} giây.")

        row = self.db.get_user(username)
        if row is not None:
            ok = verify_password(password, row["password_hash"])
            if ok and not row["is_active"]:
                self.db.write_audit(
                    username=row["username"], action="auth.login", detail={"reason": "inactive"},
                    ip=ip, success=False,
                )
                raise Forbidden("Tài khoản đã bị vô hiệu hóa.")
            if ok:
                self.throttle.reset(key)
                self.db.touch_login(row["username"])
                self.db.write_audit(username=row["username"], action="auth.login", ip=ip, success=True)
                return self._principal_from_row(row)
        else:
            # Cân bằng thời gian và hỗ trợ tài khoản legacy INVENTORY_EDITOR_PASSWORD nếu có.
            verify_password(password, DUMMY_HASH)
            if self.settings.legacy_editor_password:
                u_ok = compare_digest(username.encode(), self.settings.legacy_editor_user.encode())
                p_ok = compare_digest(password.encode(), self.settings.legacy_editor_password.encode())
                if u_ok and p_ok:
                    self.throttle.reset(key)
                    self.db.write_audit(username=username, action="auth.login", detail={"mode": "legacy"},
                                        ip=ip, success=True)
                    return Principal(
                        username=self.settings.legacy_editor_user,
                        display_name="Biên tập viên",
                        role="editor",
                        permissions=permissions.permissions_for("editor"),
                    )

        self.throttle.fail(key)
        self.db.write_audit(username=username, action="auth.login", detail={"reason": "invalid"},
                            ip=ip, success=False)
        raise Unauthorized("Sai tài khoản hoặc mật khẩu.")

    def login(self, username: str, password: str, ip: str | None = None) -> dict:
        principal = self.authenticate_credentials(username, password, ip=ip)
        row = self.db.get_user(principal.username)
        version = row["token_version"] if row else 0
        token, expires = self.tokens.issue(principal.username, principal.role, version)
        return {
            "accessToken": token,
            "tokenType": "Bearer",
            "expiresAt": expires,
            "user": principal.to_dict(),
        }

    def authenticate_bearer(self, token: str) -> Principal:
        claims = self.tokens.verify(token)
        if not claims or not claims.get("sub"):
            raise Unauthorized("Phiên đăng nhập đã hết hạn hoặc không hợp lệ.")
        username = claims["sub"]
        row = self.db.get_user(username)
        if row is not None:
            if not row["is_active"]:
                raise Forbidden("Tài khoản đã bị vô hiệu hóa.")
            if row["token_version"] != claims.get("ver"):
                raise Unauthorized("Phiên đăng nhập đã bị thu hồi. Hãy đăng nhập lại.")
            return self._principal_from_row(row)
        if self.settings.legacy_editor_password and username == self.settings.legacy_editor_user:
            return Principal(
                username=username,
                display_name="Biên tập viên",
                role="editor",
                permissions=permissions.permissions_for("editor"),
            )
        raise Unauthorized("Tài khoản không còn tồn tại.")

    def change_password(self, actor: Principal, current: str, new: str, ip: str | None = None) -> None:
        row = self.db.get_user(actor.username)
        if row is None:
            raise ValidationFailed("Tài khoản từ biến môi trường không hỗ trợ đổi mật khẩu trực tuyến.")
        if not verify_password(current, row["password_hash"]):
            raise ValidationFailed("Mật khẩu hiện tại không đúng.")
        self.db.update_user(row["username"], password_hash=hash_password(new))
        self.db.write_audit(username=actor.username, action="auth.change_password", ip=ip)

    # ----- Quản lý người dùng (Admin) --------------------------------------------------------
    def list_users(self) -> list[dict]:
        return [self._public_user(row) for row in self.db.list_users()]

    def create_user(self, actor: Principal, username: str, display_name: str, role: str, password: str,
                    ip: str | None = None) -> dict:
        if not permissions.is_valid_role(role):
            raise ValidationFailed("Vai trò không hợp lệ.")
        if self.db.get_user(username) is not None:
            raise Conflict("Tên đăng nhập đã tồn tại.")
        self.db.insert_user(username, display_name.strip(), role, hash_password(password))
        self.db.write_audit(
            username=actor.username, action="user.create", entity="user", entity_id=username,
            detail={"role": role, "displayName": display_name.strip()}, ip=ip,
        )
        return self._public_user(self.db.get_user(username))

    def update_user(self, actor: Principal, username: str, *, display_name: str | None = None,
                    role: str | None = None, is_active: bool | None = None, ip: str | None = None) -> dict:
        target = self.db.get_user(username)
        if target is None:
            raise NotFound("Không tìm thấy người dùng.")
        if role is not None and not permissions.is_valid_role(role):
            raise ValidationFailed("Vai trò không hợp lệ.")

        # Không cho phép vô hiệu hóa hoặc hạ quyền quản trị viên hoạt động cuối cùng.
        demoting_last_admin = target["role"] == "admin" and target["is_active"] and (
            (role is not None and role != "admin") or (is_active is False)
        )
        if demoting_last_admin and self.db.count_active_admins() <= 1:
            raise ValidationFailed("Phải giữ ít nhất một quản trị viên đang hoạt động.")

        changes = {}
        if display_name is not None:
            changes["display_name"] = display_name.strip()
        if role is not None:
            changes["role"] = role
        if is_active is not None:
            changes["is_active"] = int(is_active)

        self.db.update_user(target["username"], **changes)
        self.db.write_audit(
            username=actor.username, action="user.update", entity="user", entity_id=target["username"],
            detail=changes, ip=ip,
        )
        return self._public_user(self.db.get_user(target["username"]))

    def reset_password(self, actor: Principal, username: str, new_password: str, ip: str | None = None) -> None:
        target = self.db.get_user(username)
        if target is None:
            raise NotFound("Không tìm thấy người dùng.")
        self.db.update_user(target["username"], password_hash=hash_password(new_password))
        self.db.write_audit(
            username=actor.username, action="user.reset_password", entity="user",
            entity_id=target["username"], ip=ip,
        )

    @staticmethod
    def _public_user(row: dict) -> dict:
        return {
            "username": row["username"],
            "displayName": row["display_name"],
            "role": row["role"],
            "roleName": permissions.ROLES.get(row["role"], {}).get("name", row["role"]),
            "isActive": bool(row["is_active"]),
            "createdUtc": row["created_utc"],
            "lastLoginUtc": row["last_login_utc"],
        }
