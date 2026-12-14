---
name: reality-checker
description: >-
  End-to-end reality check and evidence-based verification before declaring any
  feature or fix complete. Use before finalizing major changes, releases, or
  academic/demo submissions to catch silent UI, data, or calculation bugs.
---

# Rà soát Thực tế trước khi Bàn giao (Reality Checker)

## Nguyên tắc cốt lõi

- **Không kết luận "đã xong" khi chưa có bằng chứng kiểm chứng thực tế** (kết quả chạy test, phản hồi API thật hoặc kiểm tra hiển thị thật).
- Luôn giả định có lỗi âm thầm ở giao diện, số liệu biên hoặc môi trường chạy cho đến khi kiểm chứng xong.

## Checklist kiểm chứng 5 lớp

1. **Tính nhất quán số liệu:**
   - Số liệu trên **Tổng quan** (`budgetSummary`, `executiveAnalysis`), **Gợi ý nhập hàng** (`deepAnalysis`), **Trợ lý AI**, và **Xuất Excel/PDF** phải khớp nhau trên cùng một bộ dữ liệu và cùng bộ tham số.
   - Tổng ngân sách PA C phải bằng tổng `budgetC` của từng mã; số lô cận hạn và giá trị nguy cơ không bị âm hoặc `NaN`/`Infinity`.
2. **Luồng nghiệp vụ end-to-end:**
   - Nạp dữ liệu → xem Tổng quan → mở Cảnh báo hạn dùng → đối chiếu Dự báo 3 kịch bản → phê duyệt Gợi ý nhập hàng → kiểm tra lịch sử rà soát & Nhật ký hệ thống.
3. **Giao diện thực tế (Desktop & Mobile):**
   - Kiểm tra không vỡ layout ở cả màn hình rộng (`>= 1200px`) lẫn điện thoại (`360px`–`390px`), không có vùng nội dung bị ép về `0px` hoặc tràn ngang.
   - Không còn lỗi cú pháp JS, lỗi console, hoặc yêu cầu mạng trả `404`/`500`.
4. **Hồ sơ sạch sẽ:**
   - Không sót chữ/ghi chú tham chiếu dự án mẫu bên ngoài, không lộ file bí mật (`.env.local`, khóa API), không để lỗi tiếng Việt khó hiểu.
5. **Báo cáo kết quả rõ ràng:**
   - Nêu rõ những gì **đã kiểm chứng đạt**, những gì **chưa kiểm chứng được** (nếu có) và rủi ro còn lại để người dùng nắm chắc trước khi dùng thực tế.
