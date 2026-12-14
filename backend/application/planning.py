"""Nghiệp vụ lập kế hoạch: dự báo thích ứng 3 giai đoạn (cold-start + RF), tồn dư FEFO 3 bậc, cấu hình bền vững & cache."""

from __future__ import annotations

from collections import OrderedDict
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
_OVERVIEW_CACHE_MAX = 32
_ANALYTICS_CACHE_MAX = 64
_OVERVIEW_CACHE: OrderedDict[str, dict] = OrderedDict()
_ANALYTICS_CACHE: OrderedDict[str, object] = OrderedDict()
_INFLIGHT_LOCKS: dict[str, threading.Lock] = {}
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
        if key in _ANALYTICS_CACHE:
            _ANALYTICS_CACHE.move_to_end(key)
            _ANALYTICS_STATS["hits"] += 1
            return _ANALYTICS_CACHE[key]
        key_lock = _INFLIGHT_LOCKS.setdefault(key, threading.Lock())
    with key_lock:
        with _CACHE_LOCK:
            if key in _ANALYTICS_CACHE:
                _ANALYTICS_CACHE.move_to_end(key)
                _ANALYTICS_STATS["hits"] += 1
                return _ANALYTICS_CACHE[key]
            _ANALYTICS_STATS["misses"] += 1
        try:
            result = compute_fn()
        except Exception:
            with _CACHE_LOCK:
                if _INFLIGHT_LOCKS.get(key) is key_lock:
                    _INFLIGHT_LOCKS.pop(key, None)
            raise
        with _CACHE_LOCK:
            _ANALYTICS_CACHE[key] = result
            _ANALYTICS_CACHE.move_to_end(key)
            while len(_ANALYTICS_CACHE) > _ANALYTICS_CACHE_MAX:
                _ANALYTICS_CACHE.popitem(last=False)
            if _INFLIGHT_LOCKS.get(key) is key_lock:
                _INFLIGHT_LOCKS.pop(key, None)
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

def _demand_trend(demand: list[float | int], observed_weeks: int) -> dict:
    """Phân tích xu hướng 4 tuần gần nhất so với 12 tuần liền trước."""
    n = min(len(demand), observed_weeks) if observed_weeks else len(demand)
    if n < 8:
        recent = sum(demand[-n:]) / n if n else 0.0
        return {
            "recent4wAvg": round(recent, 2),
            "prev12wAvg": None,
            "changePct": None,
            "direction": "insufficient",
            "label": f"Chưa đủ lịch sử xu hướng ({n} tuần quan sát)",
        }
    recent_slice = demand[-4:]
    prev_slice = demand[-min(n, 16):-4]
    recent_avg = sum(recent_slice) / len(recent_slice)
    prev_avg = sum(prev_slice) / len(prev_slice) if prev_slice else 0.0
    if prev_avg <= 0:
        change_pct = 100.0 if recent_avg > 0 else 0.0
    else:
        change_pct = round((recent_avg - prev_avg) / prev_avg * 100.0, 1)

    if change_pct >= 15.0:
        direction, label = "increasing", f"Tăng mạnh (+{change_pct:.1f}% so với {len(prev_slice)} tuần trước)"
    elif change_pct >= 5.0:
        direction, label = "increasing", f"Tăng nhẹ (+{change_pct:.1f}% so với {len(prev_slice)} tuần trước)"
    elif change_pct <= -15.0:
        direction, label = "decreasing", f"Giảm mạnh ({change_pct:.1f}% so với {len(prev_slice)} tuần trước)"
    elif change_pct <= -5.0:
        direction, label = "decreasing", f"Giảm nhẹ ({change_pct:.1f}% so với {len(prev_slice)} tuần trước)"
    else:
        direction, label = "stable", f"Ổn định ({change_pct:+.1f}% so với {len(prev_slice)} tuần trước)"
    return {
        "recent4wAvg": round(recent_avg, 2),
        "prev12wAvg": round(prev_avg, 2),
        "changePct": change_pct,
        "direction": direction,
        "label": label,
    }

