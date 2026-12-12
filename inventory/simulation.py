"""Mô phỏng tồn kho theo lô (FEFO) so sánh phương án A/B/C và phân tích độ nhạy (Hình 3)."""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from config import WEEK
from forecasting.models import DEFAULT_RF_PARAMS, _build_rf, features, forecast
from inventory.replenishment import purchase
from inventory.stock import Lot, advance


def _rolling_multi_step_forecasts(history, weeks, start: int, horizon: int) -> list[list[float]]:
    """Tiền tính ma trận đặc trưng 1 lần cho toàn bộ các điểm gốc mô phỏng (tăng tốc rõ rệt)."""
    n = len(history)
    if start >= n or horizon <= 0:
        return []
    feat_start = min(12, max(1, start - 4))
    if feat_start >= start:
        return [forecast(history[:i], weeks[:i], horizon) for i in range(start, n)]
    all_x = np.asarray([features(history[:i], weeks[i]) for i in range(feat_start, n)], dtype=float)
    all_y = np.asarray(history[feat_start:n], dtype=float)
    out: list[list[float]] = []
    for i in range(start, n):
        cut = i - feat_start
        model = _build_rf(DEFAULT_RF_PARAMS).fit(all_x[:cut], all_y[:cut])
        out.append(forecast(history[:i], weeks[:i], horizon, model=model))
    return out


def simulate(history, weeks, periods, opening, lead, pack, reserve, shelf, target, cost, moq=0):
    result, _ = simulation_details(history, weeks, periods, opening, lead, pack, reserve, shelf, target, cost, moq=moq)
    return result


def simulation_details(history, weeks, periods, opening, lead, pack, reserve, shelf, target, cost,
                       moq=0, precomputed_predictions=None):
    result = []
    weekly = []
    if periods <= 0 or len(history) <= periods:
        return [], []
    start = len(history) - periods
    horizon = lead + shelf + 1
    if precomputed_predictions is not None and len(precomputed_predictions) == periods and len(precomputed_predictions[0]) >= horizon:
        predictions = [p[:horizon] for p in precomputed_predictions]
    else:
        predictions = _rolling_multi_step_forecasts(history, weeks, start, horizon)

    total = sum(history[start:])
    for policy in "ABC":
        lots = [replace(lot) for lot in opening]
        pending = []
        expired_cost = short = stocked_out = ordered = expired_qty = ending_stock = 0
        for i, predicted in enumerate(predictions, start):
            week = weeks[i]
            arriving = [lot for arrival, lot in pending if arrival == week]
            received = sum(lot.quantity for lot in arriving)
            lots.extend(arriving)
            pending = [(arrival, lot) for arrival, lot in pending if arrival > week]
            recent_window = history[max(0, i - 4):i]
            recent_mean = float(np.mean(recent_window)) if recent_window else 0.0
            quantity = purchase(
                policy, lots, pending, week, predicted,
                recent_mean, lead, pack, reserve, shelf, target, cost, moq=moq,
            )
            if quantity:
                arrival = week + lead * WEEK
                pending.append((arrival, Lot(f"{policy}-{week}", quantity, arrival + shelf * WEEK, cost)))
            ordered += quantity
            lots, expired, unfilled = advance(lots, week, history[i])
            waste = sum(lot.quantity for lot in expired)
            waste_cost = sum(lot.quantity * lot.cost for lot in expired)
            on_hand = sum(lot.quantity for lot in lots)
            expired_cost += waste_cost
            expired_qty += waste
            stocked_out += bool(unfilled)
            short += unfilled
            ending_stock += on_hand
            weekly.append({
                "Phương án": policy, "Tuần": week, "Nhu cầu": history[i],
                "Đã cấp": history[i] - unfilled, "Thiếu": unfilled, "Nhập kho": received,
                "Đặt hàng": quantity, "Hết hạn": waste, "Giá trị hết hạn (₫)": waste_cost,
                "Tồn cuối tuần": on_hand, "Đang chờ nhập": sum(lot.quantity for _, lot in pending),
            })
        result.append({
            "Phương án": policy,
            "Đáp ứng (%)": round(100 * (1 - short / total), 2) if total else None,
            "Tuần thiếu": stocked_out,
            "Thiếu (đv)": short,
            "Hết hạn (đv)": expired_qty,
            "Giá trị hết hạn (₫)": expired_cost,
            "Đã đặt (đv)": ordered,
            "Tồn cuối tuần bình quân (đv)": round(ending_stock / periods, 1),
        })
    baseline = result[0]["Giá trị hết hạn (₫)"]
    for row in result:
        row["Giảm chi phí hết hạn so với A (₫)"] = baseline - row["Giá trị hết hạn (₫)"]
    return result, weekly


