"""Nghiệp vụ lập kế hoạch: dự báo thích ứng 3 giai đoạn (cold-start + RF), tồn dư FEFO 3 bậc, cấu hình bền vững & cache."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from functools import lru_cache
import hashlib
import json
from math import ceil
import threading

from backend.application import datasets
from backend.application.contracts import PendingOrder, Settings
from backend.application.exceptions import NotFound, ValidationFailed
from backend.infrastructure.app_db import AppDatabase
from config import MAX_FORECAST_WEEKS, MAX_TEST_WEEKS, MIN_TEST_WEEKS, WEEK
from forecasting.evaluation import (
    backtest,
    bootstrap_mae_difference,
    classify_demand_profile,
    metrics,
    scenario_coverage,
    subgroup_metrics,
)
from forecasting.models import (
    compute_permutation_importance,
    forecast_scenarios_adaptive,
    tune_hyperparameters,
)
from inventory import reviews as review_store
from inventory.replenishment import purchase
from inventory.simulation import sensitivity_analysis, simulate
from inventory.stock import Lot, advance, project

NEAR_EXPIRY_DAYS = 30
VERIFIED_HORIZON_WEEKS = 26

_CACHE_LOCK = threading.RLock()
_OVERVIEW_CACHE: dict[str, dict] = {}
_ANALYTICS_CACHE: dict[str, object] = {}
_OVERVIEW_STATS = {"hits": 0, "misses": 0}
_ANALYTICS_STATS = {"hits": 0, "misses": 0}


@lru_cache(maxsize=256)
def _cached_adaptive(demand_t: tuple, weeks_t: tuple, horizon: int, observed_weeks: int, initial_demand: float | None):
    return forecast_scenarios_adaptive(
        demand_t, weeks_t, horizon,
        observed_weeks=observed_weeks, initial_demand=initial_demand,
    )


def invalidate_cache() -> None:
    with _CACHE_LOCK:
        _OVERVIEW_CACHE.clear()
        _ANALYTICS_CACHE.clear()
        _cached_adaptive.cache_clear()


def cache_stats() -> dict:
    with _CACHE_LOCK:
        adaptive_info = _cached_adaptive.cache_info()
        return {
            "overviewEntries": len(_OVERVIEW_CACHE),
            "overviewHits": _OVERVIEW_STATS["hits"],
            "overviewMisses": _OVERVIEW_STATS["misses"],
            "analyticsEntries": len(_ANALYTICS_CACHE),
            "analyticsHits": _ANALYTICS_STATS["hits"],
            "analyticsMisses": _ANALYTICS_STATS["misses"],
            "adaptiveForecast": {
                "hits": adaptive_info.hits,
                "misses": adaptive_info.misses,
                "currsize": adaptive_info.currsize,
                "maxsize": adaptive_info.maxsize,
            },
        }


def _analytics_cached(kind: str, key_parts: list, compute_fn):
    key = hashlib.sha256(json.dumps([kind, key_parts], sort_keys=True, default=str).encode()).hexdigest()
    with _CACHE_LOCK:
        cached = _ANALYTICS_CACHE.get(key)
        if cached is not None:
            _ANALYTICS_STATS["hits"] += 1
            return cached
        _ANALYTICS_STATS["misses"] += 1
    result = compute_fn()
    with _CACHE_LOCK:
        if len(_ANALYTICS_CACHE) > 64:
            _ANALYTICS_CACHE.clear()
        _ANALYTICS_CACHE[key] = result
    return result


def plan_scenarios(weeks, demand, lots, settings: Settings, *, lifecycle: dict | None = None) -> tuple[dict, list[date]]:
    start = weeks[-1] + WEEK
    expiry_horizon = max((ceil((lot.expiry - start) / WEEK) + 1 for lot in lots), default=1)
    horizon = min(MAX_FORECAST_WEEKS, max(12, settings.lead + settings.shelf + 1, expiry_horizon))
    obs = lifecycle["observedWeeks"] if lifecycle else len(demand)
    init_d = lifecycle["initialDemand"] if lifecycle else None
    scenarios = _cached_adaptive(tuple(demand), tuple(weeks), horizon, int(obs), init_d)
    dates = [start + i * WEEK for i in range(horizon)]
    return scenarios, dates


def default_settings(
    lots,
    identifier: str = datasets.DEMO,
    code: str = "",
    app_db: AppDatabase | None = None,
    *,
    saved_all: dict[str, dict] | None = None,
    meta: dict | None = None,
) -> Settings:
    # Ưu tiên cấu hình đã lưu bền vững trong DB nếu có
    if code:
        if saved_all is None and app_db is not None:
            saved_all = app_db.get_all_item_settings(identifier)
        if saved_all and code in saved_all:
            return Settings.model_validate(saved_all[code])

    if meta is None:
        meta = datasets.get_metadata(identifier, app_db)
    item_meta = meta.get("itemsMeta", {}).get(code, {}) if code else {}
    pending_raw = meta.get("pendingOrders", {}).get(code, []) if code else []
    cost = int(item_meta.get("cost") or (lots[0].cost if lots else 0))
    pack = max(1, int(item_meta.get("pack", 10)))
    lead = max(1, min(8, int(item_meta.get("leadWeeks", 2))))
    reserve = max(0, int(item_meta.get("reserve", 15)))
    shelf = max(2, min(52, int(item_meta.get("shelf", 8))))
    moq = max(0, int(item_meta.get("moq", 0)))
    pending_list = []
    if pending_raw:
        for idx, entry in enumerate(pending_raw):
            qty = int(entry.get("quantity", 0))
            if qty > 0:
                pending_list.append(PendingOrder(weeksAway=min(52, max(1, idx + 1)), quantity=qty))
    return Settings(
        lead=lead,
        pack=pack,
        reserve=reserve,
        shelf=shelf,
        cost=min(1000000000, cost),
        moq=moq,
        pending=pending_list,
    )


def save_persistent_settings(identifier: str, code: str, settings: Settings, app_db: AppDatabase) -> dict:
    datasets.item_data(identifier, code, app_db)
    saved = app_db.save_item_settings(identifier, code, settings.model_dump(mode="json"))
    invalidate_cache()
    return saved


def _pending_lots(start: date, settings: Settings) -> list[tuple[date, Lot]]:
    out = []
    for idx, entry in enumerate(settings.pending, start=1):
        arrival = start + (entry.weeksAway - 1) * WEEK
        shelf = entry.shelf or settings.shelf
        out.append((arrival, Lot(f"CHO-VE-{idx}", entry.quantity, arrival + shelf * WEEK, settings.cost)))
    return out


def suggestions(weeks, demand, lots, settings: Settings, *, lifecycle: dict | None = None):
    scenarios, dates = plan_scenarios(weeks, demand, lots, settings, lifecycle=lifecycle)
    predictions = scenarios["base"]
    window = predictions[:settings.lead + settings.shelf + 1]
    pending = _pending_lots(dates[0], settings)
    obs = lifecycle["observedWeeks"] if lifecycle else len(demand)
    mean_ref = (
        predictions[0]
        if obs < 4
        else sum(demand[-min(4, obs):]) / min(4, obs)
    )
    quantities = {
        policy: purchase(
            policy, lots, pending, dates[0], window,
            mean_ref, *settings.arguments(), moq=settings.moq,
        )
        for policy in "ABC"
    }
    return quantities, dates[0], scenarios, dates


def alert_tier_and_reason(remaining: int, risk_low, risk_base, risk_high, in_verified_window: bool) -> tuple[str, str]:
    if remaining <= 0:
        return "Quá hạn", "Lô đã hết hạn tại thời điểm đầu kỳ kế hoạch — cần cách ly, không cấp phát."
    if not in_verified_window:
        return "Chưa đủ cơ sở", f"Hạn dùng ngoài khoảng dự báo đã kiểm chứng ({VERIFIED_HORIZON_WEEKS} tuần)."
    if risk_base and risk_base > 0:
        return "Cao", f"Dự kiến tồn dư {int(risk_base)} đv ngay ở kịch bản nhu cầu cơ sở (còn {remaining} ngày)."
    if risk_low and risk_low > 0:
        return "Trung bình", f"Hết ở kịch bản cơ sở nhưng có thể tồn dư {int(risk_low)} đv nếu nhu cầu giảm về kịch bản thấp."
    if remaining <= NEAR_EXPIRY_DAYS:
        return "Trung bình", f"Lô cận hạn ({remaining} ngày còn lại), cần theo dõi ưu tiên xuất FEFO."
    return "Thấp", "Ước tính tiêu thụ hết trước hạn dùng ở cả 3 kịch bản nhu cầu."


def _fefo_lot_trace(lots, dates, demand_forecast) -> dict[str, list[dict]]:
    stock = [replace(lot) for lot in lots]
    trace: dict[str, list[dict]] = {lot.code: [] for lot in lots}
    limit_weeks = min(len(dates), 26)
    for week, amount in zip(dates[:limit_weeks], demand_forecast[:limit_weeks]):
        before = {lot.code: lot.quantity for lot in stock}
        stock, expired, _ = advance(stock, week, round(amount))
        after = {lot.code: lot.quantity for lot in stock}
        exp_map = {lot.code: lot.quantity for lot in expired}
        for code, start_qty in before.items():
            if start_qty <= 0 and exp_map.get(code, 0) <= 0:
                continue
            exp_q = exp_map.get(code, 0)
            end_q = after.get(code, 0)
            issued_q = max(0, start_qty - end_q - exp_q)
            trace[code].append({
                "week": week,
                "start": start_qty,
                "issued": issued_q,
                "expired": exp_q,
                "end": end_q,
            })
    return trace


def _overview_cache_key(identifier: str, configurations: dict[str, Settings], app_db: AppDatabase | None) -> str:
    db_path = str(app_db.path) if app_db is not None else ""
    cfg_dump = {k: v.model_dump(mode="json") for k, v in sorted(configurations.items())}
    raw = json.dumps([identifier, db_path, cfg_dump], sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()


def overview(identifier: str, configurations: dict[str, Settings], app_db: AppDatabase | None = None) -> dict:
    cache_key = _overview_cache_key(identifier, configurations, app_db)
    with _CACHE_LOCK:
        cached = _OVERVIEW_CACHE.get(cache_key)
        if cached is not None:
            _OVERVIEW_STATS["hits"] += 1
            return cached
        _OVERVIEW_STATS["misses"] += 1

    weeks, demand, lots, lifecycle = datasets.get_dataset_with_lifecycle(identifier, app_db)
    meta = datasets.get_metadata(identifier, app_db)
    saved_all = app_db.get_all_item_settings(identifier) if app_db is not None else {}
    rows = []
    budget_a = budget_b = budget_c = total_stock_value = 0.0
    for code, values in demand.items():
        stock = lots[code]
        lc = lifecycle[code]
        cfg = configurations.get(
            code,
            default_settings(stock, identifier, code, app_db, saved_all=saved_all, meta=meta),
        )
        quantities, start, scenarios, dates = suggestions(weeks, values, stock, cfg, lifecycle=lc)
        predictions = scenarios["base"]
        expired_base, _ = project(stock, dates, predictions)
        expired_low, _ = project(stock, dates, scenarios["low"])
        available = sum(lot.quantity for lot in stock if lot.expiry > dates[0])
        profile = (
            classify_demand_profile(values)
            if lc["observedWeeks"] >= 52
            else {"demandGroup": "Vật tư mới (<52t)", "averageDemandInterval": None, "positiveDemandCvSquared": None}
        )
        unit_cost = float(cfg.cost or (stock[0].cost if stock else 0))
        stock_val = sum(lot.quantity * lot.cost for lot in stock if lot.expiry > dates[0])
        b_a = quantities["A"] * unit_cost
        b_b = quantities["B"] * unit_cost
        b_c = quantities["C"] * unit_cost
        budget_a += b_a
        budget_b += b_b
        budget_c += b_c
        total_stock_value += stock_val
        rows.append({
            "code": code,
            "name": datasets.item_name(identifier, code, app_db),
            "available": available,
            "prediction": predictions[0],
            "predictionLow": scenarios["low"][0],
            "predictionHigh": scenarios["high"][0],
            "coverage": available / predictions[0] if predictions[0] else None,
            "alerts": sum(lot.quantity > 0 and (lot.expiry - dates[0]).days <= NEAR_EXPIRY_DAYS for lot in stock),
            "lots": len(stock),
            "risk": sum(lot.quantity for lot in expired_base),
            "riskLow": sum(lot.quantity for lot in expired_low),
            "loss": sum(lot.quantity * lot.cost for lot in expired_base),
            "stockValue": stock_val,
            "unitCost": unit_cost,
            "suggestedA": quantities["A"],
            "suggestedB": quantities["B"],
            "suggestedC": quantities["C"],
            "budgetC": b_c,
            "demandGroup": profile["demandGroup"],
            "adi": profile["averageDemandInterval"],
            "cv2": profile["positiveDemandCvSquared"],
            "pendingQty": sum(p.quantity for p in cfg.pending),
            "forecastMode": scenarios["forecastMode"],
            "forecastModeLabel": scenarios["forecastModeLabel"],
            "observedWeeks": lc["observedWeeks"],
            "isNew": lc["isNew"],
        })
    result = {
        "end": weeks[-1],
        "start": weeks[-1] + WEEK,
        "weeks": len(weeks),
        "datasetName": meta.get("name"),
        "sourceKind": meta.get("sourceKind", "standard" if identifier == datasets.DEMO else "csv-2"),
        "qualityTable": meta.get("qualityTable"),
        "budgetSummary": {
            "budgetA": budget_a,
            "budgetB": budget_b,
            "budgetC": budget_c,
            "savingVsA": budget_a - budget_c,
            "totalStockValue": total_stock_value,
        },
        "items": rows,
    }
    with _CACHE_LOCK:
        if len(_OVERVIEW_CACHE) > 32:
            _OVERVIEW_CACHE.clear()
        _OVERVIEW_CACHE[cache_key] = result
    return result


def item_detail(identifier: str, code: str, settings: Settings | None, app_db: AppDatabase | None = None) -> dict:
    weeks, all_demand, all_lots, lifecycle = datasets.get_dataset_with_lifecycle(identifier, app_db)
    if code not in all_demand:
        raise NotFound("Không tìm thấy mã vật tư.")
    demand = all_demand[code]
    lots = all_lots[code]
    lc = lifecycle[code]
    settings = settings or default_settings(lots, identifier, code, app_db)
    quantities, start, scenarios, dates = suggestions(weeks, demand, lots, settings, lifecycle=lc)
    predictions = scenarios["base"]

    verified_cutoff = start + VERIFIED_HORIZON_WEEKS * WEEK
    expired_low, _ = project(lots, dates, scenarios["low"])
    expired_base, _ = project(lots, dates, scenarios["base"])
    expired_high, _ = project(lots, dates, scenarios["high"])
    lot_trace = _fefo_lot_trace(lots, dates, scenarios["base"])
    risks_low = {lot.code: lot.quantity for lot in expired_low}
    risks_base = {lot.code: lot.quantity for lot in expired_base}
    risks_high = {lot.code: lot.quantity for lot in expired_high}

    custom_lot_codes = (
        {cl["lot_code"] for cl in app_db.list_custom_lots(identifier, code)}
        if app_db is not None
        else set()
    )
    custom_item_info = app_db.get_custom_item(identifier, code) if app_db is not None else None

    rows = []
    for lot in sorted(lots, key=lambda entry: (entry.expiry, entry.code)):
        remaining = (lot.expiry - start).days
        in_horizon = lot.expiry <= dates[-1]
        in_verified = lot.expiry <= verified_cutoff
        r_low = risks_low.get(lot.code, 0) if in_horizon else None
        r_base = risks_base.get(lot.code, 0) if in_horizon else None
        r_high = risks_high.get(lot.code, 0) if in_horizon else None
        tier, reason = alert_tier_and_reason(remaining, r_low, r_base, r_high, in_verified)
        rows.append({
            "code": lot.code,
            "quantity": lot.quantity,
            "expiry": lot.expiry,
            "cost": lot.cost,
            "remaining": remaining,
            "risk": r_base,
            "riskLow": r_low,
            "riskHigh": r_high,
            "value": r_base * lot.cost if r_base is not None else None,
            "status": tier,
            "reason": reason,
            "isCustom": lot.code in custom_lot_codes,
        })

    available = sum(lot.quantity for lot in lots if lot.expiry > start)
    pending_total = sum(p.quantity for p in settings.pending)
    protection_demand = sum(predictions[:settings.lead + 1])
    profile = (
        classify_demand_profile(demand)
        if lc["observedWeeks"] >= 52
        else {
            "weeks": lc["observedWeeks"],
            "zeroWeeks": 0,
            "mean": round(predictions[0], 2),
            "sd": 0.0,
            "median": round(predictions[0], 2),
            "iqr": 0.0,
            "averageDemandInterval": None,
            "positiveDemandCvSquared": None,
            "demandGroup": "Vật tư mới (<52t)",
        }
    )

    explanation = {
        "policyC": quantities["C"],
        "protectionWeeks": settings.lead + 1,
        "protectionDemand": round(protection_demand, 1),
        "available": available,
        "pendingInbound": pending_total,
        "reserve": settings.reserve,
        "pack": settings.pack,
        "moq": settings.moq,
        "targetFillRate": round(settings.target * 100, 1),
        "summary": (
            f"[{scenarios['forecastModeLabel']}] Kỳ bảo vệ {settings.lead + 1} tuần cần dự báo {protection_demand:,.1f} đv; "
            f"tồn khả dụng {available:,} đv, hàng chờ về {pending_total:,} đv, tồn dự phòng {settings.reserve:,} đv. "
            f"Phương án C chọn mức đặt nhỏ nhất hợp quy cách ({settings.pack}"
            + (f", MOQ {settings.moq}" if settings.moq else "")
            + f") đạt mục tiêu đáp ứng {settings.target:.0%} đồng thời hạn chế tồn dư hết hạn theo FEFO."
        ),
        "disclaimer": (
            "Hệ thống chỉ hỗ trợ ra quyết định; cán bộ kho cần rà soát và phê duyệt. "
            "Cảnh báo tồn dư không đồng nghĩa phải loại bỏ lô hay tăng sử dụng không cần thiết."
        ),
    }

    tx_list = app_db.list_custom_transactions(identifier, code) if app_db is not None else []
    saved_persisted = bool(app_db is not None and code in app_db.get_all_item_settings(identifier))

    return {
        "code": code,
        "name": datasets.item_name(identifier, code, app_db),
        "settings": settings,
        "settingsPersisted": saved_persisted,
        "profile": profile,
        "forecastMode": scenarios["forecastMode"],
        "forecastModeLabel": scenarios["forecastModeLabel"],
        "observedWeeks": lc["observedWeeks"],
        "isNew": lc["isNew"],
        "customItem": custom_item_info,
        "weeks": weeks,
        "demand": demand,
        "dates": dates,
        "predictions": predictions,
        "predictionsLow": scenarios["low"],
        "predictionsHigh": scenarios["high"],
        "residualQuantiles": scenarios["residualQuantiles"],
        "lots": rows,
        "lotSchedule": lot_trace,
        "transactions": tx_list[:50],
        "suggestions": quantities,
        "protectionDemand": protection_demand,
        "available": available,
        "pendingInbound": pending_total,
        "explanation": explanation,
    }


def review_history(identifier: str, code: str, app_db: AppDatabase | None = None) -> list[dict]:
    datasets.item_data(identifier, code, app_db)
    return review_store.history_records(datasets.storage_key(identifier), code)


def save_review(identifier: str, code: str, settings: Settings, approved: int, note: str,
                reviewer: str, app_db: AppDatabase | None = None) -> dict:
    weeks, all_demand, all_lots, lifecycle = datasets.get_dataset_with_lifecycle(identifier, app_db)
    if code not in all_demand:
        raise NotFound("Không tìm thấy mã vật tư.")
    quantities, start, _, _ = suggestions(weeks, all_demand[code], all_lots[code], settings, lifecycle=lifecycle[code])
    suggested = quantities["C"]
    if approved % settings.pack:
        raise ValidationFailed(f"Lượng nhập phải là bội số của {settings.pack}.")
    note = note.strip()
    if approved != suggested and not note:
        raise ValidationFailed("Nhập lý do khi điều chỉnh lượng đề xuất.")
    review_store.save_review(datasets.storage_key(identifier), code, start, suggested, approved, note,
                             reviewer=reviewer)
    return {"saved": True, "suggested": suggested, "approved": approved, "planningWeek": start}


def check_periods(periods: int) -> None:
    if not MIN_TEST_WEEKS <= periods <= MAX_TEST_WEEKS:
        raise ValidationFailed(f"Số tuần kiểm định phải từ {MIN_TEST_WEEKS} đến {MAX_TEST_WEEKS}.")


def _require_full_history(identifier: str, code: str, app_db: AppDatabase | None):
    weeks, all_demand, _, lifecycle = datasets.get_dataset_with_lifecycle(identifier, app_db)
    if code not in all_demand:
        raise NotFound("Không tìm thấy mã vật tư.")
    lc = lifecycle[code]
    if lc["observedWeeks"] < 52:
        raise ValidationFailed(
            f"Vật tư '{code}' mới tích lũy {lc['observedWeeks']}/52 tuần dữ liệu. "
            "Theo Mục 14.3 Đề cương, mã mới (< 12 tháng) được loại trừ khỏi kiểm định/mô phỏng học máy "
            "và tạm dùng dự báo thích ứng (khởi tạo / trung bình trượt)."
        )
    return weeks, all_demand[code]


def evaluate(identifier: str, code: str, periods: int, *, tune: bool = False,
             app_db: AppDatabase | None = None) -> dict:
    check_periods(periods)
    weeks, demand = _require_full_history(identifier, code, app_db)
    db_path = str(app_db.path) if app_db is not None else ""

    def _compute():
        split = len(weeks) - periods
        tuning = None
        params = None
        if tune:
            tuning = tune_hyperparameters(demand[:split], weeks[:split])
            params = tuning["bestParams"]
        rows = backtest(demand, weeks, periods, params=params, include_scenarios=True)
        best, difference, low, high = bootstrap_mae_difference(rows)
        profile = classify_demand_profile(demand[:-periods])
        subgroups = subgroup_metrics(rows, best)
        importance = compute_permutation_importance(demand, weeks, periods, params=params)
        coverage = scenario_coverage(rows)
        return {
            "metrics": metrics(rows),
            "rows": rows,
            "baseline": best,
            "difference": float(difference),
            "low": float(low),
            "high": float(high),
            "scenarioCoverage": coverage,
            "trainingProfile": profile,
            "subgroups": subgroups,
            "permutationImportance": importance,
            "tuning": tuning,
        }

    return _analytics_cached("eval", [identifier, db_path, code, periods, tune, len(weeks)], _compute)


def simulation(identifier: str, code: str, settings: Settings, periods: int, opening: int,
               app_db: AppDatabase | None = None):
    check_periods(periods)
    if not 0 <= opening <= 1_000_000:
        raise ValidationFailed("Tồn đầu kỳ phải từ 0 đến 1.000.000.")
    weeks, demand = _require_full_history(identifier, code, app_db)
    db_path = str(app_db.path) if app_db is not None else ""

    def _compute():
        lots = [Lot("OPEN", opening, weeks[-periods] + settings.shelf * WEEK, settings.cost)]
        return simulate(demand, weeks, periods, lots, *settings.arguments(), moq=settings.moq)

    return _analytics_cached(
        "sim",
        [identifier, db_path, code, periods, opening, settings.model_dump(mode="json")],
        _compute,
    )


def sensitivity(identifier: str, code: str, settings: Settings, periods: int, opening: int,
                app_db: AppDatabase | None = None) -> dict:
    check_periods(periods)
    if not 0 <= opening <= 1_000_000:
        raise ValidationFailed("Tồn đầu kỳ phải từ 0 đến 1.000.000.")
    weeks, demand = _require_full_history(identifier, code, app_db)
    db_path = str(app_db.path) if app_db is not None else ""

    def _compute():
        return sensitivity_analysis(
            demand, weeks, periods, opening, *settings.arguments(), moq=settings.moq,
        )

    return _analytics_cached(
        "sens",
        [identifier, db_path, code, periods, opening, settings.model_dump(mode="json")],
        _compute,
    )
