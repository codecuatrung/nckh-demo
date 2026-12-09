import pandas as pd
import streamlit as st

from dashboard import run_backtest, test_periods
from forecasting.evaluation import bootstrap_mae_difference, metrics
from reports.csv_export import download_csv


def render(demand, weeks):
    periods = test_periods()
    results = run_backtest(demand, weeks, periods)
    frame = pd.DataFrame(metrics(results))
    st.subheader("Sai số dự báo trước một tuần")
    st.dataframe(frame.round(2), hide_index=True)
    baseline, delta, low, high = bootstrap_mae_difference(results)
    st.caption(f"RF trừ {baseline}: ΔMAE {delta:.2f}, khoảng bootstrap khối 95% "
               f"[{low:.2f}, {high:.2f}] với đối chứng đã chọn trên cùng tập kiểm tra.")
    history = pd.DataFrame(results).set_index("Tuần")
    st.line_chart(history)
    download_csv("Tải dự báo kiểm định", history.reset_index(), "kiem_dinh.csv")
