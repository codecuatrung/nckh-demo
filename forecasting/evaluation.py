"""Kiểm định cuốn chiếu ngoài mẫu, phân nhóm Syntetos–Boylan, phân tích tuần lễ/Tết và bootstrap MAE."""

from __future__ import annotations

from math import ceil

import numpy as np

from forecasting.holidays import week_calendar_info
from forecasting.models import (
    DEFAULT_RF_PARAMS,
    MODELS,
    _build_rf,
    baselines,
    features,
    forecast,
    residual_quantiles,
)


def classify_demand_profile(series) -> dict:
    """Phân loại nhu cầu theo Syntetos–Boylan (ADI & CV²) và thống kê mô tả cho Bảng 15.1."""
    raw = np.asarray(series, dtype=float)
    arr = np.where(np.isfinite(raw) & (raw >= 0.0), raw, 0.0)
    positive = arr[arr > 0]
    n = len(arr)
    zero_weeks = int(np.sum(arr == 0))
    adi = float(n / len(positive)) if len(positive) else None
    mean_pos = float(np.mean(positive)) if len(positive) else 0.0
    cv2 = float(np.var(positive) / (mean_pos ** 2)) if len(positive) and mean_pos > 0 else None

    if adi is None or cv2 is None:
        group = "Không có nhu cầu"
    elif adi < 1.32 and cv2 < 0.49:
        group = "Nhu cầu đều"
    elif adi < 1.32 and cv2 >= 0.49:
        group = "Biến động"
    elif adi >= 1.32 and cv2 < 0.49:
        group = "Gián đoạn"
    else:
        group = "Thất thường"

    q25, q50, q75 = np.quantile(arr, [0.25, 0.5, 0.75]) if n else (0.0, 0.0, 0.0)
    return {
        "weeks": n,
        "zeroWeeks": zero_weeks,
        "mean": round(float(np.mean(arr)), 2) if n else 0.0,
        "sd": round(float(np.std(arr, ddof=1)), 2) if n > 1 else 0.0,
        "median": round(float(q50), 2),
        "iqr": round(float(q75 - q25), 2),
        "averageDemandInterval": round(adi, 3) if adi is not None else None,
        "positiveDemandCvSquared": round(cv2, 3) if cv2 is not None else None,
        "demandGroup": group,
    }


def backtest(history, weeks, periods, *, params: dict | None = None, include_scenarios: bool = False):
    n = len(history)
    if periods <= 0 or n <= periods:
        return []
    rows = []
    split = n - periods
    q_low = q_high = 0.0
    if include_scenarios:
        q_low, q_high = residual_quantiles(history[:split], weeks[:split], params=params)

    # Tiền tính toán toàn bộ ma trận đặc trưng 1 lần duy nhất thay vì tính lại theo từng tuần kiểm tra
    feat_start = min(12, max(1, split - 4))
    all_x = np.asarray([features(history[:i], weeks[i]) for i in range(feat_start, n)], dtype=float)
    all_y = np.asarray(history[feat_start:n], dtype=float)
    cfg = {**DEFAULT_RF_PARAMS, **(params or {})}

    for i in range(split, n):
        train = history[:i]
        cut = i - feat_start
        if cut > 0:
            model = _build_rf(cfg).fit(all_x[:cut], all_y[:cut])
            rf_pred = max(0.0, float(model.predict(all_x[cut : cut + 1])[0]))
        else:
            rf_pred = forecast(train, weeks[:i], 1, params=params)[0]
        predicted = baselines(train) + [rf_pred]
        row = {"Tuần": weeks[i], "Thực tế": history[i], **dict(zip(MODELS, predicted))}
        if include_scenarios:
            row["Kịch bản thấp"] = round(max(0.0, rf_pred + q_low), 2)
            row["Kịch bản cao"] = round(max(rf_pred, rf_pred + q_high), 2)
        rows.append(row)
    return rows


