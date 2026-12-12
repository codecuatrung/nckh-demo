"""Phân tích điều hành kho nâng cao: Ma trận ABC-XYZ-FEFO, phát hiện bất thường, điểm sức khỏe kho & lịch dòng tiền 12 tuần."""

from __future__ import annotations

import numpy as np

from backend.application import datasets, planning
from backend.application.contracts import Settings
from backend.infrastructure.app_db import AppDatabase
from config import WEEK

_ABC_XYZ_STRATEGY: dict[str, str] = {
    "AX": "Giá trị cao & ổn định: đặt hàng định kỳ chặt theo Phương án C, giữ tồn thấp để tối ưu vốn.",
    "AY": "Giá trị cao & biến động mùa vụ: theo sát dự báo 3 kịch bản trước lễ/Tết, rà soát FEFO hằng tuần.",
    "AZ": "Giá trị cao & thất thường: đặt theo lô nhỏ đúng quy cách + kiểm soát hạn dùng nghiêm ngặt.",
    "BX": "Giá trị vừa & ổn định: tự động hóa gợi ý nhập theo ngưỡng điểm đặt hàng + FEFO.",
    "BY": "Giá trị vừa & biến động: duy trì dự phòng vừa phải, kiểm tra độ phủ tồn mỗi 2 tuần.",
    "BZ": "Giá trị vừa & thất thường: tránh ôm tồn dài hạn, ưu tiên nhà cung cấp giao nhanh.",
    "CX": "Giá trị thấp & ổn định: gom đơn theo quy cách/MOQ để giảm chi phí đặt hàng.",
    "CY": "Giá trị thấp & biến động: duy trì mức tồn dự phòng an toàn vừa đủ, kiểm tra cận hạn định kỳ.",
    "CZ": "Giá trị thấp & thất thường: chỉ nhập khi phát sinh kế hoạch thực tế để tránh tồn chết.",
}


def _detect_anomalies(weeks, demand: dict[str, list[int]], names: dict[str, str], lookback: int = 26) -> list[dict]:
    """Phát hiện tuần tiêu thụ tăng đột biến hoặc sụt giảm bất thường bằng Modified Z-Score (bền vững với outlier)."""
    anomalies: list[dict] = []
    n_weeks = len(weeks)
    if n_weeks < 8:
        return anomalies
    scan_start = max(0, n_weeks - lookback)

    for code, series in demand.items():
        arr = np.asarray(series, dtype=float)
        median = float(np.median(arr))
        mad = float(np.median(np.abs(arr - median)))
        std = float(np.std(arr))
        if mad > 0:
            scale = mad / 0.6745
        elif std > 0:
            scale = std
        else:
            continue

        for idx in range(scan_start, n_weeks):
            val = float(arr[idx])
            z = (val - median) / scale
            if abs(z) < 2.8:
                continue
            direction = "spike" if z > 0 else "drop"
            severity = "Cao" if abs(z) >= 4.0 else "Trung bình"
            anomalies.append({
                "code": code,
                "name": names.get(code, code),
                "week": weeks[idx].isoformat(),
                "actual": int(round(val)),
                "baselineMedian": round(median, 1),
                "zScore": round(float(z), 2),
                "direction": direction,
                "directionLabel": "Tăng đột biến" if direction == "spike" else "Sụt giảm bất thường",
                "severity": severity,
                "note": (
                    f"Tiêu thụ {int(round(val)):,} đv (trung vị {median:.1f} đv, lệch {z:+.1f}σ)."
                ),
            })

    anomalies.sort(key=lambda a: (-abs(a["zScore"]), a["week"]))
    return anomalies[:20]


