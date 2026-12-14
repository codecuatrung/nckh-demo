---
name: api-testing-qa
description: >-
  API testing, regression verification, and edge-case QA workflow for FastAPI
  endpoints (/api/v1/*), forecasting/FEFO calculations, and AI assistant responses.
  Use when adding endpoints, fixing bugs, or validating changes before release.
---

# Kiểm thử API & Đảm bảo Chất lượng (QA)

## Bộ kiểm thử hiện có (`tests/`)

- `tests/test_core.py`: lõi dự báo, cấp phát FEFO, mô phỏng A/B/C.
- `tests/test_api.py`: luồng API chính, đăng nhập, phân quyền, nạp bộ dữ liệu, rà soát nhập hàng.
- `tests/test_research_features.py`: kiểm định cuốn chiếu, độ nhạy, xuất Excel (Bảng 15.1–15.7) & PDF, thử nghiệm SUS.
- `tests/test_ai_chat.py`: trợ lý AI (chế độ Gemini + chế độ dự phòng nội bộ).
- `tests/test_security_and_observability.py`: bảo mật, rate limit, security headers, formula guard.

## Checklist khi viết hoặc cập nhật test

1. **Hợp đồng API (`/api/v1/*`):**
   - Kiểm tra đủ các trường JSON bắt buộc và đảm bảo tương thích ngược với frontend hiện tại.
   - Kiểm tra mã trạng thái: `200/201` cho luồng hợp lệ, `401` khi chưa đăng nhập, `403` khi thiếu quyền, `400/422` khi dữ liệu đầu vào sai (bội số `pack`, lý do điều chỉnh rỗng, số tuần kiểm định ngoài biên).
2. **Biên dữ liệu & Trường hợp đặc biệt (Edge Cases):**
   - Vật tư mới `< 52 tuần` (không được gây lỗi 500 ở tổng quan hay chi tiết, phải từ chối rõ ràng khi kiểm định/mô phỏng ML).
   - Kho trống, lô đã quá hạn, nhu cầu bằng 0 nhiều tuần liên tiếp, hoặc `budgetC = 0` (tránh chia cho 0 khi tính `%` hoặc Pareto ABC).
3. **Cách chạy kiểm thử:**
   - Chạy nhanh theo module vừa sửa: `python -m unittest tests/test_api.py tests/test_ai_chat.py -v`
   - Chạy toàn bộ trước khi chốt: `python -m unittest discover -s tests -v`
   - Kiểm tra cú pháp JS frontend: `node --check frontend/app.js` và các tệp `frontend/js/*.js` đã sửa.
