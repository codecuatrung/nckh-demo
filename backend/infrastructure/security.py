"""Băm mật khẩu (PBKDF2-SHA256) và token truy cập ký HMAC-SHA256 (định dạng JWT HS256)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

PBKDF2_ITERATIONS = 310_000


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def hash_password(password: str, *, iterations: int = PBKDF2_ITERATIONS) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return f"pbkdf2_sha256${iterations}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, iterations, salt, expected = encoded.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), _unb64(salt), int(iterations))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest, _unb64(expected))


# Dùng khi tài khoản không tồn tại để thời gian phản hồi tương đương (chống dò tài khoản).
DUMMY_HASH = hash_password(secrets.token_urlsafe(16), iterations=PBKDF2_ITERATIONS)


class TokenService:
    def __init__(self, secret: str, minutes: int):
        self._key = secret.encode()
        self.minutes = minutes

    def issue(self, username: str, role: str, version: int) -> tuple[str, int]:
        now = int(time.time())
        expires = now + self.minutes * 60
        header = {"alg": "HS256", "typ": "JWT"}
        payload = {"sub": username, "role": role, "ver": version, "iat": now, "exp": expires,
                   "jti": secrets.token_hex(8)}
        signing_input = _b64(json.dumps(header, separators=(",", ":")).encode()) + "." + \
            _b64(json.dumps(payload, separators=(",", ":")).encode())
        signature = hmac.new(self._key, signing_input.encode(), hashlib.sha256).digest()
        return signing_input + "." + _b64(signature), expires

    def verify(self, token: str) -> dict | None:
        try:
            header, payload, signature = token.split(".")
            expected = hmac.new(self._key, f"{header}.{payload}".encode(), hashlib.sha256).digest()
            if not hmac.compare_digest(expected, _unb64(signature)):
                return None
            if json.loads(_unb64(header)).get("alg") != "HS256":
                return None
            claims = json.loads(_unb64(payload))
        except (ValueError, TypeError, json.JSONDecodeError):
            return None
        if not isinstance(claims, dict) or claims.get("exp", 0) < time.time():
            return None
        return claims


class LoginThrottle:
    """Khóa tạm theo (tài khoản, IP) sau nhiều lần đăng nhập sai liên tiếp."""

    def __init__(self, max_failures: int, lock_seconds: int):
        self.max_failures = max_failures
        self.lock_seconds = lock_seconds
        self._failures: dict[tuple[str, str], tuple[int, float]] = {}

    def locked_for(self, key: tuple[str, str]) -> int:
        count, since = self._failures.get(key, (0, 0.0))
        if count < self.max_failures:
            return 0
        remaining = int(since + self.lock_seconds - time.time())
        if remaining <= 0:
            self._failures.pop(key, None)
            return 0
        return remaining

    def fail(self, key: tuple[str, str]) -> None:
        count, _ = self._failures.get(key, (0, 0.0))
        self._failures[key] = (count + 1, time.time())

    def reset(self, key: tuple[str, str]) -> None:
        self._failures.pop(key, None)
