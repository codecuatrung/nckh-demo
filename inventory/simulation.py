"""Mô phỏng tồn kho theo lô (FEFO) so sánh phương án A/B/C và phân tích độ nhạy (Hình 3)."""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from config import WEEK
from forecasting.models import forecast
from inventory.replenishment import purchase
from inventory.stock import Lot, advance


def simulate(history, weeks, periods, opening, lead, pack, reserve, shelf, target, cost, moq=0):
    result, _ = simulation_details(history, weeks, periods, opening, lead, pack, reserve, shelf, target, cost, moq=moq)
    return result


def simulation_details(history, weeks, periods, opening, lead, pack, reserve, shelf, target, cost,
                       moq=0, precomputed_predictions=None):
    result = []
    weekly = []
    start = len(history) - periods
    horizon = lead + shelf + 1
    if precomputed_predictions is not None and len(precomputed_predictions[0]) >= horizon:
        predictions = [p[:horizon] for p in precomputed_predictions]
    else:
        predictions = [forecast(history[:i], weeks[:i], horizon) for i in range(start, len(history))]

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
            quantity = purchase(
                policy, lots, pending, week, predicted,
                np.mean(history[i - 4:i]), lead, pack, reserve, shelf, target, cost, moq=moq,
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
    cached_preds = [forecast(history[:i], weeks[:i], max_horizon) for i in range(start, len(history))]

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
