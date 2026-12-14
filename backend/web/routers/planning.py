"""Endpoints lập kế hoạch: tổng quan, chi tiết 3 kịch bản, rà soát, kiểm định, mô phỏng, độ nhạy, báo cáo Excel/PDF."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from backend.application import datasets, planning
from backend.application.contracts import (
    BudgetOptimizeRequest,
    CreateItemRequest,
    CreateLotRequest,
    RecordTransactionRequest,
    Review,
    SensitivityRequest,
    Settings,
    UpdateItemRequest,
)
from backend.application.users import Principal
from backend.infrastructure.app_db import AppDatabase
from backend.web.deps import client_ip, get_app_db, require_permission
from config import MIN_TEST_WEEKS
from reports.research_export import build_order_pdf, build_research_excel

def build_router(prefix: str, *, include_in_schema: bool = True) -> APIRouter:
    router = APIRouter(prefix=prefix, tags=["Planning"], include_in_schema=include_in_schema)

    @router.post("/{identifier}/overview")
    def overview(
        identifier: str,
        configurations: dict[str, Settings],
        db: AppDatabase = Depends(get_app_db),
    ):
        return planning.overview(identifier, configurations, app_db=db)

    @router.post("/{identifier}/budget-optimize")
    def budget_optimize(
        identifier: str,
        payload: BudgetOptimizeRequest,
        db: AppDatabase = Depends(get_app_db),
    ):
        return planning.optimize_budget_allocation(
            identifier, payload.budgetCap, payload.configurations, app_db=db
        )

    @router.post("/{identifier}/item")
    def item(
        identifier: str,
        code: str,
        settings: Settings | None = None,
        db: AppDatabase = Depends(get_app_db),
    ):
        return planning.item_detail(identifier, code, settings, app_db=db)

    @router.get("/{identifier}/item/reviews")
    def reviews(identifier: str, code: str, db: AppDatabase = Depends(get_app_db)):
        return planning.review_history(identifier, code, app_db=db)

    @router.post("/{identifier}/item/reviews", status_code=201)
    def save_review(
        identifier: str,
        code: str,
        payload: Review,
        request: Request,
        actor: Principal = Depends(require_permission("orders.approve")),
        db: AppDatabase = Depends(get_app_db),
    ):
        result = planning.save_review(
            identifier, code, payload.settings, payload.approved, payload.note, actor.username, app_db=db
        )
        db.write_audit(
            username=actor.username, action="order.review", entity="item",
            entity_id=f"{identifier}:{code}",
            detail={"suggested": result["suggested"], "approved": result["approved"], "note": payload.note.strip()},
            ip=client_ip(request),
        )
        return result

    @router.get("/{identifier}/item/evaluation")
    def evaluate(
        identifier: str,
        code: str,
        periods: int = MIN_TEST_WEEKS,
        tune: bool = False,
        db: AppDatabase = Depends(get_app_db),
    ):
        return planning.evaluate(identifier, code, periods, tune=tune, app_db=db)

    @router.post("/{identifier}/item/simulation")
    def simulation(
        identifier: str,
        code: str,
        settings: Settings,
        periods: int = MIN_TEST_WEEKS,
        opening: int = 100,
        db: AppDatabase = Depends(get_app_db),
    ):
        return planning.simulation(identifier, code, settings, periods, opening, app_db=db)

    @router.post("/{identifier}/item/sensitivity")
    def sensitivity(
        identifier: str,
        code: str,
        payload: SensitivityRequest,
        db: AppDatabase = Depends(get_app_db),
    ):
        return planning.sensitivity(
            identifier, code, payload.settings, payload.periods, payload.opening, app_db=db
        )

    @router.post("/{identifier}/reports/excel")
    def export_excel(
        identifier: str,
        configurations: dict[str, Settings] | None = None,
        periods: int = MIN_TEST_WEEKS,
        db: AppDatabase = Depends(get_app_db),
    ):
        planning.check_periods(periods)
        data = build_research_excel(identifier, configurations or {}, periods=periods, app_db=db)
        return Response(
            content=data,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="bao_cao_nckh_{identifier[:8]}.xlsx"'},
        )

    @router.post("/{identifier}/reports/pdf")
    def export_pdf(
        identifier: str,
        configurations: dict[str, Settings] | None = None,
        db: AppDatabase = Depends(get_app_db),
    ):
        data = build_order_pdf(identifier, configurations or {}, app_db=db)
        return Response(
            content=data,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="phieu_de_xuat_{identifier[:8]}.pdf"'},
        )

    @router.post("/{identifier}/catalog/items", status_code=201)
    def create_item(
        identifier: str,
        payload: CreateItemRequest,
        request: Request,
        actor: Principal = Depends(require_permission("datasets.manage")),
        db: AppDatabase = Depends(get_app_db),
    ):
        item = datasets.add_custom_item(identifier, payload.model_dump(), app_db=db)
        planning.invalidate_cache()
        db.write_audit(
            username=actor.username, action="catalog.add_item", entity="item",
            entity_id=f"{identifier}:{item['code']}",
            detail={"name": item["name"], "initialDemand": item["initial_demand"]},
            ip=client_ip(request),
        )
        return item

    @router.post("/{identifier}/catalog/items/{code}/lots", status_code=201)
    def create_lot(
        identifier: str,
        code: str,
        payload: CreateLotRequest,
        request: Request,
        actor: Principal = Depends(require_permission("datasets.manage")),
        db: AppDatabase = Depends(get_app_db),
    ):
        lot = datasets.add_custom_lot(
            identifier, code, lot_code=payload.lotCode, quantity=payload.quantity,
            expiry=payload.expiry, cost=payload.cost, app_db=db,
        )
        planning.invalidate_cache()
        db.write_audit(
            username=actor.username, action="catalog.add_lot", entity="lot",
            entity_id=f"{identifier}:{code}:{payload.lotCode}",
            detail={"quantity": payload.quantity, "expiry": payload.expiry, "cost": payload.cost},
            ip=client_ip(request),
        )
        return lot

    @router.patch("/{identifier}/catalog/items/{code}")
    def patch_item(
        identifier: str,
        code: str,
        payload: UpdateItemRequest,
        request: Request,
        actor: Principal = Depends(require_permission("datasets.manage")),
        db: AppDatabase = Depends(get_app_db),
    ):
        updated = datasets.update_custom_item(identifier, code, payload.model_dump(exclude_none=True), app_db=db)
        planning.invalidate_cache()
        db.write_audit(
            username=actor.username, action="catalog.update_item", entity="item",
            entity_id=f"{identifier}:{code}", detail=payload.model_dump(exclude_none=True),
            ip=client_ip(request),
        )
        return updated

    @router.delete("/{identifier}/catalog/items/{code}")
    def remove_item(
        identifier: str,
        code: str,
        request: Request,
        actor: Principal = Depends(require_permission("datasets.manage")),
        db: AppDatabase = Depends(get_app_db),
    ):
        datasets.delete_custom_item(identifier, code, app_db=db)
        planning.invalidate_cache()
        db.write_audit(
            username=actor.username, action="catalog.delete_item", entity="item",
            entity_id=f"{identifier}:{code}", ip=client_ip(request),
        )
        return {"deleted": True}

    @router.delete("/{identifier}/catalog/items/{code}/lots/{lot_code}")
    def remove_lot(
        identifier: str,
        code: str,
        lot_code: str,
        request: Request,
        actor: Principal = Depends(require_permission("datasets.manage")),
        db: AppDatabase = Depends(get_app_db),
    ):
        datasets.delete_custom_lot(identifier, code, lot_code, app_db=db)
        planning.invalidate_cache()
        db.write_audit(
            username=actor.username, action="catalog.delete_lot", entity="lot",
            entity_id=f"{identifier}:{code}:{lot_code}", ip=client_ip(request),
        )
        return {"deleted": True}

    @router.post("/{identifier}/catalog/items/{code}/transactions", status_code=201)
    def create_transaction(
        identifier: str,
        code: str,
        payload: RecordTransactionRequest,
        request: Request,
        actor: Principal = Depends(require_permission("datasets.manage")),
        db: AppDatabase = Depends(get_app_db),
    ):
        tx = datasets.record_transaction(
            identifier, code, lot_code=payload.lotCode, tx_date=payload.txDate,
            tx_type=payload.txType, quantity=payload.quantity, note=payload.note,
            username=actor.username, app_db=db,
        )
        planning.invalidate_cache()
        db.write_audit(
            username=actor.username, action="catalog.transaction", entity="transaction",
            entity_id=f"{identifier}:{code}",
            detail={"type": payload.txType, "lot": payload.lotCode, "quantity": payload.quantity, "date": payload.txDate},
            ip=client_ip(request),
        )
        return tx

    @router.put("/{identifier}/items/{code}/settings")
    def persist_settings(
        identifier: str,
        code: str,
        payload: Settings,
        request: Request,
        actor: Principal = Depends(require_permission("datasets.manage")),
        db: AppDatabase = Depends(get_app_db),
    ):
        saved = planning.save_persistent_settings(identifier, code, payload, app_db=db)
        db.write_audit(
            username=actor.username, action="item.save_settings", entity="item",
            entity_id=f"{identifier}:{code}",
            detail={"lead": payload.lead, "pack": payload.pack, "reserve": payload.reserve, "moq": payload.moq},
            ip=client_ip(request),
        )
        return {"saved": True, "settings": saved}

    return router
