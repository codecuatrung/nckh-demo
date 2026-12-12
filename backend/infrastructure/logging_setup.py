"""Log có cấu trúc dạng JSON ra stdout (tương tự Serilog CompactJson), kèm mã yêu cầu & ẩn dữ liệu nhạy cảm."""

from __future__ import annotations

import contextvars
import json
import logging
import sys
from datetime import datetime, timezone

request_id: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_id", default=None)

_SENSITIVE_FRAGMENTS = (
    "password",
    "passwd",
    "secret",
    "token",
    "authorization",
    "api_key",
    "apikey",
    "credential",
    "cookie",
    "connection_string",
)


def redact_sensitive(value, *, _depth: int = 0):
    """Tự động che các trường nhạy cảm trước khi xuất log cấu trúc."""
    if _depth > 6:
        return value
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            key_lower = str(k).lower()
            if any(frag in key_lower for frag in _SENSITIVE_FRAGMENTS):
                out[k] = "[REDACTED]"
            else:
                out[k] = redact_sensitive(v, _depth=_depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        return [redact_sensitive(item, _depth=_depth + 1) for item in value]
    return value


class JsonFormatter(logging.Formatter):
    RESERVED = set(vars(logging.makeLogRecord({})))

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "@t": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
            "@l": record.levelname,
            "@m": record.getMessage(),
            "logger": record.name,
        }
        rid = request_id.get()
        if rid:
            entry["requestId"] = rid
        for key, value in vars(record).items():
            if key not in self.RESERVED and not key.startswith("_") and key not in ("message", "asctime"):
                key_lower = str(key).lower()
                entry[key] = "[REDACTED]" if any(f in key_lower for f in _SENSITIVE_FRAGMENTS) else redact_sensitive(value)
        if record.exc_info:
            entry["@x"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False, default=str)


def configure_logging(level: int = logging.INFO, *, json_output: bool = True) -> None:
    root = logging.getLogger()
    if getattr(root, "_inventory_configured", False):
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        JsonFormatter()
        if json_output
        else logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    root.handlers[:] = [handler]
    root.setLevel(level)
    logging.getLogger("uvicorn.access").disabled = True
    root._inventory_configured = True
