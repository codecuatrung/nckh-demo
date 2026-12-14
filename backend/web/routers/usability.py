"""Endpoints Gói C: Bộ 5 tình huống thử nghiệm lịch sử, phiếu SUS 10 câu và tổng hợp Bảng 15.7."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from backend.application import usability
from backend.application.contracts import SusSubmissionRequest
from backend.application.exceptions import TooManyRequests
from backend.application.users import Principal
from backend.infrastructure.app_db import AppDatabase
from backend.infrastructure.security import RateLimiter
from backend.web.deps import client_ip, get_app_db, optional_principal

router = APIRouter(prefix="/api/v1/usability", tags=["Usability & SUS"])
_usability_rate_limiter = RateLimiter(max_requests=20, window_seconds=60)

@router.get("/kit")
def get_kit(dataset: str = "demo", db: AppDatabase = Depends(get_app_db)):
    return {
        "scenarios": usability.build_scenarios(dataset, db, include_answers=False),
        "susQuestions": list(usability.SUS_QUESTIONS),
    }

@router.post("/submissions", status_code=201)
def submit_evaluation(
    payload: SusSubmissionRequest,
    request: Request,
    actor: Principal = Depends(optional_principal),
    db: AppDatabase = Depends(get_app_db),
):
    ip = client_ip(request) or "local"
    retry_after = _usability_rate_limiter.check(ip)
    if retry_after > 0:
        raise TooManyRequests(f"Bạn đang gửi phiếu đánh giá quá nhanh. Vui lòng thử lại sau {retry_after} giây.")
    session = usability.submit_session(
        participant_code=payload.participantCode,
        role_title=payload.roleTitle,
        dataset_id=payload.datasetId,
        duration_seconds=payload.durationSeconds,
        selected_indices=payload.selectedIndices,
        sus_answers=payload.susAnswers,
        open_useful=payload.openUseful,
        open_confusing=payload.openConfusing,
        open_suggestions=payload.openSuggestions,
        app_db=db,
    )
    db.write_audit(
        username=actor.username,
        action="usability.submit",
        entity="sus_session",
        entity_id=str(session["id"]),
        detail={
            "participantCode": session["participantCode"],
            "susScore": session["susScore"],
            "errors": session["errorsCount"],
            "minutes": session["durationMinutes"],
        },
        ip=client_ip(request),
    )
    return {"session": session, "summary": usability.summary_table_15_7(db)}

@router.get("/summary")
def get_summary(db: AppDatabase = Depends(get_app_db)):
    return usability.summary_table_15_7(db)
