import streamlit as st

from data_pipeline.csv_import import read_csv_files


def render():
    st.header("Dữ liệu đầu vào")
    st.caption("Nguồn đang dùng: " + ("CSV đã xác nhận" if "dataset" in st.session_state else "Dữ liệu mô phỏng"))
    st.code("week,item,demand\nitem,lot,quantity,expiry,unit_cost")
    history_file = st.file_uploader("Nhu cầu theo tuần", type="csv")
    lot_file = st.file_uploader("Tồn kho theo lô", type="csv")
    if history_file and lot_file:
        try:
            weeks, demand, lots = read_csv_files(history_file, lot_file)
        except (ValueError, TypeError) as exc:
            st.error(f"Dữ liệu chưa hợp lệ. {exc}")
        else:
            st.info(f"{len(demand)} mã, {len(weeks)} tuần và {sum(map(len, lots.values()))} lô.")
            if st.button("Dùng dữ liệu này", type="primary"):
                st.session_state["dataset"] = (weeks, demand, lots)
                st.rerun()
    if "dataset" in st.session_state and st.button("Dùng lại dữ liệu mô phỏng"):
        del st.session_state["dataset"]
        st.rerun()
