"""Trợ lý AI cho Hệ thống Dự báo Nhu cầu & Dự trù Kinh phí Vật tư Tiêu hao.

Hỗ trợ 2 chế độ tự động:
1. Google Gemini API (khi cấu hình `GEMINI_API_KEY` hoặc `GOOGLE_API_KEY`).
2. Chế độ dự phòng nội bộ (rule-based grounded on live inventory data) hoạt động ngay
   cả khi chưa có API key hoặc khi gặp lỗi kết nối mạng/quota.
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from urllib import error as urlerror
from urllib import parse as urlparse
from urllib import request as urlrequest

from backend.application import planning
from backend.application.contracts import Settings
from backend.application.exceptions import NotFound
from backend.infrastructure.app_db import AppDatabase
from backend.settings import AppSettings

logger = logging.getLogger(__name__)

GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GEMINI_TIMEOUT_SECONDS = 25

DEFAULT_SUGGESTIONS = [
    "Tóm tắt ngân sách dự trù kỳ này",
    "Lô nào có nguy cơ hết hạn cao nhất?",
    "So sánh phương án nhập hàng A, B, C",
    "Vật tư nào cần ưu tiên đặt hàng ngay?",
]

def _fmt_num(value: float | int | None, digits: int = 0) -> str:
    if value is None:
        return "—"
    if digits == 0:
        return f"{round(float(value)):,}".replace(",", ".")
    return f"{float(value):,.{digits}f}".replace(",", "X").replace(".", ",").replace("X", ".")

def _fmt_money(value: float | int | None) -> str:
    if value is None:
        return "—"
    return f"{_fmt_num(value, 0)} ₫"

def _normalize_vi(text: str) -> str:
    lowered = text.lower().replace("đ", "d")
    decomposed = unicodedata.normalize("NFD", lowered)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")

def _extract_item_code(message: str, items: list[dict], selected_item: str | None) -> str | None:
    msg_upper = message.upper()
    # Ưu tiên khớp chính xác mã vật tư trong câu hỏi
    for item in sorted(items, key=lambda it: len(it["code"]), reverse=True):
        code = item["code"].upper()
        if re.search(rf"(?<![A-Z0-9]){re.escape(code)}(?![A-Z0-9])", msg_upper):
            return item["code"]
    # Thử khớp theo tên vật tư (không dấu)
    norm_msg = _normalize_vi(message)
    for item in items:
        norm_name = _normalize_vi(item.get("name") or "")
        tokens = [t for t in re.split(r"[^a-z0-9]+", norm_name) if len(t) >= 3]
        if tokens and sum(1 for t in tokens if t in norm_msg) >= min(2, len(tokens)):
            return item["code"]
    # Nếu người dùng nhắc "vật tư này / đang chọn / mã này"
    if selected_item and any(
        kw in norm_msg
        for kw in ("dang chon", "vat tu nay", "ma nay", "chi tiet", "lo nay", "phan tich vat tu")
    ):
        if any(it["code"] == selected_item for it in items):
            return selected_item
    return None

def _build_context_text(
    overview: dict,
    dataset: str,
    selected_item: str | None,
    detail: dict | None,
    current_route: str | None,
) -> str:
    budget = overview["budgetSummary"]
    items = overview["items"]
    lines = [
        f"BỘ DỮ LIỆU ĐANG XEM: {overview.get('datasetName') or dataset} (id={dataset})",
        f"Màn hình hiện tại: {current_route or 'overview'} | Tuần lập kế hoạch: {overview['start']} (dữ liệu đến {overview['end']}, {overview['weeks']} tuần).",
        (
            "TỔNG HỢP KINH PHÍ KỲ TỚI: "
            f"Phương án A (thủ công 4 tuần) = {_fmt_money(budget['budgetA'])}; "
            f"Phương án B (dự báo ML chưa xét hạn) = {_fmt_money(budget['budgetB'])}; "
            f"Phương án C (đề xuất ML + FEFO xét hạn dùng) = {_fmt_money(budget['budgetC'])}; "
            f"Chênh lệch C so với A = {_fmt_money(budget['savingVsA'])}; "
            f"Tổng giá trị tồn kho hiện hành = {_fmt_money(budget['totalStockValue'])}."
        ),
        f"DANH SÁCH VẬT TƯ ({len(items)} mã):",
    ]
    for it in items:
        cov = f"{it['coverage']:.1f} tuần" if it.get("coverage") is not None else "—"
        lines.append(
            f"- {it['code']} ({it['name']}): tồn khả dụng {_fmt_num(it['available'])}, "
            f"dự báo tuần tới {_fmt_num(it['prediction'], 1)} (Thấp {_fmt_num(it['predictionLow'], 1)} – Cao {_fmt_num(it['predictionHigh'], 1)}), "
            f"độ phủ {cov}, số lô {it['lots']}, cảnh báo cận hạn {it['alerts']}, "
            f"nguy cơ hết hạn (cơ sở) {_fmt_num(it['risk'])} đv ({_fmt_money(it['loss'])}), "
            f"gợi ý A/B/C = {_fmt_num(it['suggestedA'])}/{_fmt_num(it['suggestedB'])}/{_fmt_num(it['suggestedC'])} "
            f"(dự trù C: {_fmt_money(it['budgetC'])}), nhóm nhu cầu: {it['demandGroup']}."
        )

    exec_ana = overview.get("executiveAnalysis") or {}
    if exec_ana:
        abc = exec_ana.get("abcBreakdown") or {}
        abc_a = abc.get("A") or {}
        rs = exec_ana.get("riskSummary") or {}
        lines.append(
            f"ĐIỂM SỨC KHỎE KHO: {exec_ana.get('healthScore', '—')}/100 ({exec_ana.get('healthLabel', '')}) | "
            f"Nhóm A Pareto: {abc_a.get('count', 0)} mã ({', '.join(abc_a.get('codes') or [])}) chiếm {abc_a.get('sharePct', 0)}% giá trị | "
            f"Rủi ro thiếu hàng: {rs.get('stockoutCount', 0)} mã | Rủi ro hết hạn (CS): {rs.get('expiryRiskCount', 0)} mã ({rs.get('lossPctOfStock', 0)}% tồn kho)."
        )
        for insight in exec_ana.get("keyInsights") or []:
            lines.append(f"  * Nhận định: {insight}")

    if detail and selected_item:
        expl = detail.get("explanation") or {}
        deep = detail.get("deepAnalysis") or {}
        lines.append("")
        lines.append(f"CHI TIẾT VẬT TƯ ĐƯỢC QUAN TÂM ({selected_item} – {detail.get('name', '')}):")
        if expl.get("summary"):
            lines.append(f"- Căn cứ đề xuất C: {expl['summary']}")
        if deep:
            tr = deep.get("demandTrend") or {}
            sb = deep.get("supplyBalance") or {}
            ex = deep.get("expiryAnalysis") or {}
            lines.append(
                f"- Xu hướng nhu cầu: {tr.get('label', '—')} | Biến động: {tr.get('volatilityLevel', '—')} (CV={tr.get('cv', '—')}) | {tr.get('demandGroupNote', '')}"
            )
            lines.append(
                f"- Cân đối cung–cầu ({sb.get('protectionWeeks', '—')} tuần bảo vệ): "
                f"Nhu cầu Thấp/CS/Cao = {_fmt_num(sb.get('protectionDemandLow'), 1)}/{_fmt_num(sb.get('protectionDemandBase'), 1)}/{_fmt_num(sb.get('protectionDemandHigh'), 1)}, "
                f"tổng yêu cầu (+dự phòng) = {_fmt_num(sb.get('totalRequirement'), 1)}, tổng nguồn cung (tồn+chờ về) = {_fmt_num(sb.get('totalSupply'))}, "
                f"chênh lệch ròng = {_fmt_num(sb.get('netGap'), 1)}, rủi ro thiếu hàng: {sb.get('stockoutRisk', '—')}. "
                f"{sb.get('policyComparisonNote', '')}"
            )
            lines.append(f"- Phân tích hạn dùng FEFO: {ex.get('summary', '—')}")
            for rec in deep.get("recommendations") or []:
                lines.append(f"  * Khuyến nghị [{rec.get('priority')}]: {rec.get('title')} — {rec.get('detail')}")
        lines.append(f"- Gợi ý A/B/C: {detail['suggestions']}")
        lines.append("- Danh sách lô theo thứ tự FEFO:")
        for lot in detail.get("lots", [])[:15]:
            trio = (
                f"{lot['riskLow']}/{lot['risk']}/{lot['riskHigh']}"
                if lot.get("risk") is not None
                else "ngoài tầm dự báo"
            )
            lines.append(
                f"  * Lô {lot['code']}: SL {_fmt_num(lot['quantity'])}, HSD {lot['expiry']}, "
                f"còn {lot['remaining']} ngày, tồn dư 3 kịch bản (Thấp/CS/Cao): {trio}, "
                f"giá trị nguy cơ {_fmt_money(lot.get('value'))}, trạng thái: {lot['status']} ({lot['reason']})."
            )
    return "\n".join(lines)

def _call_gemini(
    api_key: str,
    model: str,
    context_text: str,
    message: str,
    history: list[dict],
) -> str:
    system_instruction = (
        "Bạn là Trợ lý Phân tích Chuyên sâu của 'Hệ thống Dự báo Nhu cầu và Hỗ trợ Nhập Vật tư Tiêu hao có xét Hạn dùng'.\n"
        "Nguyên tắc bắt buộc:\n"
        "1. Trả lời bằng tiếng Việt rõ ràng, mạch lạc, có cấu trúc chuyên sâu theo 4 lớp (khi phù hợp): "
        "(a) Kết luận nhanh, (b) Số liệu định lượng & xu hướng/ABC, (c) Nguyên nhân & rủi ro (thiếu hàng / hết hạn FEFO), (d) Hành động khuyến nghị cụ thể.\n"
        "2. CHỈ sử dụng đúng số liệu từ DỮ LIỆU KHO THỜI GIAN THỰC dưới đây; tuyệt đối không bịa số liệu hoặc mã vật tư không có.\n"
        "3. Khi giải thích phương án nhập hàng: A = trung bình 4 tuần thủ công; B = dự báo Random Forest chưa xét hạn dùng; "
        "C = dự báo Random Forest kết hợp cấp phát FEFO có xét hạn dùng, quy cách đóng gói và MOQ.\n"
        "4. Hệ thống chỉ hỗ trợ ra quyết định, không lưu thông tin người bệnh; quyết định phê duyệt cuối cùng thuộc về cán bộ có thẩm quyền.\n\n"
        "DỮ LIỆU KHO THỜI GIAN THỰC:\n"
        f"{context_text}"
    )

    contents = []
    for turn in history[-8:]:
        role = "model" if turn.get("role") == "assistant" else "user"
        text = str(turn.get("text") or "").strip()
        if text:
            contents.append({"role": role, "parts": [{"text": text[:1500]}]})
    contents.append({"role": "user", "parts": [{"text": message}]})

    payload = {
        "system_instruction": {"parts": [{"text": system_instruction}]},
        "contents": contents,
        "generationConfig": {
            "temperature": 0.25,
            "maxOutputTokens": 1200,
        },
    }

    encoded_model = urlparse.quote(model, safe=".-_")
    url = GEMINI_ENDPOINT.format(model=encoded_model)
    req = urlrequest.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )
    with urlrequest.urlopen(req, timeout=GEMINI_TIMEOUT_SECONDS) as resp:
        raw = json.loads(resp.read().decode("utf-8"))

    candidates = raw.get("candidates") or []
    if not candidates:
        raise ValueError("Gemini không trả về nội dung phản hồi.")
    parts = (candidates[0].get("content") or {}).get("parts") or []
    text = "".join(str(p.get("text") or "") for p in parts).strip()
    if not text:
        raise ValueError("Phản hồi Gemini trống.")
    return text

def _local_answer(
    message: str,
    overview: dict,
    selected_item: str | None,
    detail: dict | None,
) -> tuple[str, list[str]]:
    norm = _normalize_vi(message)
    budget = overview["budgetSummary"]
    items = overview["items"]
    total_risk_qty = sum(it["risk"] for it in items)
    total_risk_loss = sum(it["loss"] for it in items)
    risky_items = sorted([it for it in items if it["risk"] > 0 or it["alerts"] > 0], key=lambda x: (-x["loss"], -x["alerts"]))
    order_items = sorted([it for it in items if it["suggestedC"] > 0], key=lambda x: -x["budgetC"])

    # 1. Hỏi chi tiết 1 vật tư cụ thể
    if detail and selected_item and (
        _extract_item_code(message, items, selected_item) == selected_item
    ):
        row = next((it for it in items if it["code"] == selected_item), None)
        lots = detail.get("lots") or []
        risky_lots = [l for l in lots if (l.get("risk") or 0) > 0 or l.get("remaining", 999) <= 90]
        deep = detail.get("deepAnalysis") or {}
        tr = deep.get("demandTrend") or {}
        sb = deep.get("supplyBalance") or {}
        ex = deep.get("expiryAnalysis") or {}
        sugg = detail.get("suggestions") or {}
        lines = [
            f"**Phân tích chuyên sâu vật tư `{selected_item}` – {detail.get('name', '')}**",
            f"- **Xu hướng & Đặc trưng nhu cầu:** {tr.get('label', '—')} · Biến động **{tr.get('volatilityLevel', '—')}** (CV={tr.get('cv', '—')}). {tr.get('demandGroupNote', '')}",
            (
                f"- **Cân đối cung – cầu ({sb.get('protectionWeeks', '—')} tuần bảo vệ):** "
                f"Dự báo Thấp/CS/Cao = **{_fmt_num(sb.get('protectionDemandLow'), 1)} / {_fmt_num(sb.get('protectionDemandBase'), 1)} / {_fmt_num(sb.get('protectionDemandHigh'), 1)}** đv; "
                f"tổng nguồn cung (tồn + chờ về) = **{_fmt_num(sb.get('totalSupply'))}** đv; "
                f"độ phủ **{sb.get('coverageWeeks') if sb.get('coverageWeeks') is not None else '—'} tuần** (rủi ro thiếu hàng: **{sb.get('stockoutRisk', '—')}**)."
            ),
            (
                f"- **Phương án nhập hàng:** A = {_fmt_num(sugg.get('A', 0))}, B = {_fmt_num(sugg.get('B', 0))}, "
                f"**C (đề xuất) = {_fmt_num(sugg.get('C', 0))} đv** (dự trù **{_fmt_money(sb.get('budgetC'))}**). {sb.get('policyComparisonNote', '')}"
            ),
            f"- **Cấu trúc hạn dùng FEFO:** {ex.get('summary', '—')}",
        ]
        if risky_lots:
            lines.append(f"- **Lô cần ưu tiên theo dõi ({len(risky_lots)}/{len(lots)} lô):**")
            for lot in risky_lots[:4]:
                lines.append(
                    f"  • `{lot['code']}`: tồn {_fmt_num(lot['quantity'])}, HSD `{lot['expiry']}` (còn {lot['remaining']} ngày), "
                    f"tồn dư dự kiến {_fmt_num(lot.get('risk'))} đv ({_fmt_money(lot.get('value'))}) — *{lot['status']}*."
                )
        recs = deep.get("recommendations") or []
        if recs:
            lines.append("- **Khuyến nghị hành động:**")
            for rec in recs[:3]:
                lines.append(f"  • **{rec['title']}:** {rec['detail']}")
        return "\n".join(line for line in lines if line), [
            "Tóm tắt ngân sách dự trù kỳ này",
            "Lô nào có nguy cơ hết hạn cao nhất?",
            "So sánh phương án nhập hàng A, B, C",
        ]

    # 2. Hỏi về ngân sách / kinh phí / tiết kiệm
    if any(kw in norm for kw in ("ngan sach", "kinh phi", "chi phi", "tien", "tiet kiem", "budget")):
        lines = [
            f"**Tổng hợp dự trù kinh phí kỳ tới (tuần bắt đầu {overview['start']}):**",
            f"- **Phương án A (thủ công 4 tuần):** {_fmt_money(budget['budgetA'])}",
            f"- **Phương án B (ML chưa xét hạn):** {_fmt_money(budget['budgetB'])}",
            f"- **Phương án C (đề xuất ML + FEFO):** **{_fmt_money(budget['budgetC'])}**",
            f"- **Chênh lệch tiết kiệm C so với A:** **{_fmt_money(budget['savingVsA'])}**",
            f"- **Tổng giá trị tồn kho khả dụng hiện tại:** {_fmt_money(budget['totalStockValue'])}",
        ]
        if order_items:
            lines.append("- **Các mã chiếm tỷ trọng dự trù C lớn nhất:**")
            for it in order_items[:4]:
                lines.append(f"  • `{it['code']}` ({it['name']}): nhập **{_fmt_num(it['suggestedC'])}** đv ≈ **{_fmt_money(it['budgetC'])}**")
        return "\n".join(lines), [
            "Lô nào có nguy cơ hết hạn cao nhất?",
            "Vật tư nào cần ưu tiên đặt hàng ngay?",
            f"Phân tích chi tiết mã {order_items[0]['code']}" if order_items else "So sánh phương án A, B, C",
        ]

    # 3. Hỏi về hết hạn / cận hạn / rủi ro / tồn dư / lô
    if any(kw in norm for kw in ("het han", "can han", "rui ro", "ton du", "lo nao", "canh bao", "fefo", "hsd")):
        if not risky_items:
            return (
                "**Tình trạng hạn dùng:** Không có lô cận hạn hoặc nguy cơ tồn dư hết hạn theo kịch bản cơ sở.",
                ["Tóm tắt ngân sách dự trù kỳ này", "Vật tư nào cần ưu tiên đặt hàng ngay?"],
            )
        lines = [
            f"**Cảnh báo nguy cơ hết hạn & lô cận hạn ({len(risky_items)}/{len(items)} mã):**",
            f"- Tổng lượng nguy cơ hết hạn (kịch bản cơ sở): **{_fmt_num(total_risk_qty)} đv** · Giá trị ước tính: **{_fmt_money(total_risk_loss)}**.",
        ]
        for it in risky_items[:5]:
            lines.append(
                f"- `{it['code']}` ({it['name']}): **{it['alerts']}** lô cận hạn, tồn dư dự kiến **{_fmt_num(it['risk'])} đv** "
                f"(kịch bản thấp: {_fmt_num(it['riskLow'])} đv), giá trị nguy cơ **{_fmt_money(it['loss'])}**."
            )
        lines.append("- **Khuyến nghị:** Ưu tiên xuất theo nguyên tắc **FEFO** (hạn gần xuất trước) và kiểm tra mục **Cảnh báo hạn dùng** để xem lịch trình tiêu thụ từng tuần.")
        return "\n".join(lines), [
            f"Phân tích chi tiết mã {risky_items[0]['code']}",
            "Tóm tắt ngân sách dự trù kỳ này",
            "So sánh phương án nhập hàng A, B, C",
        ]

    # 4. Hỏi về gợi ý nhập hàng / đặt hàng / ưu tiên mua / so sánh A B C
    if any(kw in norm for kw in ("nhap hang", "dat hang", "goi y", "mua", "phuong an", "so sanh", "a b c", "a/b/c")):
        lines = [
            "**So sánh 3 phương án và gợi ý nhập hàng kỳ tới:**",
            "- **Phương án A:** Tính theo trung bình 4 tuần thủ công.",
            "- **Phương án B:** Dự báo Random Forest nhưng chưa xét tồn dư hết hạn của lô hiện có.",
            "- **Phương án C (khuyến nghị):** Dự báo Random Forest kết hợp cấp phát **FEFO**, chọn mức đặt nhỏ nhất hợp quy cách & MOQ để đạt mục tiêu đáp ứng đồng thời giảm giá trị hết hạn.",
        ]
        if order_items:
            lines.append(f"- **Danh sách {len(order_items)} mã đề xuất nhập theo phương án C:**")
            for it in order_items[:6]:
                cov = f"{it['coverage']:.1f} tuần" if it.get("coverage") is not None else "—"
                lines.append(
                    f"  • `{it['code']}` ({it['name']}): đề xuất **{_fmt_num(it['suggestedC'])} đv** "
                    f"(A: {_fmt_num(it['suggestedA'])}, B: {_fmt_num(it['suggestedB'])}) · độ phủ {cov} · dự trù **{_fmt_money(it['budgetC'])}**"
                )
        else:
            lines.append("- Hiện **chưa có mã nào cần đặt hàng bổ sung** trong tuần này (tồn khả dụng đã đủ phủ kỳ bảo vệ).")
        return "\n".join(lines), [
            "Tóm tắt ngân sách dự trù kỳ này",
            "Lô nào có nguy cơ hết hạn cao nhất?",
            f"Phân tích chi tiết mã {order_items[0]['code']}" if order_items else "Tổng quan kho hiện tại",
        ]

    # 5. Giải thích phương pháp / mô hình / thuật ngữ nghiên cứu
    if any(kw in norm for kw in ("random forest", "mo hinh", "adi", "cv2", "sus", "kich ban", "kiem dinh", "wape", "mae", "cach dung", "huong dan")):
        return (
            "**Giải thích nhanh phương pháp của hệ thống:**\n"
            "- **Dự báo 3 kịch bản (Thấp / Cơ sở / Cao):** Huấn luyện mô hình **Random Forest** trên lịch sử nhu cầu (có đặc trưng mùa vụ & lịch lễ/Tết Việt Nam), kết hợp phần dư kiểm định để tạo dải dự báo thận trọng.\n"
            "- **Phân nhóm nhu cầu (ADI / CV²):** Phân loại vật tư theo tần suất phát sinh nhu cầu (`ADI`) và độ biến động (`CV²`) để đối chiếu hiệu năng dự báo (Bảng 15.1 & 15.4).\n"
            "- **Cấp phát FEFO:** Các lô có hạn dùng gần nhất được xuất trước; lô hết hạn trước đầu tuần sẽ bị loại khỏi tồn khả dụng để tính đúng nguy cơ tồn dư.\n"
            "- **Lưu ý:** Hệ thống chỉ hỗ trợ ra quyết định; quyết định cuối cùng do cán bộ có thẩm quyền rà soát và phê duyệt.",
            [
                "Tóm tắt ngân sách dự trù kỳ này",
                "Lô nào có nguy cơ hết hạn cao nhất?",
                "So sánh phương án nhập hàng A, B, C",
            ],
        )

    # 6. Mặc định: Tóm tắt phân tích chuyên sâu toàn kho + hướng dẫn hỏi tiếp
    exec_ana = overview.get("executiveAnalysis") or {}
    lines = [
        f"**Báo cáo nhanh kho `{overview.get('datasetName') or 'hiện tại'}` ({len(items)} mã, tuần {overview['start']}):**",
        f"- **Điểm sức khỏe kho:** **{exec_ana.get('healthScore', '—')}/100** (*{exec_ana.get('healthLabel', '—')}*)",
        f"- **Tổng giá trị tồn kho:** {_fmt_money(budget['totalStockValue'])} · **Dự trù PA C:** **{_fmt_money(budget['budgetC'])}** (chênh lệch so với PA A: **{_fmt_money(budget['savingVsA'])}**)",
    ]
    for ins in (exec_ana.get("keyInsights") or [])[:3]:
        lines.append(f"- {ins}")
    p_actions = exec_ana.get("priorityActions") or []
    if p_actions:
        lines.append("- **Hành động ưu tiên ngay:**")
        for act in p_actions[:3]:
            lines.append(f"  • `{act['code']}` — **{act['title']}**: {act['detail']}")
    lines.extend([
        "",
        'Bạn có thể hỏi sâu theo **mã vật tư** (ví dụ: *"Phân tích chi tiết mã VT01"*), hoặc chọn một gợi ý bên dưới.',
    ])
    sample_code = selected_item or (items[0]["code"] if items else None)
    next_suggestions = [
        "Lô nào có nguy cơ hết hạn cao nhất?",
        "Vật tư nào cần ưu tiên đặt hàng ngay?",
        "Tóm tắt ngân sách dự trù kỳ này",
    ]
    if sample_code:
        next_suggestions.insert(0, f"Phân tích chi tiết mã {sample_code}")
    return "\n".join(lines), next_suggestions[:4]

def status(settings: AppSettings) -> dict:
    configured = bool(settings.gemini_api_key)
    return {
        "geminiConfigured": configured,
        "mode": "gemini" if configured else "local",
        "model": settings.gemini_model if configured else "local-rules",
    }

def chat(
    *,
    message: str,
    dataset: str,
    selected_item: str | None,
    current_route: str | None,
    configurations: dict[str, Settings],
    history: list[dict],
    settings: AppSettings,
    app_db: AppDatabase,
) -> dict:
    overview = planning.overview(dataset, configurations, app_db=app_db)
    items = overview["items"]
    target_item = _extract_item_code(message, items, selected_item) or (
        selected_item if selected_item and any(it["code"] == selected_item for it in items) else None
    )

    detail = None
    if target_item:
        try:
            detail = planning.item_detail(dataset, target_item, configurations.get(target_item), app_db=app_db)
        except NotFound:
            detail = None

    context_text = _build_context_text(overview, dataset, target_item, detail, current_route)

    if settings.gemini_api_key:
        try:
            reply = _call_gemini(
                api_key=settings.gemini_api_key,
                model=settings.gemini_model,
                context_text=context_text,
                message=message,
                history=history,
            )
            next_sugg = list(DEFAULT_SUGGESTIONS)
            if target_item:
                next_sugg[2] = f"Chi tiết các lô sắp hết hạn của {target_item}"
            return {
                "reply": reply,
                "mode": "gemini",
                "model": settings.gemini_model,
                "dataset": dataset,
                "selectedItem": target_item,
                "suggestions": next_sugg,
                "fallbackReason": None,
            }
        except (urlerror.HTTPError, urlerror.URLError, TimeoutError, ValueError, OSError) as exc:
            logger.warning("Gemini API call failed; falling back to local assistant: %s", exc)
            reply, next_sugg = _local_answer(message, overview, target_item, detail)
            return {
                "reply": reply,
                "mode": "local",
                "model": "local-rules",
                "dataset": dataset,
                "selectedItem": target_item,
                "suggestions": next_sugg,
                "fallbackReason": "Không gọi được Gemini API lúc này nên hệ thống đã tự động chuyển sang Trợ lý nội bộ.",
            }

    reply, next_sugg = _local_answer(message, overview, target_item, detail)
    return {
        "reply": reply,
        "mode": "local",
        "model": "local-rules",
        "dataset": dataset,
        "selectedItem": target_item,
        "suggestions": next_sugg,
        "fallbackReason": None,
    }
