@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Dang khoi dong FastAPI (cong 8088) va Streamlit (cong 8501)...
start "VatTuTieuHao - FastAPI (8088)" cmd /k "set INVENTORY_ENVIRONMENT=Development && python -m uvicorn backend.api:app --host 127.0.0.1 --port 8088"
start "VatTuTieuHao - Streamlit (8501)" cmd /k "python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501"
timeout /t 3 /nobreak >nul
start "" "http://127.0.0.1:8088"
start "" "http://127.0.0.1:8501"
echo Da mo trinh duyet tai http://127.0.0.1:8088 va http://127.0.0.1:8501