def metrics(rows):
    if not rows:
        return [
            {"Mô hình": model, "MAE": 0.0, "WAPE (%)": None, "Bias": 0.0, "RMSE": 0.0}
            for model in MODELS
        ]
    actual = np.array([row["Thực tế"] for row in rows], dtype=float)
    total_actual = float(np.sum(actual))
    return [
        {
            "Mô hình": model,
            "MAE": float(np.mean(np.abs(error))),
            "WAPE (%)": float(100 * np.sum(np.abs(error)) / total_actual) if total_actual > 0 else None,
            "Bias": float(np.mean(error)),
            "RMSE": float(np.sqrt(np.mean(error ** 2))),
        }
        for model in MODELS
        for error in [np.array([row[model] for row in rows], dtype=float) - actual]
    ]


def scenario_coverage(rows) -> float | None:
    if not rows or "Kịch bản thấp" not in rows[0]:
        return None
    inside = sum(1 for r in rows if r["Kịch bản thấp"] <= r["Thực tế"] <= r["Kịch bản cao"])
    return round(100.0 * inside / len(rows), 1)


def subgroup_metrics(rows, baseline_model: str) -> list[dict]:
    """Tách hiệu năng WAPE giữa tuần thường và tuần lễ/Tết (Bảng 15.4, cảnh báo chênh lệch > 10 điểm %)."""
    regular = []
    holiday = []
    for r in rows:
        _, is_hol = week_calendar_info(r["Tuần"])
        (holiday if is_hol else regular).append(r)

    def _wape(subset, model):
        if not subset:
            return None
        actual = sum(r["Thực tế"] for r in subset)
        if not actual:
            return None
        err = sum(abs(r[model] - r["Thực tế"]) for r in subset)
        return round(100.0 * err / actual, 2)

    out = []
    wape_reg_rf = _wape(regular, "Random Forest")
    wape_hol_rf = _wape(holiday, "Random Forest")
    diff_rf = abs(wape_hol_rf - wape_reg_rf) if (wape_reg_rf is not None and wape_hol_rf is not None) else None

    for label, subset in (("Tuần thường", regular), ("Tuần lễ, Tết", holiday)):
        rf_w = _wape(subset, "Random Forest")
        base_w = _wape(subset, baseline_model)
        note = "Chưa có tuần thuộc nhóm trong kỳ kiểm tra"
        if subset:
            if label == "Tuần lễ, Tết" and diff_rf is not None and diff_rf > 10.0:
                note = f"Chênh lệch WAPE {diff_rf:.1f} điểm % (>10 điểm %, đáng kể)"
            elif rf_w is not None and base_w is not None:
                note = "RF tốt hơn đối chứng" if rf_w < base_w else "Đối chứng ngang hoặc tốt hơn RF"
            else:
                note = "Tổng nhu cầu nhóm bằng 0"
        out.append({
            "Nhóm giai đoạn": label,
            "Số tuần": len(subset),
            "WAPE RF (%)": rf_w,
            f"WAPE {baseline_model} (%)": base_w,
            "Nhận xét": note,
        })
    return out


def bootstrap_mae_difference(rows, baseline=None):
    if not rows:
        return baseline or MODELS[1], 0.0, 0.0, 0.0
    observed = np.array([row["Thực tế"] for row in rows], dtype=float)
    best = baseline
    if best is None:
        best = min(metrics(rows)[:-1], key=lambda row: row["MAE"])["Mô hình"]
    difference = np.abs(np.array([row["Random Forest"] for row in rows], dtype=float) - observed) - (
        np.abs(np.array([row[best] for row in rows], dtype=float) - observed)
    )
    n = len(difference)
    if n == 0:
        return best, 0.0, 0.0, 0.0
    rng = np.random.default_rng(42)
    block = min(4, n)
    blocks = np.array([difference[i : i + block] for i in range(n - block + 1)], dtype=float)
    count = ceil(n / block)
    # Vector hóa toàn bộ 2000 lần rút mẫu khối thay vì vòng lặp Python
    indices = rng.integers(0, len(blocks), size=(2000, count))
    sampled = blocks[indices].reshape(2000, count * block)[:, :n]
    samples = sampled.mean(axis=1)
    low, high = np.quantile(samples, [0.025, 0.975])
    return best, float(difference.mean()), float(low), float(high)
