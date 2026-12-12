"""Băm mật khẩu (PBKDF2-SHA256), JWT HS256, chống vét cạn đăng nhập và giới hạn tần suất (thread-safe)."""

from __future__ import annotations

import base64
from collections import deque
import hashlib
import hmac
import json
import secrets
import threading
import time

PBKDF2_ITERATIONS = 310_000
_MAX_TRACKED_KEYS = 10_000

def hash_token(raw_token: str) -> str:
    """Băm SHA-256 cho refresh token trước khi lưu DB (không bao giờ lưu token gốc)."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

def validate_password_strength(password: str) -> str | None:
    """Kiểm tra độ mạnh mật khẩu chuẩn production: >=8 ký tự, có chữ hoa, chữ thường, số và ký tự đặc biệt."""
    if len(password) < 8:
        return "Mật khẩu phải có tối thiểu 8 ký tự."
    if not any(ch.isupper() for ch in password):
        return "Mật khẩu cần có ít nhất 1 chữ cái viết hoa (A-Z)."
    if not any(ch.islower() for ch in password):
        return "Mật khẩu cần có ít nhất 1 chữ cái viết thường (a-z)."
    if not any(ch.isdigit() for ch in password):
        return "Mật khẩu cần có ít nhất 1 chữ số (0-9)."
    if not any(not ch.isalnum() for ch in password):
        return "Mật khẩu cần có ít nhất 1 ký tự đặc biệt (ví dụ: @, #, !, $)."
    return None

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
        iters = int(iterations)
        if iters < 10_000:
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), _unb64(salt), iters)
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
        payload = {
            "sub": username,
            "role": role,
            "ver": version,
            "iat": now,
            "exp": expires,
            "jti": secrets.token_hex(8),
        }
        signing_input = (
            _b64(json.dumps(header, separators=(",", ":")).encode())
            + "."
            + _b64(json.dumps(payload, separators=(",", ":")).encode())
        )
        signature = hmac.new(self._key, signing_input.encode(), hashlib.sha256).digest()
        return signing_input + "." + _b64(signature), expires

    def issue_refresh(self, days: int = 7) -> tuple[str, str, int]:
        raw = secrets.token_urlsafe(48)
        expires = int(time.time()) + max(1, days) * 86400
        return raw, hash_token(raw), expires

    def verify(self, token: str) -> dict | None:
        if not token or len(token) > 4096:
            return None
        try:
            header, payload, signature = token.split(".")
            expected = hmac.new(self._key, f"{header}.{payload}".encode(), hashlib.sha256).digest()
            if not hmac.compare_digest(expected, _unb64(signature)):
                return None
            decoded_header = json.loads(_unb64(header).decode("utf-8"))
            if not isinstance(decoded_header, dict):
                return None
            if decoded_header.get("alg") != "HS256" or decoded_header.get("typ") != "JWT":
                return None
            claims = json.loads(_unb64(payload).decode("utf-8"))
        except (ValueError, TypeError, UnicodeDecodeError, json.JSONDecodeError):
            return None
        if not isinstance(claims, dict):
            return None
        sub = claims.get("sub")
        ver = claims.get("ver")
        exp = claims.get("exp")
        if not isinstance(sub, str) or not sub or not isinstance(ver, int) or isinstance(ver, bool):
            return None
        if not isinstance(exp, (int, float)) or exp < time.time():
            return None
        return claims

class LoginThrottle:
    """Khóa tạm theo (tài khoản, IP) sau nhiều lần đăng nhập sai liên tiếp (an toàn đa luồng)."""

    def __init__(self, max_failures: int, lock_seconds: int):
        self.max_failures = max_failures
        self.lock_seconds = lock_seconds
        self._lock = threading.Lock()
        self._failures: dict[tuple[str, str], tuple[int, float]] = {}

    def _evict_expired(self, now: float) -> None:
        if len(self._failures) < _MAX_TRACKED_KEYS:
            return
        cutoff = now - self.lock_seconds
        stale = [k for k, (_, ts) in self._failures.items() if ts < cutoff]
        for k in stale:
            self._failures.pop(k, None)
        if len(self._failures) >= _MAX_TRACKED_KEYS:
            self._failures.clear()

    def locked_for(self, key: tuple[str, str]) -> int:
        now = time.time()
        with self._lock:
            count, since = self._failures.get(key, (0, 0.0))
            if count < self.max_failures:
                return 0
            remaining = int(since + self.lock_seconds - now)
            if remaining <= 0:
                self._failures.pop(key, None)
                return 0
            return remaining

    def fail(self, key: tuple[str, str]) -> None:
        now = time.time()
        with self._lock:
            self._evict_expired(now)
            count, _ = self._failures.get(key, (0, 0.0))
            self._failures[key] = (count + 1, now)

    def reset(self, key: tuple[str, str]) -> None:
        with self._lock:
            self._failures.pop(key, None)

class RateLimiter:
    """Giới hạn tần suất dạng cửa sổ trượt theo khóa (IP / tài khoản), an toàn đa luồng."""

    def __init__(self, max_requests: int, window_seconds: int):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = {}

    def check(self, key: str) -> int:
        """Trả về 0 nếu hợp lệ, hoặc số giây cần chờ nếu vượt hạn mức."""
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            if len(self._hits) >= _MAX_TRACKED_KEYS and key not in self._hits:
                stale = [k for k, q in self._hits.items() if not q or q[-1] < cutoff]
                for k in stale:
                    self._hits.pop(k, None)
                if len(self._hits) >= _MAX_TRACKED_KEYS:
                    self._hits.clear()
            bucket = self._hits.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                retry_after = max(1, int(bucket[0] + self.window_seconds - now) + 1)
                return retry_after
            bucket.append(now)
            return 0
