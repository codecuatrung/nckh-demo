"""Kho bộ CSV đã kiểm tra trên SQL Server (bảng ResearchDatasets, ResearchDatasetEdits)."""

from contextlib import closing
from io import BytesIO
import os

from data_pipeline.csv_import import read_csv_files

DEFAULT_CONNECTION = (
    "Driver={ODBC Driver 18 for SQL Server};Server=localhost;Database=VatTuNghienCuu;"
    "Trusted_Connection=yes;TrustServerCertificate=yes;Connection Timeout=5;"
)


def connection_string():
    return os.environ.get("INVENTORY_SQL_CONNECTION", DEFAULT_CONNECTION)


def connect():
    import pyodbc

    return pyodbc.connect(connection_string(), timeout=5)


def ping():
    with closing(connect()) as connection:
        connection.execute("SELECT 1").fetchone()


def save(identifier, demand, lots, item_count, week_count, *, source=None, editor=None, note=None):
    with closing(connect()) as connection:
        connection.execute(
            """INSERT INTO dbo.ResearchDatasets (Id, DemandCsv, LotsCsv, ItemCount, WeekCount)
               SELECT ?, ?, ?, ?, ?
               WHERE NOT EXISTS (
                   SELECT 1 FROM dbo.ResearchDatasets WITH (UPDLOCK, HOLDLOCK) WHERE Id = ?
               )""",
            identifier, demand, lots, item_count, week_count, identifier,
        )
        if source is not None and source != identifier:
            connection.execute(
                "INSERT INTO dbo.ResearchDatasetEdits (SourceId, ResultId, Editor, Note) VALUES (?, ?, ?, ?)",
                source, identifier, editor, note,
            )
        connection.commit()


def raw(identifier):
    with closing(connect()) as connection:
        row = connection.execute(
            "SELECT DemandCsv, LotsCsv FROM dbo.ResearchDatasets WHERE Id = ?", identifier,
        ).fetchone()
    return tuple(row) if row is not None else None


def load(identifier):
    source = raw(identifier)
    if source is None:
        return None
    return read_csv_files(*(BytesIO(csv.encode()) for csv in source))


def edits(identifier):
    with closing(connect()) as connection:
        rows = connection.execute(
            "SELECT SourceId, ResultId, Editor, Note, CreatedUtc FROM dbo.ResearchDatasetEdits "
            "WHERE SourceId = ? OR ResultId = ? ORDER BY EditId DESC",
            identifier, identifier,
        ).fetchall()
    return [{"source": r[0], "result": r[1], "editor": r[2], "note": r[3], "created": r[4]}
            for r in rows]


def catalog():
    with closing(connect()) as connection:
        rows = connection.execute(
            """SELECT Id, ItemCount, WeekCount, CreatedUtc
               FROM dbo.ResearchDatasets ORDER BY CreatedUtc DESC, Id"""
        ).fetchall()
    return [{"id": r[0], "items": r[1], "weeks": r[2], "created": r[3]} for r in rows]
