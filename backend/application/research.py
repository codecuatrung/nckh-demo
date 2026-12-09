"""Nghiệp vụ tạo và tra cứu hồ sơ phân tích nghiên cứu bất biến (SQL Server hoặc SQLite cục bộ)."""

from __future__ import annotations

from fastapi.encoders import jsonable_encoder

from backend import research as research_engine
from backend.application import datasets
from backend.application.contracts import EvaluationInput, SimulationInput
from backend.application.exceptions import NotFound
from backend.infrastructure.app_db import AppDatabase
from backend.infrastructure.sqlserver import research_store


def run_and_save(payload: EvaluationInput | SimulationInput, app_db: AppDatabase | None = None) -> dict:
    weeks, demand, _ = datasets.item_data(payload.dataset, payload.code, app_db)
    data_hash = datasets.storage_key(payload.dataset)
    run_id, specification = research_engine.describe_run(payload, data_hash, weeks)

    use_sql = datasets._use_sqlserver()
    saved = (
        datasets.access_store(research_store.get, run_id)
        if use_sql
        else (app_db.get_research_run(run_id) if app_db else None)
    )
    if saved is not None:
        return saved

    if isinstance(payload, EvaluationInput):
        result = research_engine.evaluation_report(weeks, demand, payload.periods, tune=payload.tune)
    else:
        result = research_engine.simulation_report(
            weeks, demand, payload.periods, payload.opening, payload.settings
        )
    report = jsonable_encoder({"specification": specification, "result": result})
    if use_sql:
        return datasets.access_store(research_store.save, run_id, report)
    if app_db is not None:
        return app_db.save_research_run(run_id, report)
    return {"id": run_id, **report}


def get_run(run_id: str, app_db: AppDatabase | None = None) -> dict:
    saved = (
        datasets.access_store(research_store.get, run_id)
        if datasets._use_sqlserver()
        else (app_db.get_research_run(run_id) if app_db else None)
    )
    if saved is None:
        raise NotFound("Không tìm thấy hồ sơ phân tích.")
    return saved
