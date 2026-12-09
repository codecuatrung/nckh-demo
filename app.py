import streamlit as st

from config import APP_SHORT_TITLE, APP_TITLE
from dashboard import planning_forecast
from demo_data.sample import ITEMS, demo
from inventory.reviews import dataset_id
from inventory.stock import project
from pages import data_input, demand as demand_page, evaluation, expiry, orders, overview, settings, simulation

st.set_page_config(page_title=APP_TITLE, layout="wide")
st.sidebar.title(APP_SHORT_TITLE)
st.title(APP_TITLE)

menu = ["Tổng quan", "Dữ liệu đầu vào", "Vật tư và lô", "Dự báo nhu cầu",
        "Cảnh báo hạn dùng", "Gợi ý nhập hàng", "Mô phỏng A/B/C", "Kiểm định", "Cấu hình"]
view = st.sidebar.radio("Màn hình", menu)
if view == menu[1]:
    data_input.render()
    st.stop()

uploaded = st.session_state.get("dataset")
weeks, all_demand, all_lots = uploaded or demo()
source = "Dữ liệu CSV" if uploaded else "Dữ liệu mô phỏng"
dataset = dataset_id(weeks, all_demand, all_lots)
parameters_by_item = st.session_state.setdefault("parameters", {}).setdefault(dataset, {})
if view == menu[0]:
    st.header("Tổng quan kho")
    st.caption(f"{source} · Dữ liệu đến {weeks[-1]:%d/%m/%Y}")
    overview.render(weeks, all_demand, all_lots, parameters_by_item, {} if uploaded else ITEMS)
    st.stop()

item = st.sidebar.selectbox("Vật tư", list(all_demand),
                            format_func=lambda code: f"{code} · {ITEMS.get(code, code)}" if not uploaded else code)
demand, lots = all_demand[item], all_lots[item]
st.caption(f"{source} · {item} · {weeks[0]:%d/%m/%Y} đến {weeks[-1]:%d/%m/%Y}")
parameters = parameters_by_item.get(item, settings.defaults(lots))
lead, pack, reserve, shelf, target, cost = parameters

if view == menu[8]:
    settings.render(parameters_by_item, item, parameters)
elif view == menu[7]:
    evaluation.render(demand, weeks)
elif view == menu[6]:
    simulation.render(demand, weeks, *parameters)
elif view == menu[2]:
    expiry.render_stock(lots)
else:
    predictions, future_weeks = planning_forecast(demand, weeks, lots, lead, shelf)
    next_week = future_weeks[0]

    if view == menu[3]:
        demand_page.render(demand, weeks, predictions, future_weeks)
    elif view == menu[5]:
        orders.render(dataset, item, lots, next_week, predictions, demand, *parameters)
    else:
        expired, _ = project(lots, future_weeks, predictions)
        risks = {lot.code: lot.quantity for lot in expired}
        expiry.render(lots, next_week, future_weeks, risks)
