import pandas as pd
import streamlit as st

from reports.csv_export import download_csv


def render(lots, next_week, future_weeks, risks):
    st.subheader("Theo dõi hạn dùng theo lô")
    if lots:
        rows = []
        for lot in sorted(lots, key=lambda entry: entry.expiry):
            remaining = (lot.expiry-next_week).days
            rows.append({"Lô": lot.code, "Số lượng": lot.quantity, "Hạn dùng": lot.expiry,
                         "Ngày còn hạn": remaining, "Tồn dư dự kiến": risks.get(lot.code, 0)
                         if lot.expiry <= future_weeks[-1] else None,
                         "Giá trị tồn dư dự kiến (₫)": risks.get(lot.code, 0) * lot.cost
                         if lot.expiry <= future_weeks[-1] else None,
                         "Trạng thái": "Quá hạn" if remaining <= 0 else
                         "Có thể tồn dư" if risks.get(lot.code) else
                         "Cận hạn" if remaining <= 30 else "Còn hạn"})
        frame = pd.DataFrame(rows)
        st.dataframe(frame, hide_index=True)
        download_csv("Tải báo cáo lô", frame, "ton_kho.csv")
    else:
        st.info("Vật tư này chưa có lô tồn kho.")


def render_stock(lots):
    st.header("Vật tư và lô")
    if not lots:
        st.info("Vật tư này chưa có lô tồn kho.")
        return
    frame = pd.DataFrame([
        {"Lô": lot.code, "Số lượng": lot.quantity, "Hạn dùng": lot.expiry, "Đơn giá (₫)": lot.cost}
        for lot in sorted(lots, key=lambda lot: (lot.expiry, lot.code))
    ])
    st.dataframe(frame, hide_index=True)
    download_csv("Tải danh sách lô", frame, "danh_sach_lo.csv")
