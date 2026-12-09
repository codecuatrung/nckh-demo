"""Kho hồ sơ phân tích nghiên cứu trên SQL Server (bảng ResearchRuns)."""

from contextlib import closing
import json

from backend.infrastructure.sqlserver.dataset_store import connect


def get(run_id):
    with closing(connect()) as connection:
        row = connection.execute(
            "SELECT ReportJson, CreatedUtc FROM dbo.ResearchRuns WHERE RunId = ?", run_id,
        ).fetchone()
    if row is None:
        return None
    return {"id": run_id, "createdUtc": row[1].isoformat() + "Z", **json.loads(row[0])}


def save(run_id, report):
    data = json.dumps(report, ensure_ascii=False, allow_nan=False)
    with closing(connect()) as connection:
        connection.execute(
            """INSERT INTO dbo.ResearchRuns (RunId, ReportJson)
               SELECT ?, ? WHERE NOT EXISTS (
                   SELECT 1 FROM dbo.ResearchRuns WITH (UPDLOCK, HOLDLOCK) WHERE RunId = ?
               )""",
            run_id, data, run_id,
        )
        row = connection.execute(
            "SELECT ReportJson, CreatedUtc FROM dbo.ResearchRuns WHERE RunId = ?", run_id,
        ).fetchone()
        connection.commit()
    return {"id": run_id, "createdUtc": row[1].isoformat() + "Z", **json.loads(row[0])}
