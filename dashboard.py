import streamlit as st
from math import ceil

from config import MAX_FORECAST_WEEKS, MAX_TEST_WEEKS, MIN_TEST_WEEKS, WEEK
from forecasting.evaluation import backtest
from forecasting.models import forecast
from inventory.simulation import simulate

@st.cache_data(show_spinner=False)
def run_forecast(demand, weeks, horizon):
    return forecast(demand, weeks, horizon)


def planning_forecast(demand, weeks, lots, lead, shelf):
    start = weeks[-1] + WEEK
    expiry_horizon = max((ceil((lot.expiry - start) / WEEK) + 1 for lot in lots), default=1)
    horizon = min(MAX_FORECAST_WEEKS, max(12, lead + shelf + 1, expiry_horizon))
    return run_forecast(demand, weeks, horizon), [start + i * WEEK for i in range(horizon)]


@st.cache_data(show_spinner="Đang kiểm định cuốn chiếu…")
def run_backtest(demand, weeks, periods):
    return backtest(demand, weeks, periods)


@st.cache_data(show_spinner="Đang mô phỏng ba phương án…")
def run_simulation(demand, weeks, periods, opening, lead, pack, reserve, shelf, target, cost):
    return simulate(demand, weeks, periods, opening, lead, pack, reserve, shelf, target, cost)



def test_periods():
    return st.slider("Số tuần kiểm tra", MIN_TEST_WEEKS, MAX_TEST_WEEKS)
