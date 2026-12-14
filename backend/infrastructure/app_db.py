"""CSDL ứng dụng (SQLite): người dùng và nhật ký hệ thống, có đánh số phiên bản lược đồ."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

# Mỗi phần tử là một bước migration; PRAGMA user_version ghi bước đã áp dụng.
MIGRATIONS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS users (
        username TEXT PRIMARY KEY COLLATE NOCASE,
        display_name TEXT NOT NULL,
        role TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        is_active INTEGER NOT NULL DEFAULT 1,
        token_version INTEGER NOT NULL DEFAULT 0,
        created_utc TEXT NOT NULL,
        last_login_utc TEXT
    );
    CREATE TABLE IF NOT EXISTS audit_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_utc TEXT NOT NULL,
        username TEXT,
        action TEXT NOT NULL,
        entity TEXT,
        entity_id TEXT,
        detail TEXT,
        ip TEXT,
        success INTEGER NOT NULL DEFAULT 1
    );
    CREATE INDEX IF NOT EXISTS ix_audit_logs_created ON audit_logs(created_utc DESC);
    CREATE INDEX IF NOT EXISTS ix_audit_logs_action ON audit_logs(action);
    """,
    """
    CREATE TABLE IF NOT EXISTS datasets (
        id TEXT PRIMARY KEY,
        demand_csv TEXT NOT NULL,
        lots_csv TEXT NOT NULL,
        item_count INTEGER NOT NULL,
        week_count INTEGER NOT NULL,
        metadata_json TEXT,
        created_utc TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS dataset_edits (
        edit_id INTEGER PRIMARY KEY AUTOINCREMENT,
        source_id TEXT NOT NULL,
        result_id TEXT NOT NULL,
        editor TEXT NOT NULL,
        note TEXT NOT NULL,
        created_utc TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS research_runs (
        run_id TEXT PRIMARY KEY,
        report_json TEXT NOT NULL,
        created_utc TEXT NOT NULL
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS system_settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        updated_utc TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS sus_sessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        participant_code TEXT NOT NULL,
        role_title TEXT NOT NULL,
        dataset_id TEXT NOT NULL,
        duration_seconds REAL NOT NULL,
        errors_count INTEGER NOT NULL,
        scenario_answers_json TEXT NOT NULL,
        sus_answers_json TEXT NOT NULL,
        sus_score REAL NOT NULL,
        open_useful TEXT NOT NULL DEFAULT '',
        open_confusing TEXT NOT NULL DEFAULT '',
        open_suggestions TEXT NOT NULL DEFAULT '',
        created_utc TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS ix_sus_created ON sus_sessions(created_utc DESC);
    """,
    """
    CREATE TABLE IF NOT EXISTS custom_items (
        dataset_id TEXT NOT NULL,
        code TEXT NOT NULL,
        name TEXT NOT NULL,
        pack INTEGER NOT NULL DEFAULT 10,
        unit TEXT NOT NULL DEFAULT 'đơn vị',
        cost REAL NOT NULL DEFAULT 0,
        moq INTEGER NOT NULL DEFAULT 0,
        lead_weeks INTEGER NOT NULL DEFAULT 2,
        reserve INTEGER NOT NULL DEFAULT 15,
        shelf INTEGER NOT NULL DEFAULT 8,
        initial_demand REAL NOT NULL DEFAULT 20,
        created_utc TEXT NOT NULL,
        PRIMARY KEY (dataset_id, code)
    );
    CREATE TABLE IF NOT EXISTS custom_lots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        dataset_id TEXT NOT NULL,
        code TEXT NOT NULL,
        lot_code TEXT NOT NULL,
        quantity INTEGER NOT NULL,
        expiry TEXT NOT NULL,
        cost REAL NOT NULL,
        created_utc TEXT NOT NULL,
        UNIQUE(dataset_id, code, lot_code)
    );
    CREATE TABLE IF NOT EXISTS custom_transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        dataset_id TEXT NOT NULL,
        code TEXT NOT NULL,
        lot_code TEXT NOT NULL,
        tx_date TEXT NOT NULL,
        tx_type TEXT NOT NULL,
        quantity INTEGER NOT NULL,
        note TEXT NOT NULL DEFAULT '',
        username TEXT NOT NULL DEFAULT '',
        created_utc TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS ix_custom_tx_ds ON custom_transactions(dataset_id, code, id DESC);
    CREATE TABLE IF NOT EXISTS item_settings (
        dataset_id TEXT NOT NULL,
        code TEXT NOT NULL,
        settings_json TEXT NOT NULL,
        updated_utc TEXT NOT NULL,
        PRIMARY KEY (dataset_id, code)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS revoked_tokens (
        jti TEXT PRIMARY KEY,
        expires_at INTEGER NOT NULL,
        revoked_utc TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS ix_revoked_tokens_exp ON revoked_tokens(expires_at);
    CREATE TABLE IF NOT EXISTS refresh_tokens (
        token_hash TEXT PRIMARY KEY,
        username TEXT NOT NULL,
        family_id TEXT NOT NULL,
        expires_at INTEGER NOT NULL,
        revoked INTEGER NOT NULL DEFAULT 0,
        created_utc TEXT NOT NULL,
        ip TEXT
    );
    CREATE INDEX IF NOT EXISTS ix_refresh_user ON refresh_tokens(username, revoked);
    CREATE INDEX IF NOT EXISTS ix_refresh_family ON refresh_tokens(family_id);
    """,
    """
    ALTER TABLE audit_logs ADD COLUMN prev_hash TEXT;
    ALTER TABLE audit_logs ADD COLUMN entry_hash TEXT;
    """,
)

