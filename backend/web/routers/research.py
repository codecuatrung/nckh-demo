"""Endpoints hồ sơ phân tích nghiên cứu bất biến."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import Field

from backend.application import research as research_app
from backend.application.contracts import EvaluationInput, SimulationInput
from backend.application.exceptions import TooManyRequests
from backend.application.users import Principal
from backend.infrastructure.app_db import AppDatabase
from backend.infrastructure.security import RateLimiter
from backend.web.deps import client_ip, get_app_db, optional_principal

_research_rate_limiter = RateLimiter(max_requests=15, window_seconds=60)

def build_router(prefix: str, *, include_in_schema: bool = True) -> APIRouter:
    router = APIRouter(prefix=prefix, tags=["Research"], include_in_schema=include_in_schema)

    @router.post("/research/runs")
    def run_research(
        payload: Annotated[EvaluationInput | SimulationInput, Field(discriminator="kind")],
        request: Request,
        actor: Principal = Depends(optional_principal),
        db: AppDatabase = Depends(get_app_db),
    ):
        ip = client_ip(request) or "local"
        retry_after = _research_rate_limiter.check(ip)
        if retry_after > 0:
            raise TooManyRequests(f"Bạn đang chạy phân tích quá nhanh. Vui lòng thử lại sau {retry_after} giây.")
        saved = research_app.run_and_save(payload, app_db=db)
        db.write_audit(
            username=actor.username, action="research.run", entity="research_run",
            entity_id=saved["id"], detail={"kind": payload.kind, "code": payload.code, "periods": payload.periods},
            ip=client_ip(request),
        )
        return saved

    @router.get("/research/runs/{run_id}")
    def read_research_run(run_id: str, db: AppDatabase = Depends(get_app_db)):
        return research_app.get_run(run_id, app_db=db)

    return router
