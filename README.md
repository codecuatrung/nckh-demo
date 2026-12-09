# Dự báo nhu cầu và hỗ trợ nhập vật tư tiêu hao có xét hạn dùng

Hệ thống dự báo nhu cầu vật tư theo tuần, cảnh báo nguy cơ tồn dư theo lô và hỗ trợ rà soát đề xuất nhập hàng. Giao diện web dùng JavaScript và FastAPI. Ứng dụng cũng có giao diện Streamlit. Luồng giám sát lấy cảm hứng từ LabMonitoring, từ tổng quan kho đến cảnh báo chi tiết và lưu quyết định xử lý.

## Cấu trúc

Hệ thống tổ chức theo mô hình phân tầng tương tự **LabMonitoring** (Web/API · Application · Infrastructure · Domain/Forecasting & Inventory) cùng giao diện quản trị Bootstrap 5 / AdminLTE 4:

| Tệp hoặc thư mục | Trách nhiệm |
|---|---|
| `backend/web/` | Routers `/api/v1/*`, `/health/live`, `/health/ready`, middleware request-id & lỗi chuẩn RFC 9457 (`ProblemDetails`) |
| `backend/application/` | Nghiệp vụ lập kế hoạch, bộ dữ liệu, hồ sơ nghiên cứu, phân quyền theo màn hình/vai trò & quản lý người dùng |
| `backend/infrastructure/` | SQLite (users + audit_logs có migration), SQL Server (bộ CSV + ResearchRuns), PBKDF2-SHA256 + JWT HS256, log JSON |
| `frontend/` | Giao diện SPA kiểu LabMonitoring (sidebar `#1f2d3d`, topbar cảnh báo & tài khoản, bảng tiêu đề xanh `#c6efce`, Bootstrap 5.3 + Bootstrap Icons nội bộ) |
| `forecasting/`, `inventory/`, `data_pipeline/` | Lõi dự báo Random Forest, cấp phát FEFO, mô phỏng A/B/C và nhập CSV |
| `app.py`, `pages/` | Giao diện Streamlit bổ sung |
| `tests/`, `.github/workflows/ci.yml` | Kiểm thử đơn vị, kiểm thử tích hợp API & CI tự động |

### Tài khoản & Phân quyền mặc định

- Có 3 vai trò chuẩn: **Quản trị hệ thống** (`admin`), **Thủ kho / Biên tập** (`editor`), **Người xem** (`viewer`).
- Khi khởi động lần đầu mà chưa đặt `INVENTORY_ADMIN_PASSWORD`, hệ thống tạo sẵn tài khoản quản trị mặc định `admin` / `Admin@12345` (hãy đổi mật khẩu hoặc đặt biến môi trường trong `.env` theo `.env.example`).
- Endpoint kiểm tra nhanh: `GET /health/live`, `GET /health/ready`, `GET /api/v1/meta`, tài liệu OpenAPI tại `/docs`.

## Chạy bằng Docker

```powershell
docker compose up --build -d
```

Mở http://127.0.0.1:61625 để dùng giao diện web. Đặt `INVENTORY_WEB_PORT`
trong môi trường hoặc tệp `.env` nếu cần đổi cổng. Lịch sử rà soát của
container được lưu trong volume `reviews`.

Chế độ demo chạy ngay. Để lưu bộ CSV và hồ sơ nghiên cứu, tạo bảng trên SQL
Server bằng `backend/setup-research-db.sql`, rồi đặt `INVENTORY_SQL_CONNECTION`
trước khi khởi động. Nếu SQL Server chạy trên máy Windows với Docker Desktop,
dùng `Server=host.docker.internal,1433` và tài khoản SQL Server có quyền truy cập
từ container. Đặt thêm `INVENTORY_EDITOR_PASSWORD` nếu dùng trang quản lý.

## Chạy trên Windows

### Giao diện JavaScript và FastAPI

```powershell
python -m pip install -r requirements.txt
sqlcmd -S localhost -E -C -b -i backend/setup-research-db.sql
python -m uvicorn backend.api:app --host 127.0.0.1 --port 8088
```

Mở http://127.0.0.1:8088 để dùng giao diện HTML/CSS/JavaScript, hoặc http://127.0.0.1:8088/docs để xem API. Giao diện kết nối cùng máy chủ FastAPI. Bộ CSV hợp lệ được lưu trong SQL Server `VatTuNghienCuu`. Sau khi tải lại trang hoặc khởi động lại backend, vào **Dữ liệu đầu vào** để mở lại bộ CSV. Thông số cấu hình nằm trong phiên trang. Lịch sử rà soát tiếp tục dùng SQLite chung với Streamlit. SQL Server cục bộ cần ODBC Driver 18 và quyền Windows để tạo cơ sở dữ liệu. Có thể cấu hình máy chủ và quyền kết nối qua biến môi trường `INVENTORY_SQL_CONNECTION`. Dữ liệu demo vẫn dùng được nếu chưa có SQL Server.

### Thành phần tùy chọn

C++ cấp phát số lượng cho các lô đã được xếp theo FEFO. Cần CMake và trình biên dịch C++17. Sau khi build, khởi động lại máy chủ để Python nạp thư viện từ thư mục `native/`. Nếu chưa build, ứng dụng tự dùng phép tính Python.

```powershell
cmake -S native -B native/build
cmake --build native/build --config Release
```

