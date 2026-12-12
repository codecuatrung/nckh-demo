"""Cấu hình ứng dụng đọc từ biến môi trường (tương tự appsettings + User Secrets)."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = "2.0.0"

def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default

def _bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")

@dataclass(frozen=True)
class AppSettings:
    environment: str = "Production"
    strict_production: bool = False
    app_db: Path = ROOT / "reviews.sqlite3"
    auth_secret: str | None = None
    token_minutes: int = 480
    refresh_token_days: int = 7
    admin_user: str = "admin"
    admin_password: str | None = None
    legacy_editor_user: str = "editor"
    legacy_editor_password: str | None = None
    viewer_user: str = "viewer"
    viewer_password: str | None = None
    sql_connection: str | None = None
    cors_origins: tuple[str, ...] = field(default_factory=tuple)
    login_max_failures: int = 5
    login_lock_seconds: int = 300
    max_upload_mb: int = 20
    trust_proxy_headers: bool = True
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.5-flash"

    @classmethod
    def from_env(cls) -> "AppSettings":
        db = os.environ.get("INVENTORY_APP_DB") or os.environ.get("INVENTORY_REVIEWS_DB")
        default_db = (
            Path(tempfile.gettempdir()) / "reviews.sqlite3"
            if os.environ.get("VERCEL")
            else ROOT / "reviews.sqlite3"
        )
        origins = os.environ.get("INVENTORY_CORS_ORIGINS", "")
        return cls(
            environment=os.environ.get("INVENTORY_ENVIRONMENT", "Production"),
            strict_production=_bool("INVENTORY_STRICT_PRODUCTION", False),
            app_db=Path(db) if db else default_db,
            auth_secret=os.environ.get("INVENTORY_AUTH_SECRET") or None,
            token_minutes=_int("INVENTORY_TOKEN_MINUTES", 480),
            refresh_token_days=_int("INVENTORY_REFRESH_DAYS", 7),
            admin_user=os.environ.get("INVENTORY_ADMIN_USER", "admin"),
            admin_password=os.environ.get("INVENTORY_ADMIN_PASSWORD") or None,
            legacy_editor_user=os.environ.get("INVENTORY_EDITOR_USER", "editor"),
            legacy_editor_password=os.environ.get("INVENTORY_EDITOR_PASSWORD") or None,
            viewer_user=os.environ.get("INVENTORY_VIEWER_USER", "viewer"),
            viewer_password=os.environ.get("INVENTORY_VIEWER_PASSWORD") or None,
            sql_connection=os.environ.get("INVENTORY_SQL_CONNECTION") or None,
            cors_origins=tuple(o.strip() for o in origins.split(",") if o.strip()),
            login_max_failures=_int("INVENTORY_LOGIN_MAX_FAILURES", 5),
            login_lock_seconds=_int("INVENTORY_LOGIN_LOCK_SECONDS", 300),
            max_upload_mb=max(1, min(100, _int("INVENTORY_MAX_UPLOAD_MB", 20))),
            trust_proxy_headers=_bool("INVENTORY_TRUST_PROXY", True),
            gemini_api_key=(
                os.environ.get("GEMINI_API_KEY")
                or os.environ.get("GOOGLE_API_KEY")
                or None
            ),
            gemini_model=os.environ.get("INVENTORY_GEMINI_MODEL", "gemini-2.5-flash").strip()
            or "gemini-2.5-flash",
        )

    @property
    def is_development(self) -> bool:
        return self.environment.lower() == "development"
