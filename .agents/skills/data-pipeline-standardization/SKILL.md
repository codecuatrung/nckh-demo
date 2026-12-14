---
name: data-pipeline-standardization
description: >-
  Guide for ingesting, validating, and standardizing hospital inventory datasets
  (2-table CSV and 5-table Excel), quality reporting, and SQLite/SQL Server
  persistence. Use when working on data_pipeline/, backend/application/datasets.py,
  or backend/infrastructure/app_db.py.
---

# Chuẩn hóa Dữ liệu Đầu vào & Lưu trữ Kho Dược

## Phạm vi mã nguồn

- `data_pipeline/`: đọc & chuẩn hóa CSV 2 bảng (`week,item,demand` và `item,lot,quantity,expiry,unit_cost`), Excel 5 bảng chuẩn hóa (Phụ lục 2A) và bảng kiểm tra chất lượng dữ liệu (Bảng 15.2).
- `backend/application/datasets.py`: quản lý bộ dữ liệu, vòng đời vật tư (`observedWeeks`, `isNew`), chỉnh sửa phiên bản bộ dữ liệu.
- `backend/infrastructure/app_db.py` & `sqlserver.py`: migration lược đồ SQLite (`PRAGMA user_version`) và đồng bộ SQL Server tùy chọn.

## Quy chuẩn xử lý dữ liệu

1. **Kiểm tra toàn vẹn đầu vào:**
   - Chuỗi nhu cầu phải quy về ngày thứ Hai hàng tuần, không âm, có thể xử lý vật tư mới `< 52 tuần` riêng thay vì từ chối toàn bộ file.
   - Tệp lô phải có ngày hết hạn hợp lệ, số lượng không âm, đơn giá dương; tự ghi nhận báo cáo chất lượng dữ liệu (số dòng lỗi, giá trị thiếu, trùng lặp).
2. **An toàn dữ liệu & bảo mật:**
   - Không lưu thông tin cá nhân/định danh người bệnh.
   - Bảo vệ chống Excel Formula Injection khi xuất CSV/Excel.
   - Mọi thay đổi lược đồ SQLite phải viết thành bước migration mới trong `MIGRATIONS` của `app_db.py`, không phá dữ liệu cũ.
3. **Vô hiệu hóa cache khi dữ liệu đổi:**
   - Luôn gọi `planning.invalidate_cache()` sau khi nạp bộ dữ liệu mới, sửa tham số vật tư, hoặc thêm lô/giao dịch mới.