def sensitivity_analysis(history, weeks, periods, opening_qty, lead, pack, reserve, shelf, target, cost, moq=0) -> dict:
    """Phân tích độ nhạy theo mức dự phòng (Hình 3), thời gian giao hàng và hạn dùng lô mới (Mục 14.10)."""
    start = len(history) - periods
    max_lead = min(8, lead + 1)
    max_shelf = min(52, shelf + 4)
    max_horizon = max_lead + max_shelf + 1
    # Tính dự báo 1 lần duy nhất rồi tái sử dụng cho toàn bộ lưới độ nhạy (rất nhanh!)
    cached_preds = _rolling_multi_step_forecasts(history, weeks, start, max_horizon)

    def _run(l_val, r_val, s_val):
        opening = [Lot("OPEN", opening_qty, weeks[start] + s_val * WEEK, cost)]
        rows, _ = simulation_details(
            history, weeks, periods, opening, l_val, pack, r_val, s_val, target, cost,
            moq=moq, precomputed_predictions=cached_preds,
        )
        return {r["Phương án"]: r for r in rows}

    # 1. Quét theo mức tồn dự phòng (Hình 3)
    base_res = max(pack, reserve)
    reserve_grid = sorted({0, max(0, base_res // 2), reserve, base_res * 2, base_res * 3})
    reserve_sweep = []
    for r_val in reserve_grid:
        res = _run(lead, r_val, shelf)
        reserve_sweep.append({
            "reserve": r_val,
            "costA": res["A"]["Giá trị hết hạn (₫)"],
            "costB": res["B"]["Giá trị hết hạn (₫)"],
            "costC": res["C"]["Giá trị hết hạn (₫)"],
            "fillA": res["A"]["Đáp ứng (%)"],
            "fillB": res["B"]["Đáp ứng (%)"],
            "fillC": res["C"]["Đáp ứng (%)"],
        })

    # 2. Quét theo thời gian giao hàng
    lead_grid = sorted({max(1, lead - 1), lead, min(8, lead + 1)})
    lead_sweep = []
    for l_val in lead_grid:
        res = _run(l_val, reserve, shelf)
        lead_sweep.append({
            "lead": l_val,
            "costA": res["A"]["Giá trị hết hạn (₫)"],
            "costB": res["B"]["Giá trị hết hạn (₫)"],
            "costC": res["C"]["Giá trị hết hạn (₫)"],
            "fillC": res["C"]["Đáp ứng (%)"],
        })

    # 3. Quét theo hạn dùng lô mới
    shelf_grid = sorted({max(2, shelf - 4), shelf, min(52, shelf + 4)})
    shelf_sweep = []
    for s_val in shelf_grid:
        res = _run(lead, reserve, s_val)
        shelf_sweep.append({
            "shelf": s_val,
            "costA": res["A"]["Giá trị hết hạn (₫)"],
            "costB": res["B"]["Giá trị hết hạn (₫)"],
            "costC": res["C"]["Giá trị hết hạn (₫)"],
            "fillC": res["C"]["Đáp ứng (%)"],
        })

    return {
        "reserveSweep": reserve_sweep,
        "leadSweep": lead_sweep,
        "shelfSweep": shelf_sweep,
    }
