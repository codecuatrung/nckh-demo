"""Log có cấu trúc dạng JSON ra stdout (tương tự Serilog CompactJson), kèm mã yêu cầu."""

from __future__ import annotations

import contextvars
import json
import logging
import sys
from datetime import datetime, timezone

request_id: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_id", default=None)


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
                entry[key] = value
        if record.exc_info:
            entry["@x"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False, default=str)


def configure_logging(level: int = logging.INFO, *, json_output: bool = True) -> None:
    root = logging.getLogger()
    if getattr(root, "_inventory_configured", False):
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter() if json_output else
                         logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.handlers[:] = [handler]
    root.setLevel(level)
    logging.getLogger("uvicorn.access").disabled = True
    root._inventory_configured = True
