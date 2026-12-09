import streamlit as st


def defaults(lots):
    return (2, 10, 15, 8, .95, min(1000000000, int(lots[0].cost)) if lots else 0)


def render(parameters, item, current):
    st.header("Thông số đặt hàng")
    lead, pack, reserve, shelf, target, cost = current
    with st.form(f"settings-{item}"):
        lead = st.slider("Thời gian giao (tuần)", 1, 8, lead)
        pack = st.number_input("Quy cách đóng gói", 1, 10000, pack)
        reserve = st.number_input("Tồn dự phòng", 0, 100000, reserve)
        shelf = st.slider("Hạn dùng lô mới (tuần)", 2, 52, shelf)
        target = st.slider("Mức đáp ứng mục tiêu (%)", 70, 100, round(target*100))/100
        cost = st.number_input("Đơn giá lô mới (₫)", 0, 1000000000, cost)
        if st.form_submit_button("Áp dụng cho mã đang chọn"):
            parameters[item] = (lead, pack, reserve, shelf, target, cost)
            st.success("Đã áp dụng cho phiên hiện tại.")