_AUDIT_GENESIS = "GENESIS"
_AUDIT_LOCK = threading.Lock()

def _compute_audit_hash(
    prev_hash: str,
    created_utc: str,
    username: str | None,
    action: str,
    entity: str | None,
    entity_id: str | None,
    detail_json: str | None,
    ip: str | None,
    success: int,
) -> str:
    canonical = json.dumps(
        [prev_hash, created_utc, username, action, entity, entity_id, detail_json, ip, int(success)],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")

class AppDatabase:
    def __init__(self, path: Path):
        self.path = Path(path)

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as connection, connection:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA busy_timeout = 10000")
            connection.execute("PRAGMA temp_store = MEMORY")
            yield connection

    def migrate(self) -> int:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            try:
                connection.execute("PRAGMA journal_mode = WAL")
                connection.execute("PRAGMA synchronous = NORMAL")
            except sqlite3.DatabaseError:
                pass
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            for index, script in enumerate(MIGRATIONS[version:], start=version + 1):
                connection.executescript(script)
                connection.execute(f"PRAGMA user_version = {index}")
            return connection.execute("PRAGMA user_version").fetchone()[0]

    def ping(self) -> None:
        with self.connect() as connection:
            connection.execute("SELECT 1").fetchone()

    def diagnostics(self) -> dict:
        """Trả về thông số sức khỏe & toàn vẹn CSDL phục vụ giám sát và debug."""
        known_tables = (
            "users",
            "audit_logs",
            "datasets",
            "dataset_edits",
            "research_runs",
            "system_settings",
            "sus_sessions",
            "custom_items",
            "custom_lots",
            "custom_transactions",
            "item_settings",
            "revoked_tokens",
            "refresh_tokens",
        )
        with self.connect() as connection:
            schema_version = int(connection.execute("PRAGMA user_version").fetchone()[0])
            journal_mode = str(connection.execute("PRAGMA journal_mode").fetchone()[0])
            quick_check = str(connection.execute("PRAGMA quick_check").fetchone()[0])
            existing = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
            }
            counts = {}
            for table in known_tables:
                if table in existing:
                    counts[table] = int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
        size_bytes = self.path.stat().st_size if self.path.exists() else 0
        return {
            "schemaVersion": schema_version,
            "targetVersion": len(MIGRATIONS),
            "journalMode": journal_mode,
            "integrity": quick_check,
            "sizeBytes": size_bytes,
            "tables": counts,
        }

    # ----- Người dùng ------------------------------------------------------------------------
    def count_users(self) -> int:
        with self.connect() as connection:
            return connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]

    def get_user(self, username: str) -> dict | None:
        with self.connect() as connection:
            row = connection.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        return dict(row) if row else None

    def list_users(self) -> list[dict]:
        with self.connect() as connection:
            rows = connection.execute("SELECT * FROM users ORDER BY username").fetchall()
        return [dict(row) for row in rows]

    def insert_user(self, username, display_name, role, password_hash) -> None:
        with self.connect() as connection:
            connection.execute(
                """INSERT INTO users (username, display_name, role, password_hash, created_utc)
                   VALUES (?, ?, ?, ?, ?)""",
                (username, display_name, role, password_hash, utcnow()),
            )

    def update_user(self, username: str, **fields) -> None:
        allowed = {"display_name", "role", "is_active", "password_hash", "last_login_utc"}
        assignments = {key: value for key, value in fields.items() if key in allowed}
        bump = "password_hash" in assignments or "is_active" in assignments or "role" in assignments
        if not assignments:
            return
        columns = ", ".join(f"{key} = ?" for key in assignments)
        if bump:
            columns += ", token_version = token_version + 1"
        with self.connect() as connection:
            connection.execute(f"UPDATE users SET {columns} WHERE username = ?",
                               (*assignments.values(), username))

    def touch_login(self, username: str) -> None:
        with self.connect() as connection:
            connection.execute("UPDATE users SET last_login_utc = ? WHERE username = ?", (utcnow(), username))

    def count_active_admins(self) -> int:
        with self.connect() as connection:
            return connection.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'admin' AND is_active = 1").fetchone()[0]

    # ----- Quản lý phiên JWT bị thu hồi & Refresh Token Rotation -----------------------------
    def revoke_jti(self, jti: str, expires_at: int) -> None:
        if not jti:
            return
        with self.connect() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO revoked_tokens (jti, expires_at, revoked_utc) VALUES (?, ?, ?)",
                (jti, int(expires_at), utcnow()),
            )

    def is_jti_revoked(self, jti: str | None) -> bool:
        if not jti:
            return False
        with self.connect() as connection:
            row = connection.execute("SELECT 1 FROM revoked_tokens WHERE jti = ?", (jti,)).fetchone()
        return row is not None

    def store_refresh_token(self, token_hash: str, username: str, family_id: str, expires_at: int, ip: str | None) -> None:
        with self.connect() as connection:
            connection.execute(
                """INSERT INTO refresh_tokens (token_hash, username, family_id, expires_at, revoked, created_utc, ip)
                   VALUES (?, ?, ?, ?, 0, ?, ?)""",
                (token_hash, username, family_id, int(expires_at), utcnow(), ip),
            )

    def get_refresh_token(self, token_hash: str) -> dict | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM refresh_tokens WHERE token_hash = ?", (token_hash,)
            ).fetchone()
        return dict(row) if row else None

    def revoke_refresh_token(self, token_hash: str) -> None:
        with self.connect() as connection:
            connection.execute("UPDATE refresh_tokens SET revoked = 1 WHERE token_hash = ?", (token_hash,))

    def revoke_refresh_family(self, family_id: str) -> None:
        with self.connect() as connection:
            connection.execute("UPDATE refresh_tokens SET revoked = 1 WHERE family_id = ?", (family_id,))

    def revoke_all_user_refresh_tokens(self, username: str) -> None:
        with self.connect() as connection:
            connection.execute(
                "UPDATE refresh_tokens SET revoked = 1 WHERE username = ? COLLATE NOCASE", (username,)
            )

    def purge_expired_tokens(self, now_ts: int) -> None:
        with self.connect() as connection:
            connection.execute("DELETE FROM revoked_tokens WHERE expires_at < ?", (now_ts,))
            connection.execute("DELETE FROM refresh_tokens WHERE expires_at < ?", (now_ts,))

    # ----- Nhật ký hệ thống (Tamper-Evident SHA-256 Hash Chain) ------------------------------
    def write_audit(self, *, username, action, entity=None, entity_id=None, detail=None, ip=None,
                    success=True) -> None:
        payload = json.dumps(detail, ensure_ascii=False, default=str) if detail is not None else None
        created = utcnow()
        ok_int = int(bool(success))
        with _AUDIT_LOCK, self.connect() as connection:
            last = connection.execute(
                "SELECT entry_hash FROM audit_logs ORDER BY id DESC LIMIT 1"
            ).fetchone()
            prev_hash = (last["entry_hash"] if last and last["entry_hash"] else _AUDIT_GENESIS)
            entry_hash = _compute_audit_hash(
                prev_hash, created, username, action, entity, entity_id, payload, ip, ok_int
            )
            connection.execute(
                """INSERT INTO audit_logs
                   (created_utc, username, action, entity, entity_id, detail, ip, success, prev_hash, entry_hash)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (created, username, action, entity, entity_id, payload, ip, ok_int, prev_hash, entry_hash),
            )

    def verify_audit_chain(self) -> dict:
        """Xác minh chuỗi băm SHA-256 của toàn bộ audit_logs để phát hiện chỉnh sửa/xóa thủ công."""
        with self.connect() as connection:
            rows = connection.execute(
                """SELECT id, created_utc, username, action, entity, entity_id, detail, ip, success, prev_hash, entry_hash
                   FROM audit_logs ORDER BY id ASC"""
            ).fetchall()
        expected_prev = _AUDIT_GENESIS
        checked = 0
        legacy = 0
        head_hash: str | None = None
        for row in rows:
            stored_hash = row["entry_hash"]
            stored_prev = row["prev_hash"]
            if not stored_hash:
                if checked > 0:
                    return {
                        "valid": False,
                        "checked": checked,
                        "legacyEntries": legacy,
                        "total": len(rows),
                        "brokenAtId": row["id"],
                        "reason": "Thiếu entry_hash ở giữa chuỗi nhật ký đã được ký.",
                        "headHash": head_hash,
                    }
                legacy += 1
                continue
            if stored_prev != expected_prev:
                return {
                    "valid": False,
                    "checked": checked,
                    "legacyEntries": legacy,
                    "total": len(rows),
                    "brokenAtId": row["id"],
                    "reason": "Chuỗi prev_hash bị đứt đoạn (có thể có dòng bị xóa hoặc chèn thủ công).",
                    "headHash": head_hash,
                }
            recomputed = _compute_audit_hash(
                stored_prev,
                row["created_utc"],
                row["username"],
                row["action"],
                row["entity"],
                row["entity_id"],
                row["detail"],
                row["ip"],
                int(row["success"]),
            )
            if recomputed != stored_hash:
                return {
                    "valid": False,
                    "checked": checked,
                    "legacyEntries": legacy,
                    "total": len(rows),
                    "brokenAtId": row["id"],
                    "reason": "Nội dung bản ghi không khớp với chữ ký SHA-256 (đã bị chỉnh sửa thủ công).",
                    "headHash": head_hash,
                }
            expected_prev = stored_hash
            head_hash = stored_hash
            checked += 1
        return {
            "valid": True,
            "checked": checked,
            "legacyEntries": legacy,
            "total": len(rows),
            "brokenAtId": None,
            "reason": None,
            "headHash": head_hash,
        }

    def query_audit(self, *, page: int, page_size: int, action: str | None = None,
                    username: str | None = None, search: str | None = None) -> tuple[list[dict], int]:
        clauses, params = [], []
        if action:
            clauses.append("action = ?")
            params.append(action)
        if username:
            clauses.append("username = ? COLLATE NOCASE")
            params.append(username)
        if search:
            clauses.append("(entity_id LIKE ? OR detail LIKE ? OR action LIKE ?)")
            params.extend([f"%{search}%"] * 3)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with self.connect() as connection:
            total = connection.execute(f"SELECT COUNT(*) FROM audit_logs {where}", params).fetchone()[0]
            rows = connection.execute(
                f"SELECT * FROM audit_logs {where} ORDER BY id DESC LIMIT ? OFFSET ?",
                (*params, page_size, (page - 1) * page_size),
            ).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            item["success"] = bool(item["success"])
            item["detail"] = json.loads(item["detail"]) if item["detail"] else None
            items.append(item)
        return items, total

    def audit_actions(self) -> list[str]:
        with self.connect() as connection:
            return [row[0] for row in connection.execute(
                "SELECT DISTINCT action FROM audit_logs ORDER BY action").fetchall()]

    # ----- Bộ dữ liệu cục bộ (SQLite — chạy khép kín không bắt buộc SQL Server) --------------
    def save_dataset(self, identifier: str, demand_csv: str, lots_csv: str, item_count: int,
                     week_count: int, *, metadata: dict | None = None, source: str | None = None,
                     editor: str | None = None, note: str | None = None) -> None:
        meta_json = json.dumps(metadata, ensure_ascii=False, default=str) if metadata is not None else None
        with self.connect() as connection:
            connection.execute(
                """INSERT OR IGNORE INTO datasets (id, demand_csv, lots_csv, item_count, week_count, metadata_json, created_utc)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (identifier, demand_csv, lots_csv, item_count, week_count, meta_json, utcnow()),
            )
            if meta_json is not None:
                connection.execute(
                    "UPDATE datasets SET metadata_json = ? WHERE id = ? AND metadata_json IS NULL",
                    (meta_json, identifier),
                )
            if source is not None and source != identifier:
                connection.execute(
                    """INSERT INTO dataset_edits (source_id, result_id, editor, note, created_utc)
                       VALUES (?, ?, ?, ?, ?)""",
                    (source, identifier, editor or "", note or "", utcnow()),
                )

    def raw_dataset(self, identifier: str) -> tuple[str, str, dict | None] | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT demand_csv, lots_csv, metadata_json FROM datasets WHERE id = ?", (identifier,)
            ).fetchone()
        if row is None:
            return None
        meta = json.loads(row["metadata_json"]) if row["metadata_json"] else None
        return row["demand_csv"], row["lots_csv"], meta

    def dataset_edits(self, identifier: str) -> list[dict]:
        with self.connect() as connection:
            rows = connection.execute(
                """SELECT source_id, result_id, editor, note, created_utc FROM dataset_edits
                   WHERE source_id = ? OR result_id = ? ORDER BY edit_id DESC""",
                (identifier, identifier),
            ).fetchall()
        return [
            {"source": r["source_id"], "result": r["result_id"], "editor": r["editor"],
             "note": r["note"], "created": r["created_utc"]}
            for r in rows
        ]

    def dataset_catalog(self) -> list[dict]:
        with self.connect() as connection:
            rows = connection.execute(
                """SELECT id, item_count, week_count, metadata_json, created_utc
                   FROM datasets ORDER BY created_utc DESC, id"""
            ).fetchall()
        out = []
        for r in rows:
            meta = json.loads(r["metadata_json"]) if r["metadata_json"] else {}
            out.append({
                "id": r["id"],
                "name": meta.get("name") or f"Bộ dữ liệu {r['id'][:8]}",
                "items": r["item_count"],
                "weeks": r["week_count"],
                "sourceKind": meta.get("sourceKind", "csv-2"),
                "created": r["created_utc"],
            })
        return out

    # ----- Hồ sơ phân tích nghiên cứu cục bộ ------------------------------------------------
    def get_research_run(self, run_id: str) -> dict | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT report_json, created_utc FROM research_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
        if row is None:
            return None
        return {"id": run_id, "createdUtc": row["created_utc"], **json.loads(row["report_json"])}

    def save_research_run(self, run_id: str, report: dict) -> dict:
        data = json.dumps(report, ensure_ascii=False, allow_nan=False)
        with self.connect() as connection:
            connection.execute(
                "INSERT OR IGNORE INTO research_runs (run_id, report_json, created_utc) VALUES (?, ?, ?)",
                (run_id, data, utcnow()),
            )
            row = connection.execute(
                "SELECT report_json, created_utc FROM research_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
        return {"id": run_id, "createdUtc": row["created_utc"], **json.loads(row["report_json"])}

    # ----- Thông tin đơn vị / cấu hình hệ thống ---------------------------------------------
    def get_system_settings(self) -> dict[str, str]:
        with self.connect() as connection:
            rows = connection.execute("SELECT key, value FROM system_settings").fetchall()
        return {r["key"]: r["value"] for r in rows}

    def save_system_settings(self, values: dict[str, str]) -> dict[str, str]:
        now = utcnow()
        with self.connect() as connection:
            for key, value in values.items():
                connection.execute(
                    """INSERT INTO system_settings (key, value, updated_utc) VALUES (?, ?, ?)
                       ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_utc = excluded.updated_utc""",
                    (key, str(value), now),
                )
        return self.get_system_settings()

    # ----- Phiên thử nghiệm cán bộ kho & Phiếu SUS (Bảng 15.7) ------------------------------
    def insert_sus_session(
        self,
        *,
        participant_code: str,
        role_title: str,
        dataset_id: str,
        duration_seconds: float,
        errors_count: int,
        scenario_answers: list[dict],
        sus_answers: list[int],
        sus_score: float,
        open_useful: str,
        open_confusing: str,
        open_suggestions: str,
    ) -> dict:
        now = utcnow()
        with self.connect() as connection:
            cur = connection.execute(
                """INSERT INTO sus_sessions (
                       participant_code, role_title, dataset_id, duration_seconds, errors_count,
                       scenario_answers_json, sus_answers_json, sus_score,
                       open_useful, open_confusing, open_suggestions, created_utc
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    participant_code, role_title, dataset_id, duration_seconds, errors_count,
                    json.dumps(scenario_answers, ensure_ascii=False),
                    json.dumps(sus_answers),
                    sus_score, open_useful, open_confusing, open_suggestions, now,
                ),
            )
            row_id = cur.lastrowid
        return self.get_sus_session(row_id)

    def get_sus_session(self, session_id: int) -> dict | None:
        with self.connect() as connection:
            row = connection.execute("SELECT * FROM sus_sessions WHERE id = ?", (session_id,)).fetchone()
        return self._decode_sus(row) if row else None

    def list_sus_sessions(self) -> list[dict]:
        with self.connect() as connection:
            rows = connection.execute("SELECT * FROM sus_sessions ORDER BY id DESC").fetchall()
        return [self._decode_sus(r) for r in rows]

    @staticmethod
    def _decode_sus(row) -> dict:
        return {
            "id": row["id"],
            "participantCode": row["participant_code"],
            "roleTitle": row["role_title"],
            "datasetId": row["dataset_id"],
            "durationSeconds": row["duration_seconds"],
            "durationMinutes": round(row["duration_seconds"] / 60.0, 2),
            "errorsCount": row["errors_count"],
            "scenarioAnswers": json.loads(row["scenario_answers_json"]),
            "susAnswers": json.loads(row["sus_answers_json"]),
            "susScore": row["sus_score"],
            "openUseful": row["open_useful"],
            "openConfusing": row["open_confusing"],
            "openSuggestions": row["open_suggestions"],
            "createdUtc": row["created_utc"],
        }

    # ----- Danh mục vật tư thêm mới, lô nhập bổ sung, giao dịch & cấu hình bền vững ---------
    def upsert_custom_item(self, dataset_id: str, *, code: str, name: str, pack: int, unit: str,
                           cost: float, moq: int, lead_weeks: int, reserve: int, shelf: int,
                           initial_demand: float) -> dict:
        now = utcnow()
        with self.connect() as connection:
            connection.execute(
                """INSERT INTO custom_items
                   (dataset_id, code, name, pack, unit, cost, moq, lead_weeks, reserve, shelf, initial_demand, created_utc)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(dataset_id, code) DO UPDATE SET
                     name=excluded.name, pack=excluded.pack, unit=excluded.unit, cost=excluded.cost,
                     moq=excluded.moq, lead_weeks=excluded.lead_weeks, reserve=excluded.reserve,
                     shelf=excluded.shelf, initial_demand=excluded.initial_demand""",
                (dataset_id, code, name, pack, unit, cost, moq, lead_weeks, reserve, shelf, initial_demand, now),
            )
        return self.get_custom_item(dataset_id, code)

    def get_custom_item(self, dataset_id: str, code: str) -> dict | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM custom_items WHERE dataset_id = ? AND code = ?", (dataset_id, code)
            ).fetchone()
        return dict(row) if row else None

    def list_custom_items(self, dataset_id: str) -> list[dict]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM custom_items WHERE dataset_id = ? ORDER BY code", (dataset_id,)
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_custom_item(self, dataset_id: str, code: str) -> bool:
        with self.connect() as connection:
            cur = connection.execute(
                "DELETE FROM custom_items WHERE dataset_id = ? AND code = ?", (dataset_id, code)
            )
            if cur.rowcount == 0:
                return False
            connection.execute("DELETE FROM custom_lots WHERE dataset_id = ? AND code = ?", (dataset_id, code))
            connection.execute("DELETE FROM custom_transactions WHERE dataset_id = ? AND code = ?", (dataset_id, code))
            connection.execute("DELETE FROM item_settings WHERE dataset_id = ? AND code = ?", (dataset_id, code))
            return True

    def delete_custom_lot(self, dataset_id: str, code: str, lot_code: str) -> bool:
        with self.connect() as connection:
            cur = connection.execute(
                "DELETE FROM custom_lots WHERE dataset_id = ? AND code = ? AND lot_code = ?",
                (dataset_id, code, lot_code),
            )
            return cur.rowcount > 0

    def upsert_custom_lot(self, dataset_id: str, *, code: str, lot_code: str, quantity: int,
                          expiry: str, cost: float) -> dict:
        now = utcnow()
        with self.connect() as connection:
            connection.execute(
                """INSERT INTO custom_lots (dataset_id, code, lot_code, quantity, expiry, cost, created_utc)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(dataset_id, code, lot_code) DO UPDATE SET
                     quantity = custom_lots.quantity + excluded.quantity,
                     expiry = excluded.expiry,
                     cost = excluded.cost""",
                (dataset_id, code, lot_code, quantity, expiry, cost, now),
            )
            row = connection.execute(
                "SELECT * FROM custom_lots WHERE dataset_id = ? AND code = ? AND lot_code = ?",
                (dataset_id, code, lot_code),
            ).fetchone()
        return dict(row)

    def list_custom_lots(self, dataset_id: str, code: str | None = None) -> list[dict]:
        with self.connect() as connection:
            if code is not None:
                rows = connection.execute(
                    "SELECT * FROM custom_lots WHERE dataset_id = ? AND code = ? ORDER BY expiry, lot_code",
                    (dataset_id, code),
                ).fetchall()
            else:
                rows = connection.execute(
                    "SELECT * FROM custom_lots WHERE dataset_id = ? ORDER BY code, expiry, lot_code",
                    (dataset_id,),
                ).fetchall()
        return [dict(r) for r in rows]

    def insert_custom_transaction(self, dataset_id: str, *, code: str, lot_code: str, tx_date: str,
                                  tx_type: str, quantity: int, note: str, username: str) -> dict:
        now = utcnow()
        with self.connect() as connection:
            cur = connection.execute(
                """INSERT INTO custom_transactions
                   (dataset_id, code, lot_code, tx_date, tx_type, quantity, note, username, created_utc)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (dataset_id, code, lot_code, tx_date, tx_type, quantity, note, username, now),
            )
            row = connection.execute("SELECT * FROM custom_transactions WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)

    def list_custom_transactions(self, dataset_id: str, code: str | None = None) -> list[dict]:
        with self.connect() as connection:
            if code is not None:
                rows = connection.execute(
                    "SELECT * FROM custom_transactions WHERE dataset_id = ? AND code = ? ORDER BY id DESC",
                    (dataset_id, code),
                ).fetchall()
            else:
                rows = connection.execute(
                    "SELECT * FROM custom_transactions WHERE dataset_id = ? ORDER BY id ASC",
                    (dataset_id,),
                ).fetchall()
        return [dict(r) for r in rows]

    def save_item_settings(self, dataset_id: str, code: str, settings_dict: dict) -> dict:
        now = utcnow()
        payload = json.dumps(settings_dict, ensure_ascii=False)
        with self.connect() as connection:
            connection.execute(
                """INSERT INTO item_settings (dataset_id, code, settings_json, updated_utc)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT(dataset_id, code) DO UPDATE SET
                     settings_json = excluded.settings_json,
                     updated_utc = excluded.updated_utc""",
                (dataset_id, code, payload, now),
            )
        return settings_dict

    def get_all_item_settings(self, dataset_id: str) -> dict[str, dict]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT code, settings_json FROM item_settings WHERE dataset_id = ?", (dataset_id,)
            ).fetchall()
        return {r["code"]: json.loads(r["settings_json"]) for r in rows}

    def backup_bytes(self) -> bytes:
        import tempfile
        tmp_path = Path(tempfile.mkdtemp()) / "backup.sqlite3"
        try:
            with closing(sqlite3.connect(self.path)) as src, closing(sqlite3.connect(tmp_path)) as dst:
                src.backup(dst)
            return tmp_path.read_bytes()
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            if tmp_path.parent.exists():
                tmp_path.parent.rmdir()
