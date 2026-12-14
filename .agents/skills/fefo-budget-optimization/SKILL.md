---
name: fefo-budget-optimization
description: >-
  Guide for FEFO lot allocation, expiry risk projection, A/B/C ordering policy
  simulation, sensitivity analysis, and Pareto ABC budget optimization. Use when
  building or refining inventory/, budget summaries, or deep risk analysis.
---

# Tối ưu Tồn kho FEFO & Dự trù Kinh phí (A/B/C)

## Phạm vi mã nguồn

- `inventory/`: thuật toán cấp phát FEFO (`advance`, `project`), chính sách đặt hàng `purchase` (A/B/C), mô phỏng `simulate` và phân tích độ nhạy `sensitivity_analysis`.
- `backend/application/planning.py`: `_build_executive_analysis` (Pareto ABC, Health Score 0–100, nhóm rủi ro), `_build_item_deep_analysis` (cân đối cung–cầu, cấu trúc hạn dùng, khuyến nghị hành động).

## Quy tắc cốt lõi

1. **Nguyên tắc cấp phát FEFO:**
   - Sắp xếp lô theo `(expiry, code)` tăng dần; lô hết hạn vào hoặc trước đầu tuần bị loại khỏi tồn khả dụng trước khi cấp phát.
   - Tồn dư hết hạn phải được tính đồng thời trên cả 3 kịch bản (Thấp / Cơ sở / Cao) để đo độ nhạy khi nhu cầu giảm.
2. **Chính sách đặt hàng A / B / C:**
   - **A:** Trung bình 4 tuần lịch sử (đối chứng thủ công).
   - **B:** Theo dự báo ML nhưng chưa xét tồn dư hết hạn của lô đang có.
   - **C (Đề xuất):** Chọn mức đặt nhỏ nhất hợp quy cách (`pack`) và `MOQ` đạt mục tiêu đáp ứng (`target`) trong kỳ bảo vệ (`lead + 1` tuần) đồng thời hạn chế giá trị hết hạn.
3. **Phân tích điều hành & cân đối kinh phí:**
   - Luôn gắn phân nhóm **Pareto ABC** (80/15/5) theo giá trị dự trù PA C (hoặc giá trị tồn kho khi PA C = 0).
   - Tính rõ chênh lệch ngân sách `savingVsA = budgetA - budgetC`, tỷ lệ tổn thất cận hạn trên tổng tồn kho, và rủi ro thiếu hàng theo độ phủ (`coverage < lead`).
   - Mọi khuyến nghị hành động phải kèm số liệu định lượng cụ thể (số lượng, số ngày còn lại, giá trị `₫`).
