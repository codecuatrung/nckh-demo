"""Tương thích ngược — chuyển sang backend.infrastructure.sqlserver.dataset_store."""

from backend.infrastructure.sqlserver.dataset_store import (  # noqa: F401
    catalog,
    connect,
    connection_string,
    edits,
    load,
    ping,
    raw,
    save,
)
