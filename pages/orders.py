import pandas as pd
import streamlit as st

from inventory.replenishment import purchase
from inventory.reviews import history, save_review
from reports.csv_export import download_csv


def render(dataset, item, lots, next_week, predictions, demand, lead, pack, reserve, shelf, target, cost):
    st.subheader("Đề xuất lượng đặt tuần tới")
    recommendations = st.columns(3)
    for column, policy, label in zip(recommendations, "ABC",
                                     ["A · Trung bình", "B · Random Forest", "C · Xét hạn dùng"]):
        quantity = purchase(policy, lots, [], next_week, predictions[:lead+shelf+1],
                            sum(demand[-4:])/4, lead, pack, reserve, shelf, target, cost)
        column.metric(label, f"{quantity} đơn vị")
    st.caption("Phương án C ưu tiên đạt mức đáp ứng trong kỳ bảo vệ, sau đó giảm giá trị hết hạn dự kiến. "
               "Khi không đạt mục tiêu, hệ thống chọn mức đáp ứng cao nhất trong các lượng đặt đã xét.")
    st.caption(f"Kỳ bảo vệ {lead + 1} tuần · Nhu cầu dự báo {sum(predictions[:lead + 1]):,.1f} · "
               f"Tồn khả dụng đầu kỳ {sum(lot.quantity for lot in lots if lot.expiry > next_week):,} · "
               f"Dự phòng cấu hình {reserve:,} đơn vị · Mục tiêu đáp ứng {target:.0%}. "
               "Phép tính hiện giả định lượng hàng chờ về bằng 0.")

    # The final comparison column is policy C.
    suggested = quantity
    with st.form(f"review-{dataset}-{item}-{suggested}"):
        st.subheader("Rà soát đề xuất phương án C")
        approved = st.number_input("Lượng nhập sau rà soát", min_value=0, value=suggested, step=pack)
        note = st.text_area("Ghi chú", max_chars=1000)
        if st.form_submit_button("Lưu quyết định", type="primary"):
            if approved % pack:
                st.error(f"Lượng nhập phải là bội số của {pack}.")
            elif approved != suggested and not note.strip():
                st.error("Nhập lý do khi điều chỉnh lượng đề xuất.")
            else:
                save_review(dataset, item, next_week, suggested, approved, note.strip())
                st.success("Đã lưu quyết định rà soát.")

    st.subheader("Lịch sử rà soát")
    rows = history(dataset, item)
    if rows:
        frame = pd.DataFrame(rows, columns=["Tuần kế hoạch", "Đề xuất", "Sau rà soát", "Ghi chú", "Lưu lúc (UTC)"])
        st.dataframe(frame, hide_index=True)
        download_csv("Tải lịch sử rà soát", frame, "lich_su_ra_soat.csv")
    else:
        st.info("Chưa có quyết định cho vật tư trong bộ dữ liệu này.")
