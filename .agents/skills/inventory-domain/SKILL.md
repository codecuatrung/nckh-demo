---
name: inventory-domain
description: >-
  Domain rules, architecture, and analysis conventions for the Medical Consumables
  Demand Forecasting & Budgeting System. Use when modifying forecasting, FEFO expiry
  alerts, A/B/C ordering policies, executive/item deep analysis, or AI assistant logic.
---

# Nghiệp vụ & Kiến trúc Hệ thống Dự trù Vật tư Tiêu hao

## Kiến trúc phân tầng

- `backend/web/`: FastAPI routers (`/api/v1/*`, `/health/live`, `/health/ready`), middleware `request-id`, lỗi chuẩn RFC 9457.
- `backend/application/`: Nghiệp vụ cốt lõi — `planning.py` (overview, item_detail, `executiveAnalysis`, `deepAnalysis`), `analytics.py`, `ai_assistant.py`, `datasets.py`, `usability.py`, `users.py`, `permissions.py`.
- `backend/infrastructure/`: SQLite (`app_db.py`, migration qua `PRAGMA user_version`), SQL Server tùy chọn (`sqlserver.py`), bảo mật PBKDF2-SHA256 + JWT HS256.
- `forecasting/`, `inventory/`, `data_pipeline/`: Lõi dự báo Random Forest 3 kịch bản, cấp phát FEFO, mô phỏng A/B/C, nạp CSV/Excel 5 bảng.
- `frontend/`: SPA Bootstrap 5.3 + Bootstrap Icons nội bộ (`index.html`, `style.css`, `app.js`, `js/page-*.js`).

## Quy ước nghiệp vụ bắt buộc

1. **Ba phương án nhập hàng:**
   - **A:** Trung bình 4 tuần thủ công.
   - **B:** Dự báo Random Forest chưa xét hạn dùng.
   - **C (Khuyến nghị):** Dự báo Random Forest kết hợp cấp phát FEFO, chọn mức đặt nhỏ nhất hợp quy cách (`pack`) & `MOQ` đạt mục tiêu đáp ứng (`target`) đồng thời giảm tồn dư hết hạn.
2. **Phân tích chuyên sâu (`planning.py` & `ai_assistant.py`):**
   - `overview()` luôn trả kèm `executiveAnalysis` (Điểm sức khỏe kho 0–100, Pareto ABC, nhóm rủi ro thiếu hàng / hết hạn / biến động, nhận định định lượng & hành động ưu tiên).
   - `item_detail()` luôn trả kèm `deepAnalysis` (Xu hướng 4 tuần vs 12 tuần, cân đối cung–cầu kỳ bảo vệ, cấu trúc hạn dùng FEFO & khuyến nghị hành động).
   - Mọi phản hồi phân tích phải căn cứ trực tiếp trên số liệu thực của dataset hiện hành, tuyệt đối không bịa số liệu.
3. **Nguyên tắc an toàn & trình bày:**
   - Giao diện, thông báo lỗi và phân tích viết bằng **tiếng Việt** rõ ràng, nhất quán.
   - Không lưu thông tin định danh người bệnh; luôn giữ lưu ý hệ thống chỉ hỗ trợ ra quyết định, cán bộ có thẩm quyền phê duyệt cuối cùng.
   - Không để lại ghi chú tham chiếu sang dự án mẫu bên ngoài trong mã nguồn, UI hoặc tài liệu.