def _demand_group_explanation(group: str) -> str:
    mapping = {
        "Ổn định (Smooth)": "Nhu cầu đều và ít biến động — phù hợp tối ưu tồn kho gọn, giảm tồn dự phòng dư thừa.",
        "Gián đoạn (Intermittent)": "Có nhiều tuần không phát sinh nhu cầu — dễ tồn đọng kéo dài nếu đặt theo trung bình cũ.",
        "Biến động (Erratic)": "Phát sinh đều nhưng lượng dùng mỗi tuần dao động mạnh — cần theo dõi dải kịch bản Thấp–Cao.",
        "Gồ ghề (Lumpy)": "Vừa gián đoạn vừa biến động lớn — rủi ro cao nhất cả thiếu hàng lẫn hết hạn; cần rà soát kỹ trước khi duyệt.",
    }
    return mapping.get(group, "Vật tư mới (< 52 tuần lịch sử) — đang dùng dự báo thích ứng, cần theo dõi thực tế hàng tuần.")

def _build_executive_analysis(rows: list[dict], budget_summary: dict) -> dict:
    """Tổng hợp phân tích chuyên sâu toàn kho: ABC Pareto, điểm sức khỏe kho, nhóm rủi ro và hành động ưu tiên."""
    total_items = len(rows)
    if not total_items:
        return {
            "healthScore": 100,
            "healthLabel": "Chưa có dữ liệu",
            "abcBreakdown": {"basis": "budgetC", "A": {"count": 0, "sharePct": 0.0, "codes": []}, "B": {"count": 0, "sharePct": 0.0, "codes": []}, "C": {"count": 0, "sharePct": 0.0, "codes": []}},
            "riskSummary": {"stockoutCount": 0, "expiryRiskCount": 0, "volatileCount": 0, "totalLoss": 0.0, "lossPctOfStock": 0.0},
            "keyInsights": [],
            "priorityActions": [],
        }

    # 1. Phân nhóm Pareto ABC theo giá trị dự trù PA C (fallback sang giá trị tồn nếu tổng PA C = 0)
    total_budget_c = sum(float(r.get("budgetC") or 0) for r in rows)
    basis = "budgetC" if total_budget_c > 0 else "stockValue"
    total_basis = total_budget_c if total_budget_c > 0 else sum(float(r.get("stockValue") or 0) for r in rows)
    sorted_by_val = sorted(rows, key=lambda r: float(r.get(basis) or 0), reverse=True)
    abc_groups: dict[str, dict] = {
        "A": {"count": 0, "value": 0.0, "sharePct": 0.0, "codes": []},
        "B": {"count": 0, "value": 0.0, "sharePct": 0.0, "codes": []},
        "C": {"count": 0, "value": 0.0, "sharePct": 0.0, "codes": []},
    }
    cum = 0.0
    for idx, r in enumerate(sorted_by_val):
        val = float(r.get(basis) or 0)
        share_before = (cum / total_basis) if total_basis > 0 else 1.0
        cum += val
        if idx == 0 or share_before < 0.80:
            cls = "A"
        elif share_before < 0.95:
            cls = "B"
        else:
            cls = "C"
        r["abcClass"] = cls
        abc_groups[cls]["count"] += 1
        abc_groups[cls]["value"] += val
        abc_groups[cls]["codes"].append(r["code"])
    for cls in ("A", "B", "C"):
        abc_groups[cls]["sharePct"] = round((abc_groups[cls]["value"] / total_basis * 100.0) if total_basis > 0 else 0.0, 1)
        abc_groups[cls]["value"] = round(abc_groups[cls]["value"], 0)

    # 2. Phân loại nhóm rủi ro
    stockout_items = [r for r in rows if r.get("coverage") is not None and r["coverage"] < 2.0 and r.get("suggestedC", 0) > 0]
    expiry_items = [r for r in rows if (r.get("risk") or 0) > 0]
    near_expiry_only = [r for r in rows if (r.get("risk") or 0) == 0 and ((r.get("riskLow") or 0) > 0 or (r.get("alerts") or 0) > 0)]
    volatile_items = [r for r in rows if any(k in str(r.get("demandGroup") or "") for k in ("Biến động", "Gồ ghề", "Erratic", "Lumpy"))]
    surge_items = [r for r in rows if r.get("trendPct") is not None and r["trendPct"] >= 15.0]

    total_stock_val = float(budget_summary.get("totalStockValue") or 0)
    total_loss = sum(float(r.get("loss") or 0) for r in rows)
    loss_pct = round((total_loss / total_stock_val * 100.0) if total_stock_val > 0 else 0.0, 1)

    # 3. Điểm sức khỏe kho (0 - 100)
    expiry_penalty = min(45, round(loss_pct * 1.8 + (len(expiry_items) / total_items) * 20))
    stockout_penalty = min(35, round((len(stockout_items) / total_items) * 45))
    volatility_penalty = min(15, round((len(volatile_items) / total_items) * 15))
    health_score = max(10, min(100, 100 - expiry_penalty - stockout_penalty - volatility_penalty))
    if health_score >= 80:
        health_label = "Tốt · Kiểm soát ổn định"
    elif health_score >= 60:
        health_label = "Trung bình · Cần rà soát"
    else:
        health_label = "Rủi ro cao · Cần xử lý ngay"

    # 4. Nhận định định lượng chính
    saving_vs_a = float(budget_summary.get("savingVsA") or 0)
    budget_a = float(budget_summary.get("budgetA") or 0)
    budget_c = float(budget_summary.get("budgetC") or 0)
    saving_pct = round((saving_vs_a / budget_a * 100.0) if budget_a > 0 else 0.0, 1)

    insights = []
    if budget_a > 0:
        if saving_vs_a >= 0:
            insights.append(
                f"Phương án C (ML + FEFO) giúp tiết kiệm {saving_vs_a:,.0f} ₫ ({saving_pct:+.1f}%) so với đặt thủ công PA A, "
                f"nhờ cắt giảm phần nhập thừa ở các mã đang có tồn cận hạn."
            )
        else:
            insights.append(
                f"Phương án C cao hơn PA A {abs(saving_vs_a):,.0f} ₫ ({abs(saving_pct):.1f}%) do hệ thống chủ động bù tồn "
                f"cho các mã có xu hướng nhu cầu tăng hoặc độ phủ đang thấp."
            )
    if abc_groups["A"]["count"] > 0:
        basis_label = "ngân sách dự trù PA C" if basis == "budgetC" else "giá trị tồn kho"
        insights.append(
            f"Phân tích Pareto ABC: {abc_groups['A']['count']}/{total_items} mã nhóm A ({', '.join(abc_groups['A']['codes'][:4])}) "
            f"chiếm tới {abc_groups['A']['sharePct']:.1f}% tổng {basis_label} — nên ưu tiên rà soát định mức trước."
        )
    if expiry_items:
        insights.append(
            f"Rủi ro hết hạn: {len(expiry_items)} mã dự kiến tồn dư ngay ở kịch bản cơ sở với tổng giá trị nguy cơ {total_loss:,.0f} ₫ "
            f"({loss_pct:.1f}% tổng giá trị tồn kho)."
        )
    elif near_expiry_only:
        insights.append(
            f"Không có mã nào dự kiến hết hạn ở kịch bản cơ sở, nhưng có {len(near_expiry_only)} mã có lô cận hạn / nhạy cảm ở kịch bản nhu cầu thấp."
        )
    else:
        insights.append("Cấu trúc hạn dùng toàn kho đang an toàn — không phát sinh tồn dư hết hạn ở kịch bản cơ sở.")
    if stockout_items:
        codes_str = ", ".join(r["code"] for r in sorted(stockout_items, key=lambda x: x["coverage"])[:4])
        insights.append(
            f"Cảnh báo độ phủ thấp: {len(stockout_items)} mã ({codes_str}) có độ phủ dưới 2 tuần — cần ưu tiên phê duyệt đặt hàng sớm."
        )
    if surge_items:
        codes_str = ", ".join(f"{r['code']} (+{r['trendPct']:.0f}%)" for r in sorted(surge_items, key=lambda x: -x["trendPct"])[:3])
        insights.append(f"Xu hướng nhu cầu tăng đột biến 4 tuần gần nhất: {codes_str}.")

    # 5. Danh sách hành động ưu tiên
    actions = []
    for r in sorted(expiry_items, key=lambda x: -float(x.get("loss") or 0))[:3]:
        actions.append({
            "priority": "urgent",
            "category": "Hạn dùng FEFO",
            "code": r["code"],
            "name": r["name"],
            "route": "expiry",
            "impactValue": round(float(r.get("loss") or 0), 0),
            "title": f"Xử lý nguy cơ tồn dư {int(r['risk']):,} đv ({float(r['loss']):,.0f} ₫)",
            "detail": f"Ưu tiên xuất FEFO hoặc điều chuyển nội bộ giữa các khoa phòng; cân nhắc giữ lượng đặt PA C ({int(r['suggestedC']):,} đv).",
        })
    for r in sorted(stockout_items, key=lambda x: float(x.get("coverage") or 99))[:3]:
        actions.append({
            "priority": "urgent" if (r.get("coverage") or 0) < 1.0 else "warning",
            "category": "Nguy cơ thiếu hàng",
            "code": r["code"],
            "name": r["name"],
            "route": "orders",
            "impactValue": round(float(r.get("budgetC") or 0), 0),
            "title": f"Đặt hàng sớm — độ phủ chỉ còn {float(r['coverage']):.1f} tuần",
            "detail": f"Đề xuất nhập PA C: {int(r['suggestedC']):,} đv (dự trù {float(r['budgetC']):,.0f} ₫) để đảm bảo tỷ lệ đáp ứng.",
        })
    for r in sorted(surge_items, key=lambda x: -float(x.get("trendPct") or 0))[:2]:
        if any(a["code"] == r["code"] and a["route"] == "orders" for a in actions):
            continue
        actions.append({
            "priority": "info",
            "category": "Xu hướng tăng",
            "code": r["code"],
            "name": r["name"],
            "route": "forecast",
            "impactValue": round(float(r.get("budgetC") or 0), 0),
            "title": f"Nhu cầu tăng +{float(r['trendPct']):.1f}% trong 4 tuần gần nhất",
            "detail": f"Đối chiếu kịch bản Cao ({float(r['predictionHigh']):,.1f} đv/tuần) để tránh thiếu hụt nếu nhu cầu tiếp tục tăng.",
        })

    return {
        "healthScore": health_score,
        "healthLabel": health_label,
        "scoreBreakdown": {
            "expiryPenalty": expiry_penalty,
            "stockoutPenalty": stockout_penalty,
            "volatilityPenalty": volatility_penalty,
        },
        "abcBreakdown": {
            "basis": basis,
            "A": abc_groups["A"],
            "B": abc_groups["B"],
            "C": abc_groups["C"],
        },
        "riskSummary": {
            "stockoutCount": len(stockout_items),
            "expiryRiskCount": len(expiry_items),
            "nearExpiryOnlyCount": len(near_expiry_only),
            "volatileCount": len(volatile_items),
            "surgeCount": len(surge_items),
            "totalLoss": round(total_loss, 0),
            "lossPctOfStock": loss_pct,
        },
        "keyInsights": insights,
        "priorityActions": actions[:6],
    }

