"""Endpoints Trợ lý AI (/api/v1/ai/status, /api/v1/ai/chat)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from backend.application import ai_assistant
from backend.application.contracts import Settings
from backend.application.exceptions import TooManyRequests
from backend.infrastructure.app_db import AppDatabase
from backend.infrastructure.security import RateLimiter
from backend.web.deps import client_ip, get_app_db

router = APIRouter(prefix="/api/v1/ai", tags=["AI Assistant"])
_ai_rate_limiter = RateLimiter(max_requests=30, window_seconds=60)


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(min_length=1, max_length=2000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    dataset: str = Field(default="demo", min_length=1, max_length=120)
    selectedItem: str | None = Field(default=None, max_length=64)
    currentRoute: str | None = Field(default=None, max_length=64)
    configurations: dict[str, Settings] = Field(default_factory=dict)
    history: list[ChatTurn] = Field(default_factory=list, max_length=12)


@router.get("/status")
def get_ai_status(request: Request):
    return ai_assistant.status(request.app.state.settings)


@router.post("/chat")
def post_ai_chat(
    payload: ChatRequest,
    request: Request,
    db: AppDatabase = Depends(get_app_db),
):
    ip = client_ip(request) or "local"
    retry_after = _ai_rate_limiter.check(ip)
    if retry_after > 0:
        raise TooManyRequests(f"Bạn đang gửi câu hỏi quá nhanh. Vui lòng thử lại sau {retry_after} giây.")
    cleaned = payload.message.strip()
    if not cleaned:
        cleaned = "Tóm tắt tổng quan kho hiện tại"
    return ai_assistant.chat(
        message=cleaned,
        dataset=payload.dataset,
        selected_item=payload.selectedItem,
        current_route=payload.currentRoute,
        configurations=payload.configurations,
        history=[turn.model_dump() for turn in payload.history],
        settings=request.app.state.settings,
        app_db=db,
    )
