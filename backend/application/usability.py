"""Gói C: Thử nghiệm người dùng (5 tình huống lịch sử) & Thang điểm SUS 10 câu tiếng Việt (Bảng 15.7)."""

from __future__ import annotations

import numpy as np

from backend.application import planning
from backend.application.exceptions import ValidationFailed
from backend.infrastructure.app_db import AppDatabase

SUS_QUESTIONS: tuple[dict, ...] = (
    {"index": 1, "polarity": "positive", "text": "Tôi muốn sử dụng hệ thống này thường xuyên trong công việc lập dự trù vật tư."},
    {"index": 2, "polarity": "negative", "text": "Tôi thấy hệ thống này phức tạp một cách không cần thiết."},
    {"index": 3, "polarity": "positive", "text": "Tôi thấy hệ thống này dễ sử dụng."},
    {"index": 4, "polarity": "negative", "text": "Tôi nghĩ mình cần sự hỗ trợ của nhân viên kỹ thuật để dùng được hệ thống này."},
    {"index": 5, "polarity": "positive", "text": "Các chức năng trong hệ thống được tích hợp với nhau rất chặt chẽ."},
    {"index": 6, "polarity": "negative", "text": "Tôi thấy có quá nhiều điểm thiếu nhất quán trong hệ thống này."},
    {"index": 7, "polarity": "positive", "text": "Tôi tin rằng hầu hết cán bộ kho sẽ học cách sử dụng hệ thống này rất nhanh."},
    {"index": 8, "polarity": "negative", "text": "Tôi thấy hệ thống này rất rườm rà khi thao tác."},
    {"index": 9, "polarity": "positive", "text": "Tôi cảm thấy rất tự tin khi sử dụng hệ thống này."},
    {"index": 10, "polarity": "negative", "text": "Tôi phải học rất nhiều thứ trước khi có thể bắt đầu sử dụng hệ thống này."},
)


def compute_sus_score(answers: list[int]) -> float:
    if len(answers) != 10 or any(not (1 <= int(a) <= 5) for a in answers):
        raise ValidationFailed("Phiếu SUS cần đủ 10 câu chấm điểm từ 1 đến 5.")
    total = 0
    for idx, val in enumerate(answers, start=1):
        total += (val - 1) if idx % 2 == 1 else (5 - val)
    return round(total * 2.5, 1)


def sus_rating(score: float) -> str:
    if score >= 85:
        return "Xuất sắc (Hạng A+)"
    if score >= 75:
        return "Tốt (Hạng A/B)"
    if score >= 68:
        return "Đạt chuẩn khả dụng (≥ 68)"
    if score >= 50:
        return "Cần cải thiện thêm"
    return "Chưa đạt khả dụng"