def _build_item_deep_analysis(
    *,
    code: str,
    demand: list[float | int],
    observed_weeks: int,
    profile: dict,
    scenarios: dict,
    settings: Settings,
    lots_rows: list[dict],
    quantities: dict[str, int],
    available: int,
    pending_total: int,
) -> dict:
    """Phân tích chuyên sâu theo từng mã vật tư: xu hướng, cân đối cung-cầu, cấu trúc hạn dùng và khuyến nghị."""
    trend = _demand_trend(demand, observed_weeks)
    mean_val = float(profile.get("mean") or 0)
    sd_val = float(profile.get("sd") or 0)
    cv = round(sd_val / mean_val, 2) if mean_val > 0 else 0.0
    if cv < 0.25:
        vol_level = "Ổn định"
    elif cv < 0.55:
        vol_level = "Dao động vừa"
    else:
        vol_level = "Biến động cao"

    prot_weeks = settings.lead + 1
    prot_low = round(sum(scenarios["low"][:prot_weeks]), 1)
    prot_base = round(sum(scenarios["base"][:prot_weeks]), 1)
    prot_high = round(sum(scenarios["high"][:prot_weeks]), 1)
    total_req = round(prot_base + settings.reserve, 1)
    total_supply = available + pending_total
    net_gap = round(total_req - total_supply, 1)
    base_next = float(scenarios["base"][0]) if scenarios["base"] else 0.0
    coverage = round(available / base_next, 1) if base_next > 0 else None

    if coverage is not None and coverage < settings.lead:
        stockout_risk = "Cao"
    elif coverage is not None and coverage < prot_weeks:
        stockout_risk = "Trung bình"
    else:
        stockout_risk = "Thấp"

    unit_cost = float(settings.cost or (lots_rows[0]["cost"] if lots_rows else 0))
    budget_a = round(quantities["A"] * unit_cost, 0)
    budget_b = round(quantities["B"] * unit_cost, 0)
    budget_c = round(quantities["C"] * unit_cost, 0)
    saving_vs_a = round(budget_a - budget_c, 0)
    diff_a = quantities["C"] - quantities["A"]
    diff_b = quantities["C"] - quantities["B"]

    if diff_a < 0:
        policy_note = (
            f"PA C giảm {abs(diff_a):,} đv so với PA A (tiết kiệm {saving_vs_a:,.0f} ₫)"
            + (f" và giảm {abs(diff_b):,} đv so với PA B do có ràng buộc hạn dùng FEFO." if diff_b < 0 else ".")
        )
    elif diff_a > 0:
        policy_note = (
            f"PA C tăng thêm {diff_a:,} đv so với PA A (+{abs(saving_vs_a):,.0f} ₫) để đảm bảo tỷ lệ đáp ứng "
            f"{settings.target:.0%} trong kỳ bảo vệ {prot_weeks} tuần"
            + (f" (bao gồm ràng buộc quy cách {settings.pack}" + (f", MOQ {settings.moq}" if settings.moq else "") + ").")
        )
    else:
        policy_note = f"PA C trùng khớp lượng đặt với PA A ({quantities['C']:,} đv, dự trù {budget_c:,.0f} ₫)."

    # Phân tích hạn dùng & FEFO
    near_qty = sum(int(r["quantity"]) for r in lots_rows if 0 < r["remaining"] <= NEAR_EXPIRY_DAYS)
    expired_qty = sum(int(r["quantity"]) for r in lots_rows if r["remaining"] <= 0)
    near_pct = round((near_qty / available * 100.0) if available > 0 else 0.0, 1)
    risk_base_qty = sum(int(r["risk"] or 0) for r in lots_rows)
    risk_base_val = round(sum(float(r["value"] or 0) for r in lots_rows), 0)
    risk_low_qty = sum(int(r["riskLow"] or 0) for r in lots_rows)
    risk_low_val = round(sum(int(r["riskLow"] or 0) * float(r["cost"] or 0) for r in lots_rows), 0)
    sens_delta = max(0, risk_low_qty - risk_base_qty)

    top_risk = max(
        (r for r in lots_rows if (r.get("risk") or 0) > 0 or (r.get("riskLow") or 0) > 0),
        key=lambda r: (r.get("risk") or 0, r.get("riskLow") or 0, -r["remaining"]),
        default=None,
    )
    if risk_base_qty > 0:
        expiry_summary = (
            f"Có {risk_base_qty:,} đv ({risk_base_val:,.0f} ₫) dự kiến hết hạn ngay ở kịch bản cơ sở"
            + (f", tăng thêm +{sens_delta:,} đv nếu nhu cầu giảm về kịch bản Thấp." if sens_delta > 0 else ".")
        )
    elif risk_low_qty > 0:
        expiry_summary = (
            f"Tiêu thụ hết ở kịch bản cơ sở, nhưng nhạy cảm với suy giảm nhu cầu: kịch bản Thấp có nguy cơ dư {risk_low_qty:,} đv ({risk_low_val:,.0f} ₫)."
        )
    elif near_qty > 0:
        expiry_summary = f"Có {near_qty:,} đv ({near_pct:.1f}% tồn) cận hạn ≤ {NEAR_EXPIRY_DAYS} ngày nhưng vẫn ước tính tiêu thụ hết theo FEFO."
    else:
        expiry_summary = "Cấu trúc hạn dùng an toàn ở cả 3 kịch bản nhu cầu (Thấp / Cơ sở / Cao)."

    # Khuyến nghị hành động cụ thể
    recs = []
    if expired_qty > 0:
        recs.append({
            "priority": "urgent",
            "title": f"Cách ly {expired_qty:,} đv đã quá hạn",
            "detail": "Tách riêng lô quá hạn khỏi tồn khả dụng và lập biên bản xử lý theo quy trình khoa Dược.",
        })
    if risk_base_qty > 0 and top_risk:
        recs.append({
            "priority": "urgent",
            "title": f"Ưu tiên xuất FEFO / điều chuyển lô {top_risk['code']}",
            "detail": f"Lô {top_risk['code']} còn {top_risk['remaining']} ngày, dự kiến dư {int(top_risk.get('risk') or 0):,} đv ({float(top_risk.get('value') or 0):,.0f} ₫). Hạn chế nhập thêm vượt quá PA C ({quantities['C']:,} đv).",
        })
    if stockout_risk in ("Cao", "Trung bình") and quantities["C"] > 0:
        recs.append({
            "priority": "urgent" if stockout_risk == "Cao" else "warning",
            "title": f"Phê duyệt đặt hàng sớm {quantities['C']:,} đv (PA C)",
            "detail": f"Độ phủ hiện tại {coverage:.1f} tuần (kỳ bảo vệ {prot_weeks} tuần), thiếu hụt ròng {max(0, net_gap):,.1f} đv. Dự trù kinh phí: {budget_c:,.0f} ₫.",
        })
    elif quantities["C"] == 0 and net_gap <= 0:
        recs.append({
            "priority": "info",
            "title": "Chưa cần đặt hàng kỳ này",
            "detail": f"Tổng nguồn cung ({total_supply:,} đv) đã vượt nhu cầu kỳ bảo vệ + dự phòng ({total_req:,.1f} đv) khoảng {abs(net_gap):,.1f} đv.",
        })
    if trend["direction"] == "increasing" and (trend["changePct"] or 0) >= 15.0:
        recs.append({
            "priority": "warning",
            "title": f"Theo dõi đà tăng nhu cầu (+{trend['changePct']:.1f}%)",
            "detail": f"Trung bình 4 tuần gần nhất ({trend['recent4wAvg']:,.1f} đv/tuần) cao hơn giai đoạn trước ({trend['prev12wAvg']:,.1f}). Cân nhắc đối chiếu kịch bản Cao ({prot_high:,.1f} đv/{prot_weeks} tuần).",
        })
    if not recs:
        recs.append({
            "priority": "info",
            "title": f"Duy trì kế hoạch theo PA C ({quantities['C']:,} đv)",
            "detail": "Tồn kho, độ phủ và hạn dùng đều ở trạng thái cân bằng; tiếp tục giám sát định kỳ theo tuần.",
        })

    return {
        "demandTrend": {
            **trend,
            "cv": cv,
            "volatilityLevel": vol_level,
            "demandGroup": profile.get("demandGroup"),
            "demandGroupNote": _demand_group_explanation(str(profile.get("demandGroup") or "")),
        },
        "supplyBalance": {
            "protectionWeeks": prot_weeks,
            "protectionDemandLow": prot_low,
            "protectionDemandBase": prot_base,
            "protectionDemandHigh": prot_high,
            "reserve": settings.reserve,
            "totalRequirement": total_req,
            "available": available,
            "pendingInbound": pending_total,
            "totalSupply": total_supply,
            "netGap": net_gap,
            "coverageWeeks": coverage,
            "stockoutRisk": stockout_risk,
            "budgetA": budget_a,
            "budgetB": budget_b,
            "budgetC": budget_c,
            "savingVsA": saving_vs_a,
            "diffQtyVsA": diff_a,
            "diffQtyVsB": diff_b,
            "policyComparisonNote": policy_note,
        },
        "expiryAnalysis": {
            "nearExpiryDays": NEAR_EXPIRY_DAYS,
            "nearExpiryQty": near_qty,
            "nearExpiryPct": near_pct,
            "expiredQty": expired_qty,
            "riskBaseQty": risk_base_qty,
            "riskBaseValue": risk_base_val,
            "riskLowQty": risk_low_qty,
            "riskLowValue": risk_low_val,
            "sensitivityDeltaQty": sens_delta,
            "topRiskLot": (
                {
                    "code": top_risk["code"],
                    "remaining": top_risk["remaining"],
                    "risk": top_risk.get("risk"),
                    "riskLow": top_risk.get("riskLow"),
                    "value": top_risk.get("value"),
                }
                if top_risk
                else None
            ),
            "summary": expiry_summary,
        },
        "recommendations": recs,
    }

