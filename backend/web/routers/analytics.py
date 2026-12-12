"""Endpoints phân tích điều hành kho nâng cao (/api/v1/{identifier}/analytics/executive)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from backend.application import analytics
from backend.application.contracts import Settings
from backend.infrastructure.app_db import AppDatabase
from backend.web.deps import get_app_db

router = APIRouter(prefix="/api/v1", tags=["Analytics"])


@router.post("/{identifier}/analytics/executive")
def get_executive_analytics(
    identifier: str,
    configurations: dict[str, Settings] | None = None,
    db: AppDatabase = Depends(get_app_db),
):
    return analytics.executive_analytics(identifier, configurations or {}, app_db=db)