def build_scenarios(identifier: str, app_db: AppDatabase | None = None, *, include_answers: bool = False) -> list[dict]:
    """Sinh 5 tình huống chuẩn hóa từ dữ liệu kho hiện tại (Mục 14.10 & Phụ lục 2B)."""
    ov = planning.overview(identifier, {}, app_db)
    items = ov["items"]
    by_loss = sorted(items, key=lambda x: (-x["loss"], -x["risk"], x["code"]))
    top_risk = by_loss[0]
    first_item = items[0]
    det = planning.item_detail(identifier, first_item["code"], None, app_db)
    sug_c = det["suggestions"]["C"]

    # Xây 4 đáp án số lượng khác nhau cho Tình huống 3
    alt_vals = sorted({sug_c, det["suggestions"]["A"], det["suggestions"]["B"], sug_c + det["settings"].pack * 2, max(0, sug_c - det["settings"].pack)})
    if len(alt_vals) < 4:
        step = max(10, det["settings"].pack)
        while len(alt_vals) < 4:
            alt_vals.append(max(alt_vals) + step)
    s3_options_vals = alt_vals[:4]
    if sug_c not in s3_options_vals:
        s3_options_vals[0] = sug_c
        s3_options_vals.sort()
    s3_correct = s3_options_vals.index(sug_c)

    # Xây danh sách tối đa 4 mã vật tư cho Tình huống 1
    s1_items = items[:4]
    if top_risk["code"] not in [x["code"] for x in s1_items]:
        s1_items[-1] = top_risk
    s1_options = [f"{x['code']} · {x['name']}" for x in s1_items]
    s1_correct = next(i for i, x in enumerate(s1_items) if x["code"] == top_risk["code"])

    raw_scenarios = [
        {
            "id": "TH1",
            "title": "Tình huống 1 · Xác định vật tư ưu tiên rà soát tồn dư",
            "context": f"Kỳ rà soát chốt đến {ov['end'].strftime('%d/%m/%Y')}. Hãy quan sát màn hình Tổng quan kho.",
            "question": "Mã vật tư nào đang có giá trị tồn dư dự kiến (kịch bản cơ sở) cao nhất cần ưu tiên rà soát trước?",
            "options": s1_options,
            "correctIndex": s1_correct,
            "explanation": f"{top_risk['code']} ({top_risk['name']}) có giá trị tồn dư dự kiến cao nhất: {top_risk['loss']:,.0f} ₫ ({top_risk['risk']} đv).",
        },
        {
            "id": "TH2",
            "title": "Tình huống 2 · Diễn giải cảnh báo cận hạn không tồn dư",
            "context": "Một lô vật tư còn 12 ngày hết hạn (mức cảnh báo Trung bình), nhưng ước tính FEFO cho thấy tồn dư = 0 ở cả 3 kịch bản nhu cầu.",
            "question": "Cách xử lý phù hợp nhất theo hướng dẫn hệ thống là gì?",
            "options": [
                "Loại bỏ lô ngay lập tức để tránh rủi ro hết hạn.",
                "Đề nghị khoa lâm sàng tăng sử dụng vượt nhu cầu để dùng hết lô.",
                "Theo dõi ưu tiên xuất theo FEFO và rà soát đối chiếu thực tế, không loại bỏ hay tăng sử dụng không cần thiết.",
                "Đặt nhập gấp thêm lô mới ngay lập tức dù tồn còn đủ.",
            ],
            "correctIndex": 2,
            "explanation": "Theo nguyên tắc đạo đức & nghiệp vụ (Mục 14.12), cảnh báo chỉ hỗ trợ ưu tiên xuất FEFO/rà soát, không đồng nghĩa bỏ lô hay tăng dùng không cần thiết.",
        },
        {
            "id": "TH3",
            "title": f"Tình huống 3 · Rà soát lượng nhập theo Phương án C ({first_item['code']})",
            "context": f"Mở màn hình Gợi ý nhập hàng cho {first_item['code']} ({first_item['name']}) với tồn khả dụng {det['available']:,} đv và nhu cầu kỳ bảo vệ {det['protectionDemand']:.1f} đv.",
            "question": f"Phương án C (dự báo có xét hạn dùng) khuyến nghị đặt bao nhiêu đơn vị cho {first_item['code']}?",
            "options": [f"{v:,} đơn vị" for v in s3_options_vals],
            "correctIndex": s3_correct,
            "explanation": f"Phương án C chọn mức đặt nhỏ nhất hợp quy cách ({det['settings'].pack}) đạt mục tiêu đáp ứng là {sug_c:,} đơn vị.",
        },
        {
            "id": "TH4",
            "title": "Tình huống 4 · Hiểu đúng 3 kịch bản nhu cầu (Thấp / Cơ sở / Cao)",
            "context": "Biểu đồ Dự báo nhu cầu và Bảng 15.5 hiển thị đồng thời 3 kịch bản Thấp, Cơ sở và Cao.",
            "question": "Dải kịch bản Thấp – Cao được xây dựng như thế nào và dùng để làm gì?",
            "options": [
                "Là khoảng tin cậy xác suất 95% đã hiệu chỉnh tuyệt đối.",
                "Lấy từ phân vị sai số lịch sử để đánh giá độ nhạy tồn dư theo lô (không phải khoảng xác suất hiệu chỉnh).",
                "Là lượng nhập tối thiểu và tối đa bắt buộc phải đặt.",
                "Chỉ dùng để trang trí biểu đồ, không liên quan đến mức cảnh báo lô.",
            ],
            "correctIndex": 1,
            "explanation": "Dải Thấp–Cao lấy từ phân vị sai số thực nghiệm lịch sử để phân bậc cảnh báo (Cao/Trung bình/Thấp), không gọi là xác suất đã hiệu chỉnh (Mục 14.9).",
        },
        {
            "id": "TH5",
            "title": "Tình huống 5 · Diễn giải kết quả kiểm định mô hình (Bảng 15.3)",
            "context": "Trong Bảng 15.3 trên một mã vật tư có nhu cầu đều, Random Forest có chênh lệch MAE = +0.60 so với đối chứng tốt nhất (KTC 95% từ -0.70 đến +1.25).",
            "question": "Kết luận khoa học nào là chính xác nhất?",
            "options": [
                "Random Forest luôn vượt trội đối chứng đơn giản trên mọi mã vật tư.",
                "Chưa có bằng chứng cho thấy Random Forest chính xác hơn đối chứng trên mã này; cần báo cáo trung thực theo từng mã.",
                "Cần chỉnh lại tập kiểm tra cho đến khi Random Forest thắng.",
                "Phải loại bỏ mã vật tư này khỏi nghiên cứu.",
            ],
            "correctIndex": 1,
            "explanation": "Theo Mục 18, không mặc định học máy luôn tốt hơn; mọi mã đều phải báo cáo trung thực MAE, WAPE, Bias và KTC 95%.",
        },
    ]

    if include_answers:
        return raw_scenarios
    return [
        {k: v for k, v in sc.items() if k not in ("correctIndex", "explanation")}
        for sc in raw_scenarios
    ]