def executive_analytics(
    identifier: str,
    configurations: dict[str, Settings],
    app_db: AppDatabase | None = None,
) -> dict:
    """Tổng hợp phân tích điều hành toàn kho (ABC-XYZ, bất thường, điểm sức khỏe 0–100, dòng tiền 12 tuần)."""
    ov = planning.overview(identifier, configurations, app_db=app_db)
    weeks, demand, lots, _ = datasets.get_dataset_with_lifecycle(identifier, app_db)
    items = ov["items"]
    budget = ov["budgetSummary"]
    names = {it["code"]: it["name"] for it in items}

    # 1. Phân loại ABC-XYZ-FEFO
    enriched = []
    total_annual_val = 0.0
    for it in items:
        code = it["code"]
        series = np.asarray(demand.get(code, []), dtype=float)
        mean_w = float(np.mean(series)) if len(series) else 0.0
        sd_w = float(np.std(series, ddof=1)) if len(series) > 1 else 0.0
        cv = (sd_w / mean_w) if mean_w > 0 else 9.99
        annual_qty = mean_w * 52.0
        annual_val = annual_qty * float(it.get("unitCost") or 0.0)
        total_annual_val += annual_val
        xyz = "X" if cv < 0.5 else ("Y" if cv < 1.0 else "Z")
        enriched.append({
            "item": it,
            "annualValue": annual_val,
            "cv": round(cv, 3) if mean_w > 0 else None,
            "xyz": xyz,
        })

    enriched.sort(key=lambda e: -e["annualValue"])
    cumulative = 0.0
    abc_xyz_rows = []
    matrix_counts: dict[str, int] = {k: 0 for k in _ABC_XYZ_STRATEGY}

    for entry in enriched:
        it = entry["item"]
        share = (entry["annualValue"] / total_annual_val) if total_annual_val > 0 else (1.0 / max(1, len(enriched)))
        prev_cum = cumulative
        cumulative += share
        if prev_cum < 0.80:
            abc = "A"
        elif prev_cum < 0.95:
            abc = "B"
        else:
            abc = "C"
        cell = f"{abc}{entry['xyz']}"
        matrix_counts[cell] = matrix_counts.get(cell, 0) + 1
        abc_xyz_rows.append({
            "code": it["code"],
            "name": it["name"],
            "abc": abc,
            "xyz": entry["xyz"],
            "segment": cell,
            "annualValue": round(entry["annualValue"], 0),
            "valueSharePct": round(share * 100.0, 1),
            "cumulativePct": round(min(100.0, cumulative * 100.0), 1),
            "cv": entry["cv"],
            "stockValue": round(float(it.get("stockValue") or 0.0), 0),
            "riskLoss": round(float(it.get("loss") or 0.0), 0),
            "suggestedC": it["suggestedC"],
            "strategy": _ABC_XYZ_STRATEGY[cell],
        })

    # 2. Phát hiện bất thường nhu cầu
    anomalies = _detect_anomalies(weeks, demand, names)

    # 3. Điểm Sức khỏe Kho Tổng hợp (0–100)
    total_stock_val = float(budget.get("totalStockValue") or 0.0)
    total_loss = sum(float(it.get("loss") or 0.0) for it in items)
    risk_ratio = (total_loss / total_stock_val) if total_stock_val > 0 else 0.0
    expiry_score = max(0.0, round(35.0 * (1.0 - min(1.0, risk_ratio * 2.5)), 1))

    cov_scores = []
    low_cov_items = []
    for it in items:
        cov = it.get("coverage")
        if cov is None:
            cov_scores.append(0.75)
        elif cov < 2.0:
            cov_scores.append(max(0.0, cov / 2.0))
            low_cov_items.append(it)
        elif cov <= 16.0:
            cov_scores.append(1.0)
        else:
            cov_scores.append(max(0.4, 1.0 - (cov - 16.0) / 40.0))
    coverage_score = round(30.0 * (float(np.mean(cov_scores)) if cov_scores else 1.0), 1)

    budget_a = float(budget.get("budgetA") or 0.0)
    budget_c = float(budget.get("budgetC") or 0.0)
    if budget_a > 0:
        eff_ratio = max(0.0, min(1.0, (budget_a - budget_c) / budget_a))
        budget_score = round(12.0 + 8.0 * eff_ratio, 1)
    else:
        budget_score = 18.0

    full_hist_ratio = (
        sum(1 for it in items if int(it.get("observedWeeks") or 0) >= 52) / max(1, len(items))
    )
    data_score = round(15.0 * full_hist_ratio, 1)

    total_score = round(min(100.0, expiry_score + coverage_score + budget_score + data_score), 1)
    if total_score >= 85:
        grade, badge_variant = "Xuất sắc", "success"
    elif total_score >= 70:
        grade, badge_variant = "Tốt", "primary"
    elif total_score >= 55:
        grade, badge_variant = "Cần chú ý", "warning"
    else:
        grade, badge_variant = "Cảnh báo cao", "danger"

    priority_actions = []
    for it in sorted(items, key=lambda x: -float(x.get("loss") or 0.0)):
        if float(it.get("loss") or 0.0) > 0:
            priority_actions.append({
                "priority": "Cao",
                "type": "expiry",
                "code": it["code"],
                "title": f"Xử lý FEFO nguy cơ hết hạn {it['code']} ({it['name']})",
                "detail": f"Dự kiến tồn dư {it['risk']:,} đv (~{round(it['loss']):,} ₫) theo kịch bản cơ sở.",
            })
    for it in sorted(low_cov_items, key=lambda x: x.get("coverage") or 0.0):
        priority_actions.append({
            "priority": "Cao",
            "type": "stockout",
            "code": it["code"],
            "title": f"Ưu tiên đặt hàng bổ sung {it['code']} ({it['name']})",
            "detail": f"Độ phủ tồn chỉ còn {it['coverage']:.1f} tuần; Phương án C gợi ý nhập {it['suggestedC']:,} đv.",
        })
    for an in anomalies[:3]:
        priority_actions.append({
            "priority": "Trung bình",
            "type": "anomaly",
            "code": an["code"],
            "title": f"Rà soát {an['directionLabel'].lower()} {an['code']} (tuần {an['week']})",
            "detail": an["note"],
        })

    # 4. Lịch dòng tiền & giá trị lô đến hạn 12 tuần tới
    start_week = ov["start"]
    cashflow = []
    for offset in range(12):
        w_start = start_week + offset * WEEK
        w_end = w_start + WEEK
        exp_lots = 0
        exp_val = 0.0
        for code, stock in lots.items():
            for lot in stock:
                if lot.quantity > 0 and w_start <= lot.expiry < w_end:
                    exp_lots += 1
                    exp_val += lot.quantity * lot.cost
        est_dem_val = sum(float(it.get("prediction") or 0.0) * float(it.get("unitCost") or 0.0) for it in items)
        cashflow.append({
            "week": w_start.isoformat(),
            "expiringLots": exp_lots,
            "expiringValue": round(exp_val, 0),
            "projectedConsumptionValue": round(est_dem_val, 0),
        })

    return {
        "dataset": identifier,
        "planningWeek": start_week.isoformat(),
        "healthScore": {
            "total": total_score,
            "grade": grade,
            "variant": badge_variant,
            "breakdown": {
                "expirySafety": {"score": expiry_score, "max": 35, "label": "An toàn hạn dùng"},
                "coverageBalance": {"score": coverage_score, "max": 30, "label": "Cân bằng độ phủ tồn"},
                "budgetEfficiency": {"score": budget_score, "max": 20, "label": "Hiệu quả dự trù (C vs A)"},
                "dataReadiness": {"score": data_score, "max": 15, "label": "Độ sẵn sàng dữ liệu ML"},
            },
        },
        "abcXyz": {
            "items": abc_xyz_rows,
            "matrixCounts": matrix_counts,
            "totalAnnualValue": round(total_annual_val, 0),
        },
        "anomalies": anomalies,
        "priorityActions": priority_actions[:8],
        "cashflow12Weeks": cashflow,
    }
