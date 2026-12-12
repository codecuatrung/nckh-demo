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
    hash_token,
    validate_password_strength,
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
        if settings.strict_production and (not settings.auth_secret or len(settings.auth_secret) < 32):
            raise RuntimeError(
                "INVENTORY_STRICT_PRODUCTION=true yêu cầu đặt INVENTORY_AUTH_SECRET tối thiểu 32 ký tự."
            )
        secret = settings.auth_secret or secrets.token_hex(32)
        if not settings.auth_secret:
            logger.warning("INVENTORY_AUTH_SECRET chưa đặt; dùng khóa phiên tạm trong bộ nhớ.")
        self.tokens = TokenService(secret, settings.token_minutes)
        self.throttle = LoginThrottle(settings.login_max_failures, settings.login_lock_seconds)

    def bootstrap(self) -> None:
        self.db.migrate()
        if self.db.count_users() > 0:
            return
        if self.settings.strict_production:
            if not self.settings.admin_password:
                raise RuntimeError(
                    "INVENTORY_STRICT_PRODUCTION=true yêu cầu đặt INVENTORY_ADMIN_PASSWORD khi khởi tạo CSDL mới."
                )
            weak_err = validate_password_strength(self.settings.admin_password)
            if weak_err:
                raise RuntimeError(f"INVENTORY_ADMIN_PASSWORD chưa đạt chuẩn bảo mật: {weak_err}")
            self.db.insert_user(
                self.settings.admin_user,
                "Quản trị viên",
                "admin",
                hash_password(self.settings.admin_password),
            )
            logger.info("Đã khởi tạo tài khoản quản trị ở chế độ Strict Production.", extra={"username": self.settings.admin_user})
            return
        admin_pw = self.settings.admin_password or "Admin@12345"
        editor_pw = self.settings.legacy_editor_password or "Editor@12345"
        viewer_pw = self.settings.viewer_password or "Viewer@12345"

        defaults = (
            (self.settings.admin_user, "Quản trị viên", "admin", admin_pw),
            (self.settings.legacy_editor_user, "Thủ kho / Biên tập", "editor", editor_pw),
            (self.settings.viewer_user, "Người xem", "viewer", viewer_pw),
        )
        seen: set[str] = set()
        for username, display_name, role, password in defaults:
            key = username.strip().lower()
            if not key or key in seen:
                continue
            seen.add(key)
            self.db.insert_user(username.strip(), display_name, role, hash_password(password))

        if self.settings.admin_password:
            logger.info("Đã khởi tạo tài khoản mặc định cho các vai trò.", extra={"username": self.settings.admin_user})
        else:
            logger.warning(
                "Khởi tạo tài khoản mặc định (admin / Admin@12345, editor / Editor@12345, viewer / Viewer@12345). "
                "Hãy đặt biến môi trường mật khẩu hoặc đổi mật khẩu khi triển khai."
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
        refresh_raw, refresh_hash, refresh_exp = self.tokens.issue_refresh(self.settings.refresh_token_days)
        family_id = secrets.token_hex(12)
        self.db.store_refresh_token(refresh_hash, principal.username, family_id, refresh_exp, ip)
        return {
            "accessToken": token,
            "refreshToken": refresh_raw,
            "tokenType": "Bearer",
            "expiresAt": expires,
            "refreshExpiresAt": refresh_exp,
            "user": principal.to_dict(),
        }

    def refresh_session(self, refresh_token: str, ip: str | None = None) -> dict:
        import time as _time

        now = int(_time.time())
        self.db.purge_expired_tokens(now)
        token_hash = hash_token(refresh_token.strip())
        record = self.db.get_refresh_token(token_hash)
        if record is None:
            raise Unauthorized("Refresh token không hợp lệ hoặc đã hết hạn.")
        if record["revoked"]:
            # Phát hiện tái sử dụng refresh token đã xoay vòng -> thu hồi toàn bộ chuỗi phiên!
            self.db.revoke_refresh_family(record["family_id"])
            self.db.write_audit(
                username=record["username"],
                action="auth.refresh_reuse_detected",
                detail={"familyId": record["family_id"]},
                ip=ip,
                success=False,
            )
            raise Unauthorized("Phát hiện dấu hiệu tái sử dụng phiên cũ. Toàn bộ phiên đã bị thu hồi để bảo mật.")
        if record["expires_at"] < now:
            self.db.revoke_refresh_token(token_hash)
            raise Unauthorized("Refresh token đã hết hạn. Vui lòng đăng nhập lại.")
        row = self.db.get_user(record["username"])
        if row is None or not row["is_active"]:
            self.db.revoke_refresh_family(record["family_id"])
            raise Unauthorized("Tài khoản không còn hoạt động.")

        # Xoay vòng refresh token mới trong cùng family
        self.db.revoke_refresh_token(token_hash)
        principal = self._principal_from_row(row)
        access_tok, expires = self.tokens.issue(principal.username, principal.role, row["token_version"])
        new_raw, new_hash, new_exp = self.tokens.issue_refresh(self.settings.refresh_token_days)
        self.db.store_refresh_token(new_hash, principal.username, record["family_id"], new_exp, ip)
        self.db.write_audit(username=principal.username, action="auth.refresh", ip=ip, success=True)
        return {
            "accessToken": access_tok,
            "refreshToken": new_raw,
            "tokenType": "Bearer",
            "expiresAt": expires,
            "refreshExpiresAt": new_exp,
            "user": principal.to_dict(),
        }

    def logout(
        self,
        bearer_token: str | None,
        refresh_token: str | None = None,
        *,
        all_sessions: bool = False,
        ip: str | None = None,
    ) -> dict:
        import time as _time

        username = None
        if bearer_token:
            claims = self.tokens.verify(bearer_token)
            if claims:
                username = claims.get("sub")
                jti = claims.get("jti")
                exp = int(claims.get("exp") or (_time.time() + 3600))
                if jti:
                    self.db.revoke_jti(jti, exp)
        if refresh_token:
            rec = self.db.get_refresh_token(hash_token(refresh_token.strip()))
            if rec:
                username = username or rec["username"]
                self.db.revoke_refresh_family(rec["family_id"])
        if all_sessions and username:
            self.db.revoke_all_user_refresh_tokens(username)
            row = self.db.get_user(username)
            if row:
                # Tăng token_version để vô hiệu hóa mọi access token trên mọi thiết bị
                self.db.update_user(username, role=row["role"])
        if username:
            self.db.write_audit(
                username=username,
                action="auth.logout",
                detail={"allSessions": all_sessions},
                ip=ip,
                success=True,
            )
        return {"loggedOut": True, "allSessions": all_sessions}

    def authenticate_bearer(self, token: str) -> Principal:
        claims = self.tokens.verify(token)
        if not claims or not claims.get("sub"):
            raise Unauthorized("Phiên đăng nhập đã hết hạn hoặc không hợp lệ.")
        if self.db.is_jti_revoked(claims.get("jti")):
            raise Unauthorized("Phiên đăng nhập đã đăng xuất. Vui lòng đăng nhập lại.")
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
        weak_err = validate_password_strength(new)
        if weak_err:
            raise ValidationFailed(weak_err)
        self.db.update_user(row["username"], password_hash=hash_password(new))
        self.db.revoke_all_user_refresh_tokens(row["username"])
        self.db.write_audit(username=actor.username, action="auth.change_password", ip=ip)

    # ----- Quản lý người dùng (Admin) --------------------------------------------------------
    def list_users(self) -> list[dict]:
        return [self._public_user(row) for row in self.db.list_users()]

    def create_user(self, actor: Principal, username: str, display_name: str, role: str, password: str,
                    ip: str | None = None) -> dict:
        if not permissions.is_valid_role(role):
            raise ValidationFailed("Vai trò không hợp lệ.")
        weak_err = validate_password_strength(password)
        if weak_err:
            raise ValidationFailed(weak_err)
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
        weak_err = validate_password_strength(new_password)
        if weak_err:
            raise ValidationFailed(weak_err)
        self.db.update_user(target["username"], password_hash=hash_password(new_password))
        self.db.revoke_all_user_refresh_tokens(target["username"])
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
