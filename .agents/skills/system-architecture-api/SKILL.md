---
name: system-architecture-api
description: >-
  Guide for extending the FastAPI backend, RBAC permissions, reporting exports
  (Excel/PDF), grounded AI assistant, and modular Bootstrap 5 SPA frontend.
  Use when adding new features, endpoints, reports, or UI screens to the system.
---

# Kiến trúc Mở rộng Hệ thống (Backend API · SPA · Báo cáo · AI)

## Luồng thêm một chức năng phân tích mới

1. **Tầng nghiệp vụ (`backend/application/`):**
   - Viết logic tính toán thuần trong `planning.py`, `analytics.py`, hoặc module nghiệp vụ tương ứng; định nghĩa schema request/response trong `contracts.py`.
   - Đảm bảo tương thích ngược với các trường JSON hiện có của API.
2. **Tầng Web API & Phân quyền (`backend/web/`):**
   - Khai báo router dưới `/api/v1/...`, gắn `require_permission("<screen_key>")` tương ứng với `backend/application/permissions.py`.
   - Ghi nhật ký hệ thống (`audit_logs`) cho các thao tác làm thay đổi dữ liệu (phê duyệt nhập hàng, sửa cấu hình, nạp dữ liệu, quản trị người dùng).
3. **Trợ lý AI & Báo cáo (`ai_assistant.py`, `reports/`):**
   - Nếu thêm chỉ số phân tích mới, cập nhật `_build_context_text()` và `_local_answer()` trong `ai_assistant.py` để cả chế độ Gemini và chế độ nội bộ đều hiểu số liệu mới.
   - Cập nhật xuất báo cáo trong `reports/` khi cần phản ánh vào Excel (Bảng 15.1–15.7) hoặc Phiếu dự trù PDF.
4. **Giao diện SPA (`frontend/`):**
   - Khai báo route trong `VIEWS` và `NAV_GROUPS` ở `frontend/app.js`, viết renderer theo module `frontend/js/page-*.js` dùng các helper chung từ `frontend/js/ui.js`.
   - Luôn kiểm tra hiển thị trên cả desktop và mobile (dùng `table-responsive`, tránh cố định `width` tràn màn hình).
5. **Kiểm chứng:**
   - Chạy `python -m unittest discover -s tests -v` và kiểm tra cú pháp JS (`node --check`).
