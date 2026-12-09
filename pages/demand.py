import pandas as pd
import streamlit as st


def render(demand, weeks, predictions, future_weeks):
    horizon = len(predictions)
    st.subheader("Nhu cầu theo tuần")
    display = min(12, horizon)
    chart = pd.DataFrame({"Thực tế": pd.Series(demand[-20:], index=weeks[-20:]),
                          "Dự báo RF": pd.Series(predictions[:display], index=future_weeks[:display])})
    st.line_chart(chart, height=300)