def _overview_cache_key(identifier: str, configurations: dict[str, Settings], app_db: AppDatabase | None) -> str:
    db_path = str(app_db.path) if app_db is not None else ""
    cfg_dump = {k: v.model_dump(mode="json") for k, v in sorted(configurations.items())}
    raw = json.dumps([identifier, db_path, cfg_dump], sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()

def overview(identifier: str, configurations: dict[str, Settings], app_db: AppDatabase | None = None) -> dict:
    cache_key = _overview_cache_key(identifier, configurations, app_db)
    with _CACHE_LOCK:
        if cache_key in _OVERVIEW_CACHE:
            _OVERVIEW_CACHE.move_to_end(cache_key)
            _OVERVIEW_STATS["hits"] += 1
            return _OVERVIEW_CACHE[cache_key]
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
        trend = _demand_trend(values, lc["observedWeeks"])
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
            "trendPct": trend["changePct"],
            "trendDirection": trend["direction"],
            "pendingQty": sum(p.quantity for p in cfg.pending),
            "forecastMode": scenarios["forecastMode"],
            "forecastModeLabel": scenarios["forecastModeLabel"],
            "observedWeeks": lc["observedWeeks"],
            "isNew": lc["isNew"],
        })
    budget_summary = {
        "budgetA": budget_a,
        "budgetB": budget_b,
        "budgetC": budget_c,
        "savingVsA": budget_a - budget_c,
        "totalStockValue": total_stock_value,
    }
    executive_analysis = _build_executive_analysis(rows, budget_summary)
    result = {
        "end": weeks[-1],
        "start": weeks[-1] + WEEK,
        "weeks": len(weeks),
        "datasetName": meta.get("name"),
        "sourceKind": meta.get("sourceKind", "standard" if identifier == datasets.DEMO else "csv-2"),
        "qualityTable": meta.get("qualityTable"),
        "budgetSummary": budget_summary,
        "executiveAnalysis": executive_analysis,
        "items": rows,
    }
    with _CACHE_LOCK:
        _OVERVIEW_CACHE[cache_key] = result
        _OVERVIEW_CACHE.move_to_end(cache_key)
        while len(_OVERVIEW_CACHE) > _OVERVIEW_CACHE_MAX:
            _OVERVIEW_CACHE.popitem(last=False)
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

    deep_analysis = _build_item_deep_analysis(
        code=code,
        demand=demand,
        observed_weeks=lc["observedWeeks"],
        profile=profile,
        scenarios=scenarios,
        settings=settings,
        lots_rows=rows,
        quantities=quantities,
        available=available,
        pending_total=pending_total,
    )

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
        "deepAnalysis": deep_analysis,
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

