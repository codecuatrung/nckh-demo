# Hướng dẫn Kiến trúc, Bảo mật & Debug Hệ thống

Tài liệu này giúp lập trình viên mới hiểu nhanh kiến trúc dữ liệu, các lớp bảo mật và cách khoanh vùng lỗi trong vài phút.

## 1. Bản đồ kiến trúc (Layered Data & Web Architecture)

| Tầng | Đường dẫn | Vai trò chính |
|---|---|---|
| **Web / API** | `backend/web/middleware.py`, `backend/web/deps.py`, `backend/web/routers/` | Security headers, `X-Request-Id`, `Server-Timing`, RFC 9457 `ProblemDetails`, xác thực JWT/Basic & phân quyền RBAC |
| **Application** | `backend/application/` | Nghiệp vụ lập kế hoạch (`planning.py`), nạp dữ liệu (`datasets.py`), hồ sơ nghiên cứu (`research.py`), người dùng (`users.py`), trợ lý AI (`ai_assistant.py`) |
| **Infrastructure** | `backend/infrastructure/` | SQLite WAL + migration (`app_db.py`), PBKDF2-SHA256 + JWT + `RateLimiter` (`security.py`), JSON structured logging tự ẩn bí mật (`logging_setup.py`), SQL Server tùy chọn (`sqlserver/`) |
| **Data Pipeline** | `data_pipeline/csv_import.py`, `data_pipeline/five_tables.py` | Kiểm tra chất lượng CSV 2 bảng (báo đúng dòng/cột/mã lỗi) & Excel 5 bảng chuẩn hóa (Phụ lục 2A) |
| **ML & Inventory Core** | `forecasting/models.py`, `forecasting/evaluation.py`, `inventory/` | Random Forest tiền tính ma trận đặc trưng, kiểm định cuốn chiếu, mô phỏng A/B/C, cấp phát FEFO (C++ hoặc Python fallback) |
| **Reporting** | `reports/research_export.py` | Xuất Excel Bảng 15.1–15.7 (có chống Formula Injection) và PDF tiếng Việt |
| **Frontend SPA** | `frontend/` | Bootstrap 5 + ES Modules tách theo nghiệp vụ (`app.js`, `js/api.js`, `js/ui.js`, `js/ai-chat.js`, `js/chart-*.js`, `js/page-*.js`) |

## 2. Cách debug nhanh khi có sự cố

### Bước 1: Lấy mã tra cứu `traceId` / `X-Request-Id`
- Mọi phản hồi HTTP đều có header `X-Request-Id`, `X-Process-Time-Ms`, và `Server-Timing`.
- Mọi lỗi API trả về chuẩn RFC 9457 (`application/problem+json`) kèm trường `traceId` (hiển thị sẵn trên giao diện cho lỗi 5xx).
- Tìm đúng dòng log bằng cách lọc `requestId` trong stdout (hoặc Vercel Runtime Logs).
- Các request chậm hơn `2000 ms` tự động được ghi ở mức `WARNING` kèm cờ `"slow": true`.

### Bước 2: Kiểm tra sức khỏe & chẩn đoán hệ thống
- **Sống/sẵn sàng (không cần đăng nhập):** `GET /health/live` và `GET /health/ready`
- **Chẩn đoán sâu (chỉ quyền `admin`):** `GET /api/v1/system/diagnostics`
  - Xem phiên bản lược đồ SQLite (`schemaVersion`/`targetVersion`), `journalMode` (`wal`), `integrity` (`ok`), số bản ghi từng bảng.
  - Xem tỷ lệ trúng cache (`overviewHits`/`overviewMisses`, `adaptiveForecast`).
  - Xem trạng thái C++ FEFO (`nativeFefo`), Trợ lý AI (`gemini` hay `local`), và cấu hình bảo mật (không bao giờ trả về giá trị bí mật).

### Bước 3: Lỗi thường gặp & cách xử lý
- **Lỗi nạp CSV:** Xem đúng số dòng và mã vật tư trong thông báo lỗi (ví dụ `Tệp nhu cầu dòng 14 (VT02): ngày không phải thứ Hai`).
- **401 / 403:** Kiểm tra vai trò tài khoản tại `GET /api/v1/me` hoặc nhật ký `GET /api/v1/audit-logs`.
- **429 Too Many Requests:** Kích hoạt khi đăng nhập sai liên tiếp (`LoginThrottle`) hoặc gọi `/api/v1/ai/chat` vượt 30 lần/phút/IP (`RateLimiter`).
- **Dữ liệu sau khi sửa cấu hình chưa đổi:** Gọi `planning.invalidate_cache()` sau mọi thao tác ghi ảnh hưởng đến tồn kho/cấu hình.
- **Triển khai Vercel:** File `pyproject.toml` điều khiển entrypoint (`backend.api:app`) và chỉ cài gói backend; khi `VERCEL=1`, SQLite tự chuyển sang thư mục tạm (`/tmp/reviews.sqlite3`). Nhớ đặt `INVENTORY_AUTH_SECRET` trên Vercel Environment Variables.

## 3. Bảo mật tích hợp

- **Mật khẩu & Phiên:** PBKDF2-SHA256 (`310.000` vòng + muối ngẫu nhiên 16 byte), chống dò tài khoản bằng `DUMMY_HASH`, JWT HS256 kiểm tra chặt `alg`, `typ`, `sub`, `ver`, `exp` và thu hồi ngay khi đổi mật khẩu/vai trò.
- **HTTP Security Headers:** `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `Content-Security-Policy`, và `Cache-Control: no-store` cho các đường dẫn nhạy cảm.
- **Ẩn bí mật trong Log:** `JsonFormatter` tự động thay các trường chứa `password`, `secret`, `token`, `authorization`, `api_key`, `cookie` bằng `[REDACTED]`.
- **An toàn xuất báo cáo:** Mọi ô văn bản Excel bắt đầu bằng `=`, `+`, `-`, `@` đều được trung hòa chống Spreadsheet Formula Injection.

## 4. Chạy kiểm thử

```powershell
python -m unittest discover -s tests -v
```