def submit_session(
    *,
    participant_code: str,
    role_title: str,
    dataset_id: str,
    duration_seconds: float,
    selected_indices: list[int],
    sus_answers: list[int],
    open_useful: str,
    open_confusing: str,
    open_suggestions: str,
    app_db: AppDatabase,
) -> dict:
    code = participant_code.strip().upper()
    if not code or len(code) > 32 or " " in code:
        raise ValidationFailed("Mã hóa người tham gia không chứa khoảng trắng (ví dụ: CB01, CB02 — không ghi họ tên).")
    scenarios = build_scenarios(dataset_id, app_db, include_answers=True)
    if len(selected_indices) != len(scenarios):
        raise ValidationFailed("Vui lòng trả lời đầy đủ cả 5 tình huống thử nghiệm.")

    graded = []
    errors = 0
    for sc, chosen in zip(scenarios, selected_indices):
        ok = int(chosen) == sc["correctIndex"]
        if not ok:
            errors += 1
        graded.append({
            "id": sc["id"],
            "title": sc["title"],
            "chosen": int(chosen),
            "correctIndex": sc["correctIndex"],
            "isCorrect": ok,
            "explanation": sc["explanation"],
        })

    score = compute_sus_score(sus_answers)
    return app_db.insert_sus_session(
        participant_code=code,
        role_title=role_title.strip() or "Cán bộ kho",
        dataset_id=dataset_id,
        duration_seconds=max(1.0, float(duration_seconds)),
        errors_count=errors,
        scenario_answers=graded,
        sus_answers=[int(x) for x in sus_answers],
        sus_score=score,
        open_useful=open_useful.strip(),
        open_confusing=open_confusing.strip(),
        open_suggestions=open_suggestions.strip(),
    )


def summary_table_15_7(app_db: AppDatabase) -> dict:
    """Tổng hợp Bảng 15.7 (Điểm SUS, thời gian rà soát, lỗi diễn giải, ý kiến định tính)."""
    sessions = app_db.list_sus_sessions()
    n = len(sessions)
    if not n:
        table = [
            {"Chỉ số": "Điểm SUS, trung vị (min–max)", "Kết quả": "Chưa có phiếu thử nghiệm", "Ghi chú": "Thang 0–100 (≥ 68 đạt chuẩn khả dụng)"},
            {"Chỉ số": "Thời gian rà soát/tuần (phút)", "Kết quả": "—", "Ghi chú": "Bấm giờ tự động trên 5 tình huống"},
            {"Chỉ số": "Số lỗi diễn giải / 5 tình huống", "Kết quả": "—", "Ghi chú": "Chấm tự động đối chiếu chuẩn FEFO"},
            {"Chỉ số": "Ý kiến định tính", "Kết quả": "—", "Ghi chú": "Tổng hợp từ 3 câu hỏi mở (Phụ lục 2B)"},
        ]
        return {"count": 0, "table": table, "sessions": [], "rating": None}

    scores = [s["susScore"] for s in sessions]
    mins = [s["durationMinutes"] for s in sessions]
    errs = [s["errorsCount"] for s in sessions]
    med_sus = float(np.median(scores))
    med_min = float(np.median(mins))
    med_err = float(np.median(errs))

    notes = []
    for s in sessions:
        parts = [p for p in (s["openUseful"], s["openConfusing"], s["openSuggestions"]) if p]
        if parts:
            notes.append(f"[{s['participantCode']}] " + " · ".join(parts))

    table = [
        {
            "Chỉ số": "Điểm SUS, trung vị (min–max)",
            "Kết quả": f"{med_sus:.1f} ({min(scores):.1f}–{max(scores):.1f}) · n={n}",
            "Ghi chú": f"Trung bình {np.mean(scores):.1f} · {sus_rating(med_sus)}",
        },
        {
            "Chỉ số": "Thời gian rà soát/tuần (phút)",
            "Kết quả": f"{med_min:.2f} ({min(mins):.2f}–{max(mins):.2f})",
            "Ghi chú": "Thời gian xử lý 5 tình huống lịch sử trên dashboard",
        },
        {
            "Chỉ số": "Số lỗi diễn giải / 5 tình huống",
            "Kết quả": f"{med_err:.1f} ({min(errs)}–{max(errs)}) · tổng {sum(errs)}/{n * 5}",
            "Ghi chú": f"Tỷ lệ diễn giải đúng {100.0 * (n * 5 - sum(errs)) / (n * 5):.1f}%",
        },
        {
            "Chỉ số": "Ý kiến định tính",
            "Kết quả": f"{len(notes)}/{n} phiếu có góp ý chi tiết",
            "Ghi chú": " | ".join(notes[:3]) if notes else "Không có góp ý bổ sung",
        },
    ]
    return {"count": n, "medianSus": round(med_sus, 1), "rating": sus_rating(med_sus), "table": table, "sessions": sessions}
