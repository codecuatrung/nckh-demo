"""Mô hình dự báo nhu cầu tuần: 4 đối chứng kinh điển + Random Forest, tuning cuốn chiếu, 3 kịch bản & permutation importance."""

from __future__ import annotations

from math import cos, pi, sin

import numpy as np
from sklearn.ensemble import RandomForestRegressor
from sklearn.inspection import permutation_importance

from config import WEEK
from forecasting.holidays import week_calendar_info

MODELS = (
    "Ngây thơ (tuần trước)",
    "Trung bình 4 tuần",
    "San bằng mũ",
    "Croston SBA",
    "Random Forest",
)

FEATURE_NAMES = (
    "Độ trễ 1 tuần (t-1)",
    "Độ trễ 2 tuần (t-2)",
    "Độ trễ 3 tuần (t-3)",
    "Độ trễ 4 tuần (t-4)",
    "Trung bình trượt 4 tuần",
    "Trung bình trượt 8 tuần",
    "Trung bình trượt 12 tuần",
    "Tỷ lệ tuần bằng 0 (12 tuần)",
    "Sin tuần trong năm",
    "Cos tuần trong năm",
    "Tháng trong năm",
    "Số ngày làm việc",
    "Tuần có lễ/Tết",
)

DEFAULT_RF_PARAMS = {
    "n_estimators": 200,
    "max_depth": None,
    "min_samples_leaf": 3,
    "max_features": 1.0,
}

# Lưới siêu tham số đúng Mục 14.9 của đề cương
TUNING_GRID = [
    {"n_estimators": n, "max_depth": d, "min_samples_leaf": leaf, "max_features": mf}
    for n in (200, 500)
    for d in (None, 5, 10)
    for leaf in (1, 3, 5)
    for mf in (0.5, 1.0)
]


def _lag(history, k: int) -> float:
    return float(history[-k]) if len(history) >= k else float(history[0])


def features(history, week) -> list[float]:
    w4 = history[-4:]
    w8 = history[-8:]
    w12 = history[-12:]
    zero_ratio = sum(1 for v in w12 if v == 0) / len(w12)
    iso_week = week.isocalendar().week
    working_days, is_holiday_week = week_calendar_info(week)
    return [
        _lag(history, 1),
        _lag(history, 2),
        _lag(history, 3),
        _lag(history, 4),
        float(np.mean(w4)),
        float(np.mean(w8)),
        float(np.mean(w12)),
        float(zero_ratio),
        sin(2 * pi * iso_week / 52),
        cos(2 * pi * iso_week / 52),
        float(week.month),
        float(working_days),
        float(is_holiday_week),
    ]


def _training_matrix(history, weeks):
    start = min(12, max(1, len(history) - 4))
    x = [features(history[:i], weeks[i]) for i in range(start, len(history))]
    y = list(history[start:])
    return x, y


def _build_rf(cfg: dict) -> RandomForestRegressor:
    return RandomForestRegressor(
        n_estimators=cfg["n_estimators"],
        max_depth=cfg["max_depth"],
        min_samples_leaf=cfg["min_samples_leaf"],
        max_features=cfg["max_features"],
        random_state=42,
        n_jobs=1,
    )


def fit(history, weeks, params: dict | None = None):
    cfg = {**DEFAULT_RF_PARAMS, **(params or {})}
    x, y = _training_matrix(history, weeks)
    return _build_rf(cfg).fit(x, y)


def forecast(history, weeks, horizon, model=None, params: dict | None = None) -> list[float]:
    model = fit(history, weeks, params=params) if model is None else model
    values = list(history)
    for step in range(1, horizon + 1):
        feat = features(values, weeks[-1] + step * WEEK)
        values.append(max(0.0, float(model.predict([feat])[0])))
    return values[-horizon:]


