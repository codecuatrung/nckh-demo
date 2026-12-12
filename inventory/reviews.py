import hashlib
import json
import os
import sqlite3
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path


_DEFAULT_DB = (
    Path(tempfile.gettempdir()) / "reviews.sqlite3"
    if os.environ.get("VERCEL")
    else Path(__file__).resolve().parents[1] / "reviews.sqlite3"
)
DATABASE = Path(os.environ.get("INVENTORY_REVIEWS_DB", _DEFAULT_DB))


def dataset_id(weeks, demand, lots):
    contents = [
        [week.isoformat() for week in weeks],
        {item: list(values) for item, values in demand.items()},
        {item: sorted((lot.code, lot.quantity, lot.expiry.isoformat(), lot.cost) for lot in stock)
         for item, stock in lots.items()},
    ]
    return hashlib.sha256(json.dumps(contents, sort_keys=True).encode()).hexdigest()


@contextmanager
def database():
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DATABASE, timeout=10)) as connection, connection:
        connection.execute("PRAGMA busy_timeout = 10000")
        try:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("PRAGMA synchronous = NORMAL")
        except sqlite3.DatabaseError:
            pass
        connection.execute("""
            CREATE TABLE IF NOT EXISTS reviews (
                id INTEGER PRIMARY KEY,
                dataset TEXT NOT NULL,
                item TEXT NOT NULL,
                planning_week TEXT NOT NULL,
                suggested INTEGER NOT NULL,
                approved INTEGER NOT NULL,
                note TEXT NOT NULL,
                reviewer TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        columns = {row[1] for row in connection.execute("PRAGMA table_info(reviews)").fetchall()}
        if "reviewer" not in columns:
            connection.execute("ALTER TABLE reviews ADD COLUMN reviewer TEXT NOT NULL DEFAULT ''")
        yield connection


def save_review(dataset, item, week, suggested, approved, note, *, reviewer=""):
    with database() as connection:
        connection.execute(
            """INSERT INTO reviews (dataset, item, planning_week, suggested, approved, note, reviewer)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (dataset, item, week.isoformat(), suggested, approved, note, reviewer),
        )


def history(dataset, item):
    with database() as connection:
        return connection.execute(
            """SELECT planning_week, suggested, approved, note, created_at FROM reviews
               WHERE dataset = ? AND item = ? ORDER BY id DESC""",
            (dataset, item),
        ).fetchall()


def history_records(dataset, item):
    with database() as connection:
        rows = connection.execute(
            """SELECT planning_week, suggested, approved, note, reviewer, created_at FROM reviews
               WHERE dataset = ? AND item = ? ORDER BY id DESC""",
            (dataset, item),
        ).fetchall()
    return [
        {
            "planningWeek": r[0],
            "suggested": r[1],
            "approved": r[2],
            "note": r[3],
            "reviewer": r[4] or "—",
            "createdAt": r[5],
        }
        for r in rows
    ]
