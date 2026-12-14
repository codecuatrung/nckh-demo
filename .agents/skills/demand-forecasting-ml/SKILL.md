---
name: demand-forecasting-ml
description: >-
  Guide for demand forecasting, time-series feature engineering, 3-scenario prediction
  intervals, Syntetos-Boylan ADI/CV² classification, and rolling-origin evaluation.
  Use when designing, tuning, or analyzing forecasting models in forecasting/ and
  backend/application/planning.py.
---

# Phân tích & Mô hình Dự báo Nhu cầu Vật tư Tiêu hao

## Phạm vi mã nguồn

- `forecasting/`: lõi dự báo Random Forest, đối chứng (trung bình 4 tuần, san bằng mũ, Croston SBA), đặc trưng mùa vụ/lễ-Tết, kiểm định cuốn chiếu và Permutation Importance.
- `backend/application/planning.py`: tổng hợp 3 kịch bản (`low`, `base`, `high`), xu hướng 4 tuần vs 12 tuần (`_demand_trend`), và endpoint kiểm định (`evaluate`).

## Quy chuẩn phân tích & mô hình hóa

1. **Phân nhóm nhu cầu (Syntetos-Boylan):**
   - Tính `ADI` (khoảng cách trung bình giữa các tuần có nhu cầu dương) và `CV²` (hệ số biến thiên bình phương) trên tập trước kỳ kiểm định.
   - Phân 4 nhóm: `Ổn định (Smooth)`, `Gián đoạn (Intermittent)`, `Biến động (Erratic)`, `Gồ ghề (Lumpy)`; vật tư `< 52` tuần tách riêng nhóm `Vật tư mới (<52t)` dùng dự báo thích ứng.
2. **Dự báo 3 kịch bản (Thấp / Cơ sở / Cao):**
   - Tạo dải dự báo từ phân vị phần dư kiểm định ngoài mẫu (`residualQuantiles`), đảm bảo `low <= base <= high` và không âm.
   - Bổ sung đánh giá độ phủ kịch bản (`scenarioCoverage`) khi kiểm định.
3. **Kiểm định khoa học (Rolling-origin Backtest):**
   - Luôn huấn luyện trên cửa sổ mở rộng theo thời gian, tuyệt đối không rò rỉ dữ liệu tương lai.
   - Đánh giá đồng thời `MAE`, `WAPE`, `Bias`, khoảng tin cậy bootstrap khối 4 tuần cho chênh lệch MAE so với đối chứng, phân tích nhóm tuần lễ/Tết và Permutation Importance.
4. **Kiểm chứng sau khi chỉnh sửa:**
   - Chạy `python -m unittest tests/test_core.py tests/test_research_features.py -v` để đảm bảo chỉ số và cấu trúc đầu ra không bị phá vỡ.
