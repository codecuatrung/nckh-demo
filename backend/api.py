"""Điểm vào ASGI cho uvicorn: `python -m uvicorn backend.api:app`."""

from backend.app import create_app

app = create_app()