def optimize_budget_allocation(
    identifier: str,
    budget_cap: float,
    configurations: dict[str, Settings],
    app_db: AppDatabase | None = None,
) -> dict:
    """Xếp hạng ưu tiên nhập hàng theo nguy cơ thiếu hàng sao cho tổng chi phí không vượt trần ngân sách."""
    if budget_cap <= 0:
        raise ValidationFailed("Trần ngân sách phải lớn hơn 0.")
    ov = overview(identifier, configurations, app_db=app_db)
    meta = datasets.get_metadata(identifier, app_db)
    saved_all = app_db.get_all_item_settings(identifier) if app_db is not None else {}
    _, _, all_lots, _ = datasets.get_dataset_with_lifecycle(identifier, app_db)

    candidates = []
    for row in ov["items"]:
        suggested = int(row.get("suggestedC") or 0)
        unit_cost = float(row.get("unitCost") or 0)
        if suggested <= 0 or unit_cost <= 0:
            continue
        code = row["code"]
        cfg = configurations.get(
            code,
            default_settings(all_lots[code], identifier, code, app_db, saved_all=saved_all, meta=meta),
        )
        cov = row.get("coverage")
        cov_val = float(cov) if cov is not None else 99.0
        # Điểm ưu tiên: độ phủ càng thấp (nguy cơ thiếu hàng càng cao) -> xếp trước
        urgency = 100.0 / (max(0.1, cov_val) + 0.5)
        trend_bonus = max(0.0, float(row.get("trendPct") or 0)) * 0.25
        priority_score = round(urgency + trend_bonus, 2)
        candidates.append({
            "code": code,
            "name": row["name"],
            "coverage": round(cov_val, 1) if cov is not None else None,
            "suggestedC": suggested,
            "unitCost": unit_cost,
            "pack": max(1, int(cfg.pack or 1)),
            "moq": max(0, int(cfg.moq or 0)),
            "requestedCost": round(suggested * unit_cost, 0),
            "priorityScore": priority_score,
        })

    candidates.sort(key=lambda c: (-c["priorityScore"], c["coverage"] if c["coverage"] is not None else 999.0, -c["requestedCost"]))

    remaining = float(budget_cap)
    allocated_total = 0.0
    requested_total = sum(c["requestedCost"] for c in candidates)
    fully_funded = partial = deferred = 0
    results = []

    for rank, item in enumerate(candidates, start=1):
        req_cost = item["requestedCost"]
        unit_cost = item["unitCost"]
        pack = item["pack"]
        moq = item["moq"]
        if remaining >= req_cost:
            alloc_qty = item["suggestedC"]
            alloc_cost = req_cost
            status = "Đủ đề xuất"
            reason = f"Ưu tiên #{rank} (độ phủ {item['coverage']} tuần) — cấp đủ 100% PA C."
            fully_funded += 1
        else:
            max_packs = int(remaining // (unit_cost * pack))
            alloc_qty = max_packs * pack
            if alloc_qty > 0 and alloc_qty >= moq:
                alloc_cost = round(alloc_qty * unit_cost, 0)
                status = "Cấp một phần"
                reason = f"Giới hạn trần ngân sách — cấp tối đa {alloc_qty:,}/{item['suggestedC']:,} đv (bội số {pack})."
                partial += 1
            else:
                alloc_qty = 0
                alloc_cost = 0.0
                status = "Tạm hoãn"
                reason = "Ngân sách còn lại không đủ mức đặt tối thiểu (quy cách / MOQ)."
                deferred += 1
        remaining = max(0.0, round(remaining - alloc_cost, 0))
        allocated_total = round(allocated_total + alloc_cost, 0)
        results.append({
            "priorityRank": rank,
            "code": item["code"],
            "name": item["name"],
            "coverage": item["coverage"],
            "priorityScore": item["priorityScore"],
            "suggestedC": item["suggestedC"],
            "allocatedQty": alloc_qty,
            "unitCost": unit_cost,
            "requestedCost": req_cost,
            "allocatedCost": alloc_cost,
            "status": status,
            "reason": reason,
        })

    utilization = round((allocated_total / budget_cap * 100.0) if budget_cap > 0 else 0.0, 1)
    return {
        "budgetCap": round(float(budget_cap), 0),
        "requestedTotal": round(requested_total, 0),
        "allocatedTotal": allocated_total,
        "remainingBudget": round(max(0.0, budget_cap - allocated_total), 0),
        "utilizationPct": utilization,
        "fullyFundedCount": fully_funded,
        "partialCount": partial,
        "deferredCount": deferred,
        "items": results,
    }