def baselines(history) -> list[float]:
    naive = float(history[-1])
    ma4 = float(np.mean(history[-4:]))
    level = float(history[0])
    size = interval = None
    gap = 1
    for value in history:
        level = 0.3 * value + 0.7 * level
        if value > 0:
            size = float(value) if size is None else 0.2 * value + 0.8 * size
            interval = float(gap) if interval is None else 0.2 * gap + 0.8 * interval
            gap = 1
        else:
            gap += 1
    croston = 0.9 * size / interval if interval else 0.0
    return [naive, ma4, level, croston]


def residual_quantiles(history, weeks, params: dict | None = None) -> tuple[float, float]:
    """Ước lượng phân vị sai số thực nghiệm (q10, q90) trên các điểm gốc cuốn chiếu trong tập huấn luyện."""
    n = len(history)
    val_weeks = min(16, max(6, n // 4))
    start = max(16, n - val_weeks)
    if start >= n:
        return 0.0, 0.0
    # Tiền tính toán toàn bộ ma trận đặc trưng 1 lần duy nhất thay vì lặp lại O(n²)
    feat_start = min(12, max(1, start - 4))
    all_x = np.asarray([features(history[:i], weeks[i]) for i in range(feat_start, n)], dtype=float)
    all_y = np.asarray(history[feat_start:n], dtype=float)
    est_params = {**DEFAULT_RF_PARAMS, **(params or {"n_estimators": 80})}
    residuals = []
    for i in range(start, n):
        cut = i - feat_start
        if cut <= 0:
            continue
        model = _build_rf(est_params).fit(all_x[:cut], all_y[:cut])
        pred = max(0.0, float(model.predict(all_x[cut : cut + 1])[0]))
        residuals.append(float(history[i]) - pred)
    if not residuals:
        return 0.0, 0.0
    q_low, q_high = np.quantile(residuals, [0.10, 0.90])
    return float(min(0.0, q_low)), float(max(0.0, q_high))


def forecast_scenarios(history, weeks, horizon, params: dict | None = None) -> dict:
    """Dự báo điểm (cơ sở) cùng kịch bản thấp/cao từ phân vị sai số lịch sử (không phải xác suất hiệu chỉnh)."""
    base = forecast(history, weeks, horizon, params=params)
    q_low, q_high = residual_quantiles(history, weeks, params=params)
    low = [max(0.0, v + q_low) for v in base]
    high = [max(v, v + q_high) for v in base]
    return {
        "base": base,
        "low": low,
        "high": high,
        "residualQuantiles": {"q10": round(q_low, 3), "q90": round(q_high, 3)},
        "forecastMode": "random-forest",
        "forecastModeLabel": "Random Forest (đủ ≥ 52 tuần)",
    }


def forecast_scenarios_adaptive(
    history,
    weeks,
    horizon,
    *,
    observed_weeks: int | None = None,
    initial_demand: float | None = None,
    params: dict | None = None,
) -> dict:
    """Dự báo thích ứng 3 giai đoạn cho vật tư mới (Cold-start 0–3w · Tích lũy 4–51w · Random Forest ≥ 52w)."""
    obs = len(history) if observed_weeks is None else int(observed_weeks)
    if obs >= 52 and len(history) >= 52:
        return forecast_scenarios(history, weeks, horizon, params=params)

    active = list(history[-obs:]) if obs > 0 else []
    if obs < 4:
        positive_mean = float(np.mean(active)) if active and sum(active) > 0 else None
        est = positive_mean if positive_mean is not None else max(0.0, float(initial_demand or 10.0))
        base = [round(est, 2)] * horizon
        low = [round(max(0.0, est * 0.75), 2)] * horizon
        high = [round(est * 1.25, 2)] * horizon
        return {
            "base": base,
            "low": low,
            "high": high,
            "residualQuantiles": {"q10": round(-est * 0.25, 3), "q90": round(est * 0.25, 3)},
            "forecastMode": "cold-start",
            "forecastModeLabel": f"Vật tư mới · Khởi tạo ({obs} tuần thực tế, dùng ước lượng ban đầu)",
        }

    # Giai đoạn 2: 4–51 tuần — dùng San bằng mũ đơn + trung bình trượt 4 tuần (không ép chạy RF)
    level = float(active[0])
    residuals = []
    for i in range(1, len(active)):
        residuals.append(float(active[i]) - level)
        level = 0.3 * float(active[i]) + 0.7 * level
    ma4 = float(np.mean(active[-4:]))
    est = 0.5 * level + 0.5 * ma4
    q_low, q_high = (
        (float(min(0.0, np.quantile(residuals, 0.10))), float(max(0.0, np.quantile(residuals, 0.90))))
        if len(residuals) >= 3
        else (-est * 0.2, est * 0.2)
    )
    return {
        "base": [round(max(0.0, est), 2)] * horizon,
        "low": [round(max(0.0, est + q_low), 2)] * horizon,
        "high": [round(max(est, est + q_high), 2)] * horizon,
        "residualQuantiles": {"q10": round(q_low, 3), "q90": round(q_high, 3)},
        "forecastMode": "accumulating",
        "forecastModeLabel": f"Đang tích lũy ({obs}/52 tuần · San bằng mũ & TB 4 tuần)",
    }


def tune_hyperparameters(history, weeks, *, validation_origins: int = 8) -> dict:
    """Chọn siêu tham số Random Forest theo MAE cuốn chiếu hoàn toàn trong tập huấn luyện (Mục 14.9)."""
    n = len(history)
    origins = min(validation_origins, max(4, n - 18))
    start = n - origins
    if start < 14:
        return {"bestParams": dict(DEFAULT_RF_PARAMS), "validationMae": None, "origins": 0, "candidates": 0}

    # Tiền tính toán ma trận đặc trưng 1 lần cho toàn bộ 36 ứng viên siêu tham số
    feat_start = min(12, max(1, start - 4))
    all_x = np.asarray([features(history[:i], weeks[i]) for i in range(feat_start, n)], dtype=float)
    all_y = np.asarray(history[feat_start:n], dtype=float)
    best_params = dict(DEFAULT_RF_PARAMS)
    best_mae = float("inf")
    for candidate in TUNING_GRID:
        cfg = {**DEFAULT_RF_PARAMS, **candidate}
        errors = []
        for i in range(start, n):
            cut = i - feat_start
            if cut <= 0:
                continue
            model = _build_rf(cfg).fit(all_x[:cut], all_y[:cut])
            pred = max(0.0, float(model.predict(all_x[cut : cut + 1])[0]))
            errors.append(abs(pred - history[i]))
        mae = float(np.mean(errors))
        if mae < best_mae:
            best_mae = mae
            best_params = dict(candidate)

    return {
        "bestParams": best_params,
        "validationMae": round(best_mae, 4),
        "origins": origins,
        "candidates": len(TUNING_GRID),
    }


def compute_permutation_importance(history, weeks, periods: int, params: dict | None = None) -> list[dict]:
    """Tính mức quan trọng biến theo hoán vị trên giai đoạn kiểm tra (Mục 14.10 — chỉ mô tả hành vi mô hình)."""
    split = len(history) - periods
    if split < 16 or periods < 3:
        return []
    model = fit(history[:split], weeks[:split], params=params)
    x_test = np.array([features(history[:i], weeks[i]) for i in range(split, len(history))])
    y_test = np.array(history[split:], dtype=float)
    result = permutation_importance(
        model, x_test, y_test, scoring="neg_mean_absolute_error", n_repeats=15, random_state=42
    )
    items = [
        {
            "feature": name,
            "importance": round(float(mean), 4),
            "std": round(float(std), 4),
        }
        for name, mean, std in zip(FEATURE_NAMES, result.importances_mean, result.importances_std)
    ]
    items.sort(key=lambda row: row["importance"], reverse=True)
    return items
