"""Endpoints quản lý bộ dữ liệu CSV 2 bảng và Excel 5 bảng chuẩn hóa (Phụ lục 2A)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from backend.application import datasets
from backend.application.contracts import DatasetEdit, Upload
from backend.application.exceptions import TooManyRequests, ValidationFailed
from backend.application.users import Principal
from backend.infrastructure.app_db import AppDatabase
from backend.infrastructure.security import RateLimiter
from backend.web.deps import client_ip, get_app_db, require_permission
from data_pipeline.five_tables import build_sample_five_table_workbook

MAX_EXCEL_BYTES = 20 * 1024 * 1024
_upload_rate_limiter = RateLimiter(max_requests=20, window_seconds=60)

async def _read_bounded_body(request: Request, max_bytes: int) -> bytes:
    """Đọc toàn bộ body theo chunk để kiểm tra kích thước thực tế kể cả với chunked request."""
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > max_bytes:
            raise ValidationFailed(f"Tệp vượt quá giới hạn tối đa {max_bytes // (1024 * 1024)} MB.")
        chunks.append(chunk)
    return b"".join(chunks)

def build_router(prefix: str, *, include_in_schema: bool = True) -> APIRouter:
    router = APIRouter(prefix=prefix, tags=["Datasets"], include_in_schema=include_in_schema)

    @router.get("/datasets")
    def list_datasets(db: AppDatabase = Depends(get_app_db)):
        return datasets.catalog(db)

    @router.get("/datasets/template-5-tables.xlsx")
    def download_template():
        data = build_sample_five_table_workbook()
        return Response(
            content=data,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": 'attachment; filename="mau_5_bang_phu_luc_2A.xlsx"'},
        )

    @router.post("/datasets", status_code=201)
    def upload_dataset(
        payload: Upload,
        request: Request,
        actor: Principal = Depends(require_permission("datasets.manage")),
        db: AppDatabase = Depends(get_app_db),
    ):
        result = datasets.create(payload.demand, payload.lots, app_db=db)
        db.write_audit(
            username=actor.username, action="dataset.create", entity="dataset",
            entity_id=result["id"], detail={"items": result["items"], "weeks": result["weeks"]},
            ip=client_ip(request),
        )
        return result

    @router.post("/datasets/ingest/preview")
    async def preview_ingest(
        request: Request,
        filename: str = "",
        name: str | None = None,
        _: Principal = Depends(require_permission("datasets.manage")),
    ):
        retry = _upload_rate_limiter.check(client_ip(request) or "local")
        if retry > 0:
            raise TooManyRequests(f"Bạn đang tải tệp quá nhanh. Thử lại sau {retry} giây.", retry_after=retry)
        max_bytes = min(MAX_EXCEL_BYTES, getattr(request.app.state.settings, "max_upload_mb", 20) * 1024 * 1024)
        content = await _read_bounded_body(request, max_bytes)
        if not content:
            raise ValidationFailed("Chưa nhận được nội dung tệp tải lên.")
        return datasets.preview_universal_ingest(content, filename=filename, name=name)

    @router.post("/datasets/ingest", status_code=201)
    async def ingest_dataset(
        request: Request,
        filename: str = "",
        name: str | None = None,
        actor: Principal = Depends(require_permission("datasets.manage")),
        db: AppDatabase = Depends(get_app_db),
    ):
        retry = _upload_rate_limiter.check(client_ip(request) or "local")
        if retry > 0:
            raise TooManyRequests(f"Bạn đang tải tệp quá nhanh. Thử lại sau {retry} giây.", retry_after=retry)
        max_bytes = min(MAX_EXCEL_BYTES, getattr(request.app.state.settings, "max_upload_mb", 20) * 1024 * 1024)
        content = await _read_bounded_body(request, max_bytes)
        if not content:
            raise ValidationFailed("Chưa nhận được nội dung tệp tải lên.")
        result = datasets.create_universal_ingest(content, filename=filename, app_db=db, name=name)
        db.write_audit(
            username=actor.username,
            action="dataset.ingest",
            entity="dataset",
            entity_id=result["id"],
            detail={
                "filename": filename[:120],
                "items": result["items"],
                "weeks": result["weeks"],
                "sourceKind": (result.get("metadata") or {}).get("sourceKind"),
            },
            ip=client_ip(request),
        )
        return result

    @router.post("/datasets/upload-excel", status_code=201)
    async def upload_excel_five_tables(
        request: Request,
        name: str | None = None,
        actor: Principal = Depends(require_permission("datasets.manage")),
        db: AppDatabase = Depends(get_app_db),
    ):
        max_bytes = min(MAX_EXCEL_BYTES, getattr(request.app.state.settings, "max_upload_mb", 20) * 1024 * 1024)
        content = await _read_bounded_body(request, max_bytes)
        if not content:
            raise ValidationFailed("Chưa nhận được nội dung tệp Excel (.xlsx).")
        result = datasets.create_from_five_tables(content, app_db=db, name=name)
        db.write_audit(
            username=actor.username, action="dataset.upload_excel", entity="dataset",
            entity_id=result["id"],
            detail={"items": result["items"], "weeks": result["weeks"], "sourceKind": "excel-5"},
            ip=client_ip(request),
        )
        return result

    @router.get("/datasets/{identifier}/metadata")
    def read_dataset_metadata(identifier: str, db: AppDatabase = Depends(get_app_db)):
        return datasets.get_metadata(identifier, db)

    @router.get("/datasets/{identifier}/manage")
    def read_dataset_source(
        identifier: str,
        _: Principal = Depends(require_permission("datasets.manage")),
        db: AppDatabase = Depends(get_app_db),
    ):
        return datasets.source(identifier, app_db=db)

    @router.post("/datasets/{identifier}/manage")
    def edit_dataset(
        identifier: str,
        payload: DatasetEdit,
        request: Request,
        actor: Principal = Depends(require_permission("datasets.manage")),
        db: AppDatabase = Depends(get_app_db),
    ):
        result = datasets.edit(
            identifier, payload.demand, payload.lots, payload.note, actor.username, app_db=db
        )
        db.write_audit(
            username=actor.username, action="dataset.edit", entity="dataset",
            entity_id=result["id"],
            detail={"source": identifier, "changed": result["changed"], "note": payload.note.strip()},
            ip=client_ip(request),
        )
        return result

    return router
