FROM python:3.14-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    INVENTORY_REVIEWS_DB=/data/reviews.sqlite3

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && curl -fsSL https://packages.microsoft.com/config/debian/12/packages-microsoft-prod.deb -o /tmp/packages-microsoft-prod.deb \
    && dpkg -i /tmp/packages-microsoft-prod.deb \
    && apt-get update \
    && ACCEPT_EULA=Y apt-get install -y --no-install-recommends msodbcsql18 \
    && rm -rf /var/lib/apt/lists/* /tmp/packages-microsoft-prod.deb \
    && mkdir /data

COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY backend backend
COPY data_pipeline data_pipeline
COPY demo_data demo_data
COPY forecasting forecasting
COPY frontend frontend
COPY inventory inventory
COPY config.py .

EXPOSE 8088
CMD ["python", "-m", "uvicorn", "backend.api:app", "--host", "0.0.0.0", "--port", "8088"]
