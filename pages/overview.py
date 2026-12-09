import pandas as pd
import streamlit as st

from dashboard import planning_forecast
from inventory.stock import project
from pages.settings import defaults
from reports.csv_export import download_csv


def render(weeks, demand, lots, parameters, names):
    rows = []
    for item, history in demand.items():
        stock = lots[item]
        lead, _, _, shelf, _, _ = parameters.get(item, defaults(stock))
        predictions, dates = planning_forecast(history, weeks, stock, lead, shelf)
        expired, _ = project(stock, dates, predictions)
        available = sum(lot.quantity for lot in stock if lot.expiry > dates[0])
        coverage = available / predictions[0] if predictions[0] else None
        rows.append({
            "Mã vật tư": item,
            "Tên vật tư": names.get(item, item),
            "Tồn khả dụng": available,
            "Dự báo tuần tới": round(predictions[0], 1),
            "Số tuần đủ dùng (ước tính)": round(coverage, 1) if coverage is not None else None,
            "Lô cận hoặc quá hạn": sum(
                lot.quantity > 0 and (lot.expiry - dates[0]).days <= 30 for lot in stock
            ),
            "Giá trị tồn dư dự kiến (₫)": sum(lot.quantity * lot.cost for lot in expired),
        })

    frame = pd.DataFrame(rows)
    items, alerts, value = st.columns(3)
    items.metric("Mã vật tư", len(frame))
    alerts.metric("Lô cận hoặc quá hạn", int(frame["Lô cận hoặc quá hạn"].sum()))
    value.metric("Giá trị tồn dư dự kiến", f'{frame["Giá trị tồn dư dự kiến (₫)"].sum():,.0f} ₫')
    st.caption("Số tuần đủ dùng ước tính từ tồn khả dụng chia cho dự báo tuần tới. "
               "Giá trị tồn dư tính cho các lô đến hạn trong kỳ mô phỏng FEFO.")
    if st.toggle("Chỉ hiện vật tư có cảnh báo"):
        frame = frame[(frame["Lô cận hoặc quá hạn"] > 0) | (frame["Giá trị tồn dư dự kiến (₫)"] > 0)]
    st.dataframe(frame, hide_index=True)
    download_csv("Tải báo cáo tổng quan", frame, "tong_quan_kho.csv")
