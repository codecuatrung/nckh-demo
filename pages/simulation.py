import pandas as pd
import streamlit as st

from config import WEEK
from dashboard import run_simulation, test_periods
from inventory.stock import Lot
from reports.csv_export import download_csv


def render(demand, weeks, lead, pack, reserve, shelf, target, cost):
    periods = test_periods()
    start = weeks[-periods]
    unit = max(1, round(sum(demand[-periods-4:-periods])/4))
    opening = [Lot("SIM-01", unit*2, start+2*WEEK, cost),
               Lot("SIM-02", unit, start+5*WEEK, cost)]
    st.subheader("So sánh phương án nhập hàng")
    st.caption(f"Cả ba phương án bắt đầu ngày {start:%d/%m/%Y} với {unit*3} đơn vị tồn mô phỏng "
               "chia thành hai lô, cùng chuỗi nhu cầu và điều kiện giao hàng.")
    if st.toggle("Hiển thị kết quả mô phỏng"):
        report = pd.DataFrame(run_simulation(demand, weeks, periods, opening,
                                             lead, pack, reserve, shelf, target, cost))
        st.dataframe(report.round(2), hide_index=True)
        st.bar_chart(report.set_index("Phương án")["Đáp ứng (%)"])
        download_csv("Tải kết quả mô phỏng", report, "mo_phong.csv")