Tiện ích C# đọc tổng quan qua API. Cần .NET 8 SDK và máy chủ FastAPI đang chạy. Tham số thứ hai có thể là mã bộ CSV do API trả về.

```powershell
dotnet run --project tools/VatTuTieuHao.Cli -- http://127.0.0.1:8088 demo
```

### Giao diện Streamlit

Từ thư mục gốc, cài các phiên bản phụ thuộc trong requirements.txt nếu môi trường chưa có. Cấu hình hiện tại đã được kiểm tra trên Windows với Python 3.14.4. Python 3.11 là phiên bản mục tiêu trong kế hoạch và còn cần một lượt kiểm tra cài đặt riêng.

```powershell
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Mở http://127.0.0.1:8501. Dữ liệu mẫu gồm 104 tuần cho bốn mã. Chọn **Dữ liệu đầu vào** để thay bằng CSV, **Cấu hình** để chỉnh thông số từng mã và **Kiểm định** để xem kết quả ngoài mẫu. Dữ liệu đã chọn và thông số được lưu trong phiên Streamlit.

```powershell
python -m unittest discover -s tests -v
```

## Tệp CSV hiện hỗ trợ

Hai tệp UTF-8 có tiêu đề như dưới đây. Chuỗi nhu cầu cần tối thiểu 52 tuần thứ Hai liên tiếp trên cùng một lịch cho các mã. Tệp lô là ảnh chụp tồn cuối tuần cuối cùng của chuỗi nhu cầu.

```csv
week,item,demand
2025-01-06,VT01,53
2025-01-13,VT01,58
```

```csv
item,lot,quantity,expiry,unit_cost
VT01,LO-01,120,2027-01-04,1800
```

## Phạm vi của lần sắp xếp này

Trong **Tổng quan**, bật bộ lọc để xem các mã có cảnh báo. Trong **Cảnh báo hạn dùng**, chọn vật tư ở thanh bên để xem tồn dư và giá trị dự kiến theo lô. Trong **Gợi ý nhập hàng**, so sánh A/B/C, xác nhận hoặc chỉnh lượng của C rồi lưu. Sau khi mở lại ứng dụng, mở lại bộ CSV đã lưu trên giao diện web hoặc nạp lại CSV trong Streamlit để xem lịch sử tương ứng trong `reviews.sqlite3`.

Nhập Excel/5 bảng, ba kịch bản nhu cầu và báo cáo Excel/PDF là các hạng mục tiếp theo trong kế hoạch. Kiểm định hiện gồm Random Forest, trung bình bốn tuần, san bằng mũ và Croston SBA. Khoảng bootstrap mô tả chênh lệch MAE với đối chứng chọn trên cùng tập kiểm tra.

Mô phỏng hiện quy nhu cầu về đầu tuần. Lô hết hạn vào hoặc trước đầu tuần bị loại trước khi cấp phát. Tồn đầu của mô phỏng A/B/C là tồn giả lập, dùng chung giữa các phương án. C chọn lượng đặt hợp quy cách nhỏ nhất đạt mục tiêu hoặc đạt mức đáp ứng cao nhất trong các ứng viên. Kết quả demo phục vụ kiểm tra chức năng.

### Quản lý dữ liệu

Sau khi chạy lại tập lệnh SQL, thiết lập INVENTORY_EDITOR_USER (mặc định editor)
và INVENTORY_EDITOR_PASSWORD trước khi khởi động FastAPI. Mở /manage.html để
tạo hoặc chỉnh sửa bộ CSV. Mỗi phiên bản đã lưu có thể mở từ Dữ liệu đầu vào.
Bản demo dùng một tài khoản biên tập và một kho dữ liệu dùng chung. Nếu triển
khai qua mạng, phục vụ giao diện qua HTTPS và cấu hình xác thực cho môi trường đó.

### Hồ sơ phân tích nghiên cứu

Chạy lại tập lệnh SQL để tạo bảng `ResearchRuns`. Màn hình **Kiểm định** và **Mô phỏng A/B/C**
lưu hồ sơ qua `POST /api/research/runs`. Chọn **Tải hồ sơ JSON** để lưu bản kết quả có mã phiên
bản dữ liệu, các mốc thời gian, tham số, phiên bản phương pháp và thư viện. Dùng
`GET /api/research/runs/{id}` để mở lại kết quả đã lưu. Cùng dữ liệu, tham số và phiên bản
phương pháp sẽ dùng lại hồ sơ. Tăng `methodVersion` trong `backend/research.py` khi đổi phương pháp.

Kiểm định dự báo trước một tuần bằng cửa sổ huấn luyện mở rộng. Hồ sơ so sánh Random Forest
với trung bình 4 tuần được chọn trước. Chênh lệch MAE âm nghĩa là Random Forest có sai số
thấp hơn đối chứng. Khoảng bootstrap khối 4 tuần có tính mô tả, nhất là khi chỉ có 13–26 tuần
kiểm tra. ADI là số tuần chia số tuần có nhu cầu dương. CV² là phương sai chia bình phương mức
nhu cầu dương trung bình. Cả hai dùng dữ liệu trước kỳ kiểm tra.

Mô phỏng ghi từng tuần theo mỗi phương án, gồm nhu cầu, lượng cấp, lượng thiếu, nhập,
đặt hàng, hết hạn, chi phí và tồn cuối tuần. Giá trị tiết kiệm so với A dùng phương án A
làm đối chứng mô phỏng. Số liệu vẫn cần được kiểm chứng với dữ liệu kho thực tế.
