import streamlit as st


def download_csv(label, frame, name):
    st.download_button(label, frame.to_csv(index=False).encode("utf-8-sig"), name, mime="text/csv")
