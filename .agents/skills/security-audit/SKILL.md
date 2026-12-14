---
name: security-audit
description: >-
  Security review and AppSec checklist tailored for this FastAPI + SQLite/SQL Server
  + Bootstrap 5 SPA medical inventory system. Use when reviewing authentication, RBAC,
  file uploads (CSV/Excel), SQL queries, API headers, or before public deployment.
---

# Rà soát Bảo mật Ứng dụng (AppSec & RBAC)

## Checklist kiểm tra bắt buộc

1. **Xác thực & Phiên đăng nhập (`backend/application/users.py`, `backend/settings.py`):**
   - Mật khẩu băm bằng `PBKDF2-SHA256`, không log mật khẩu, token hay API key (kiểm tra cơ chế lọc log nhạy cảm).
   - Giới hạn số lần đăng nhập sai (`login_max_failures`, `login_lock_seconds`) và thu hồi token khi đổi mật khẩu (`token_version`).
   - Khi triển khai công khai: bắt buộc cấu hình `INVENTORY_AUTH_SECRET` cố định và đổi mật khẩu quản trị mặc định qua `INVENTORY_ADMIN_PASSWORD`.

2. **Phân quyền RBAC đồng bộ 2 lớp (`backend/application/permissions.py`, `backend/web/`):**
   - Mọi endpoint thay đổi dữ liệu hoặc quản trị phải gắn `require_permission(...)` ở backend — tuyệt đối không chỉ ẩn nút trên giao diện.
   - Vai trò `viewer` chỉ được đọc; `editor` được thao tác nghiệp vụ kho & phê duyệt; `admin` mới được quản lý người dùng, nhật ký và chẩn đoán hệ thống.
   - Mọi thao tác ghi quan trọng phải lưu vào `audit_logs` kèm `username`, `action`, `ip`, `success`.

3. **An toàn dữ liệu đầu vào & Tệp tải lên (`data_pipeline/`, `reports/`):**
   - Giới hạn dung lượng tệp upload (`max_upload_mb`), kiểm tra định dạng CSV/Excel hợp lệ trước khi xử lý.
   - Mọi câu lệnh SQL dùng truy vấn tham số hóa (`?`), không nối chuỗi trực tiếp.
   - Chống **Excel Formula Injection** (escape các ô bắt đầu bằng `=`, `+`, `-`, `@`) khi xuất CSV/Excel.
   - Chống XSS trên giao diện SPA: ưu tiên `el(...)` / `textContent`, không dùng `innerHTML` với dữ liệu từ người dùng hoặc CSV.

4. **HTTP Headers & Riêng tư y tế:**
   - Giữ đầy đủ security headers, làm sạch `X-Request-ID`, không lộ stack trace nội bộ qua phản hồi RFC 9457 (`ProblemDetails`).
   - Không lưu trữ hoặc truyền bất kỳ thông tin định danh người bệnh nào.

## Xác minh bảo mật

```powershell
python -m unittest tests/test_security_and_observability.py -v
```
