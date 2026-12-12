"""Xuất báo cáo nghiên cứu Excel (Bảng 15.1–15.6) và Phiếu đề xuất nhập hàng / cảnh báo PDF."""

from __future__ import annotations

from datetime import datetime
from io import BytesIO
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from backend.application import datasets, planning, usability
from backend.application.contracts import Settings
from backend.infrastructure.app_db import AppDatabase
from config import MIN_TEST_WEEKS
from forecasting.evaluation import classify_demand_profile

HEADER_FILL = PatternFill("solid", fgColor="C6EFCE")
HEADER_FONT = Font(bold=True, color="1C3D1F")
TITLE_FONT = Font(bold=True, size=12, color="1F2D3D")
THIN_BORDER = Border(
    left=Side(style="thin", color="D7E3D9"),
    right=Side(style="thin", color="D7E3D9"),
    top=Side(style="thin", color="D7E3D9"),
    bottom=Side(style="thin", color="D7E3D9"),
)


_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _safe_excel_cell(value):
    """Chống Spreadsheet Formula Injection cho chuỗi nhập từ người dùng nhưng giữ nguyên số."""
    if isinstance(value, str) and value and value[0] in _FORMULA_PREFIXES:
        return "'" + value
    return value


def _write_sheet(wb: openpyxl.Workbook, title: str, heading: str, headers: list[str], rows: list[list]) -> None:
    ws = wb.create_sheet(title)
    ws.append([_safe_excel_cell(heading)])
    ws["A1"].font = TITLE_FONT
    ws.append([])
    ws.append([_safe_excel_cell(h) for h in headers])
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=3, column=col_idx)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(vertical="center", horizontal="center", wrap_text=True)
        cell.border = THIN_BORDER
    for row in rows:
        ws.append([_safe_excel_cell(v) for v in row])
        for col_idx in range(1, len(headers) + 1):
            ws.cell(row=ws.max_row, column=col_idx).border = THIN_BORDER
    for col in ws.columns:
        width = max(len(str(cell.value or "")) for cell in col[2:]) if len(col) > 2 else 14
        ws.column_dimensions[col[0].column_letter].width = min(42, max(12, width + 3))


def build_research_excel(
    identifier: str,
    configurations: dict[str, Settings] | None = None,
    periods: int = MIN_TEST_WEEKS,
    app_db: AppDatabase | None = None,
) -> bytes:
    """Xuất tệp .xlsx gồm 6 sheet tương ứng Bảng 15.1 → 15.6 trong Đề cương NCKH."""
    configurations = configurations or {}
    weeks, demand, lots, lifecycle = datasets.get_dataset_with_lifecycle(identifier, app_db)
    meta = datasets.get_metadata(identifier, app_db)

    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    rows_15_1 = []
    rows_15_3 = []
    rows_15_4 = []
    rows_15_5 = []
    rows_15_6 = []

    for code, series in demand.items():
        stock = lots[code]
        lc = lifecycle[code]
        cfg = configurations.get(code, planning.default_settings(stock, identifier, code, app_db))
        name = datasets.item_name(identifier, code, app_db)
        detail = planning.item_detail(identifier, code, cfg, app_db)

        for lot in detail["lots"]:
            trio = (
                f"{lot['riskLow']} / {lot['risk']} / {lot['riskHigh']}"
                if lot["risk"] is not None
                else "Chưa đủ cơ sở"
            )
            rows_15_5.append([
                f"{code} – {lot['code']}",
                lot["expiry"].isoformat(),
                lot["quantity"],
                trio,
                round(lot["value"], 0) if lot["value"] is not None else "—",
                f"{lot['status']} – {lot['reason']}",
            ])

        if lc["observedWeeks"] < 52:
            rows_15_1.append([
                f"{code} ({name}) · QC {cfg.pack}",
                lc["observedWeeks"],
                f"Khởi tạo ({detail['predictions'][0]:.1f}/tuần)",
                "— / —",
                "Vật tư mới (<52t)",
                len(stock),
                "—",
                "Loại trừ khỏi kiểm định ML (Mục 14.3)",
            ])
            continue

        profile = classify_demand_profile(series)
        eval_res = planning.evaluate(identifier, code, periods, tune=False, app_db=app_db)
        sim_res = planning.simulation(identifier, code, cfg, periods, opening=100, app_db=app_db)

        expired_count = sum(1 for l in detail["lots"] if l["remaining"] <= 0 or (l["risk"] or 0) > 0)
        expired_pct = f"{expired_count} ({100.0 * expired_count / len(stock):.1f}%)" if stock else "0 (0%)"
        adi_cv = f"{profile['averageDemandInterval']} / {profile['positiveDemandCvSquared']}"
        rows_15_1.append([
            f"{code} ({name}) · QC {cfg.pack}",
            len(series),
            f"{profile['mean']} ({profile['sd']})",
            adi_cv,
            profile["demandGroup"],
            len(stock),
            expired_pct,
            f"{len(meta.get('stockoutWeeks', {}).get(code, []))} tuần hết hàng",
        ])

        best_base = eval_res["baseline"]
        ci_text = f"{eval_res['difference']:.2f} ({eval_res['low']:.2f} đến {eval_res['high']:.2f})"
        for m in eval_res["metrics"]:
            rows_15_3.append([
                f"{code} · {name}",
                m["Mô hình"],
                round(m["MAE"], 2),
                round(m["WAPE (%)"], 2) if m["WAPE (%)"] is not None else "—",
                round(m["Bias"], 2),
                ci_text if m["Mô hình"] == "Random Forest" else ("Đối chứng tốt nhất" if m["Mô hình"] == best_base else "—"),
            ])

        for sg in eval_res["subgroups"]:
            base_col = [k for k in sg if k.startswith("WAPE ") and k != "WAPE RF (%)"][0]
            rows_15_4.append([
                f"{code} · {profile['demandGroup']} · {sg['Nhóm giai đoạn']}",
                sg["Số tuần"],
                sg["WAPE RF (%)"] if sg["WAPE RF (%)"] is not None else "—",
                sg[base_col] if sg[base_col] is not None else "—",
                sg["Nhận xét"],
            ])

        for srow in sim_res:
            rows_15_6.append([
                f"{code} · {name}",
                srow["Phương án"],
                round(srow["Giá trị hết hạn (₫)"], 0),
                srow["Đáp ứng (%)"] if srow["Đáp ứng (%)"] is not None else "—",
                srow["Tuần thiếu"],
                srow["Tồn cuối tuần bình quân (đv)"],
                round(srow["Giảm chi phí hết hạn so với A (₫)"], 0),
            ])

    _write_sheet(
        wb, "Bang_15_1_DacDiem",
        "Bảng 15.1. Đặc điểm nhu cầu và tồn kho của các mã vật tư nghiên cứu",
        ["Mã vật tư (quy cách)", "Số tuần", "Nhu cầu/tuần TB (SD)", "ADI / CV²", "Nhóm nhu cầu", "Số lô", "Lô hết hạn/nguy cơ, n (%)", "Ghi chú dữ liệu"],
        rows_15_1,
    )

    q_rows = meta.get("qualityTable") or [
        {"Tiêu chí kiểm tra": "Kiểm tra chuỗi tuần & lô (2 bảng CSV)", "Số bản ghi/tuần – mã": len(weeks) * len(demand), "Đạt, n (%)": "100%", "Xử lý": "Dữ liệu đầu vào 2 bảng đã hợp lệ (nạp Excel 5 bảng để có kiểm tra kiểm kê & khớp lô đầy đủ)."}
    ]
    _write_sheet(
        wb, "Bang_15_2_ChatLuong",
        "Bảng 15.2. Kết quả chuẩn hóa và kiểm tra chất lượng dữ liệu theo lô",
        ["Tiêu chí kiểm tra", "Số bản ghi/tuần – mã", "Đạt, n (%)", "Xử lý"],
        [[r["Tiêu chí kiểm tra"], r["Số bản ghi/tuần – mã"], r["Đạt, n (%)"], r["Xử lý"]] for r in q_rows],
    )

    _write_sheet(
        wb, "Bang_15_3_DuBao",
        f"Bảng 15.3. Độ chính xác dự báo nhu cầu tuần trên tập kiểm tra ({periods} tuần cuối)",
        ["Mã vật tư", "Phương pháp", "MAE", "WAPE (%)", "Bias", "Chênh MAE RF vs đối chứng tốt nhất (KTC 95%)"],
        rows_15_3,
    )

    _write_sheet(
        wb, "Bang_15_4_NhomNhuCau",
        "Bảng 15.4. Hiệu năng theo nhóm nhu cầu và giai đoạn (tuần thường vs tuần lễ, Tết)",
        ["Nhóm", "Số tuần", "WAPE RF (%)", "WAPE đối chứng (%)", "Nhận xét"],
        rows_15_4,
    )

    _write_sheet(
        wb, "Bang_15_5_TonDu3KichBan",
        "Bảng 15.5. Ước tính tồn dư theo lô tại hạn dùng theo 3 kịch bản (Thấp / Cơ sở / Cao)",
        ["Mã – Số lô", "Hạn dùng", "Tồn hiện tại", "Tồn dư ước tính (Thấp/Cơ sở/Cao)", "Giá trị (₫)", "Mức cảnh báo – Lý do"],
        rows_15_5,
    )

    _write_sheet(
        wb, "Bang_15_6_MoPhongABC",
        f"Bảng 15.6. So sánh ba phương án nhập hàng A/B/C qua mô phỏng FEFO ({periods} tuần)",
        ["Mã vật tư", "Phương án", "Giá trị hết hạn (₫)", "Tỷ lệ đáp ứng (%)", "Số tuần thiếu", "Tồn bình quân (đv)", "Giảm chi phí hết hạn so với A (₫)"],
        rows_15_6,
    )

    if app_db is not None:
        sus = usability.summary_table_15_7(app_db)
        _write_sheet(
            wb, "Bang_15_7_ThuNghiemSUS",
            f"Bảng 15.7. Kết quả thử nghiệm dashboard với cán bộ kho (n = {sus['count']})",
            ["Chỉ số", "Kết quả", "Ghi chú"],
            [[r["Chỉ số"], r["Kết quả"], r["Ghi chú"]] for r in sus["table"]],
        )

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _register_vn_font() -> tuple[str, str]:
    candidates = [
        (Path("C:/Windows/Fonts/arial.ttf"), Path("C:/Windows/Fonts/arialbd.ttf"), "VNArial"),
        (Path("C:/Windows/Fonts/segoeui.ttf"), Path("C:/Windows/Fonts/segoeuib.ttf"), "VNSegoe"),
        (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"), "VNDejaVu"),
    ]
    for regular, bold, name in candidates:
        if regular.is_file():
            if name not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont(name, str(regular)))
                if bold.is_file():
                    pdfmetrics.registerFont(TTFont(name + "-Bold", str(bold)))
            return name, (name + "-Bold" if bold.is_file() else name)
    return "Helvetica", "Helvetica-Bold"


def build_order_pdf(
    identifier: str,
    configurations: dict[str, Settings] | None = None,
    app_db: AppDatabase | None = None,
) -> bytes:
    """Xuất phiếu báo cáo cảnh báo hạn dùng & gợi ý nhập hàng PDF tiếng Việt để in ký duyệt."""
    configurations = configurations or {}
    font_reg, font_bold = _register_vn_font()
    ov = planning.overview(identifier, configurations, app_db)
    weeks, demand, lots = datasets.get_dataset(identifier, app_db)

    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=15 * mm)
    base_styles = getSampleStyleSheet()
    title_style = ParagraphStyle("VNTitle", parent=base_styles["Heading1"], fontName=font_bold, fontSize=14, leading=18, textColor=colors.HexColor("#1f2d3d"))
    h2_style = ParagraphStyle("VNH2", parent=base_styles["Heading2"], fontName=font_bold, fontSize=11, leading=15, spaceBefore=8, spaceAfter=4, textColor=colors.HexColor("#1c3d1f"))
    body_style = ParagraphStyle("VNBody", parent=base_styles["Normal"], fontName=font_reg, fontSize=9, leading=13)
    cell_style = ParagraphStyle("VNCell", parent=body_style, fontSize=8, leading=10.5)

    sys_cfg = app_db.get_system_settings() if app_db is not None else {}
    unit_name = sys_cfg.get("unitName", "Cơ sở Y tế · Hệ thống Dự trù Vật tư Tiêu hao")
    dept_name = sys_cfg.get("departmentName", "Khoa Dược / Phòng Vật tư – Thiết bị Y tế")
    budget = ov["budgetSummary"]

    story = [
        Paragraph(f"<b>{unit_name}</b> · {dept_name}", body_style),
        Spacer(1, 3),
        Paragraph("PHIẾU RÀ SOÁT CẢNH BÁO HẠN DÙNG & DỰ TRÙ KINH PHÍ NHẬP VẬT TƯ TIÊU HAO", title_style),
        Paragraph(
            f"Bộ dữ liệu: <b>{ov.get('datasetName') or sys_cfg.get('defaultDatasetLabel', 'Kho chuẩn · Chu kỳ 2026')}</b> · "
            f"Chốt dữ liệu đến: <b>{ov['end'].strftime('%d/%m/%Y')}</b> · "
            f"Xuất lúc: {datetime.now().strftime('%d/%m/%Y %H:%M')}",
            body_style,
        ),
        Paragraph(
            f"Dự trù kinh phí kỳ tới: PA A = <b>{budget['budgetA']:,.0f} ₫</b> · "
            f"PA B = <b>{budget['budgetB']:,.0f} ₫</b> · "
            f"<b>PA C (Khuyến nghị) = {budget['budgetC']:,.0f} ₫</b> "
            f"(Chênh lệch so với PA A: {budget['savingVsA']:+,.0f} ₫)",
            body_style,
        ),
        Spacer(1, 6),
        Paragraph("1. Tổng hợp đề xuất nhập hàng kỳ tới (Phương án A / B / C)", h2_style),
    ]

    order_rows = [[
        Paragraph("<b>Mã / Vật tư</b>", cell_style),
        Paragraph("<b>Tồn khả dụng</b>", cell_style),
        Paragraph("<b>Chờ về</b>", cell_style),
        Paragraph("<b>Dự báo tuần tới</b>", cell_style),
        Paragraph("<b>PA A</b>", cell_style),
        Paragraph("<b>PA B</b>", cell_style),
        Paragraph("<b>PA C (Khuyến nghị)</b>", cell_style),
    ]]
    alert_rows = [[
        Paragraph("<b>Mã – Lô</b>", cell_style),
        Paragraph("<b>Hạn dùng</b>", cell_style),
        Paragraph("<b>Tồn</b>", cell_style),
        Paragraph("<b>Tồn dư (T/CS/C)</b>", cell_style),
        Paragraph("<b>Giá trị (₫)</b>", cell_style),
        Paragraph("<b>Mức cảnh báo & Lý do</b>", cell_style),
    ]]

    for code in demand:
        stock = lots[code]
        cfg = configurations.get(code, planning.default_settings(stock, identifier, code, app_db))
        d = planning.item_detail(identifier, code, cfg, app_db)
        order_rows.append([
            Paragraph(f"<b>{code}</b><br/>{d['name']}", cell_style),
            f"{d['available']:,}",
            f"{d['pendingInbound']:,}",
            f"{d['predictions'][0]:.1f}",
            f"{d['suggestions']['A']:,}",
            f"{d['suggestions']['B']:,}",
            f"{d['suggestions']['C']:,}",
        ])
        for lot in d["lots"]:
            if lot["status"] in ("Quá hạn", "Cao", "Trung bình"):
                trio = f"{lot['riskLow']}/{lot['risk']}/{lot['riskHigh']}" if lot["risk"] is not None else "—"
                val = f"{lot['value']:,.0f}" if lot["value"] is not None else "—"
                alert_rows.append([
                    Paragraph(f"{code}<br/>{lot['code']}", cell_style),
                    lot["expiry"].strftime("%d/%m/%Y"),
                    f"{lot['quantity']:,}",
                    trio,
                    val,
                    Paragraph(f"<b>{lot['status']}</b>: {lot['reason']}", cell_style),
                ])

    tbl_style = TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#c6efce")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#1c3d1f")),
        ("FONTNAME", (0, 0), (-1, -1), font_reg),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5cc")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ])

    t1 = Table(order_rows, colWidths=[50 * mm, 21 * mm, 18 * mm, 24 * mm, 18 * mm, 18 * mm, 31 * mm])
    t1.setStyle(tbl_style)
    story.append(t1)

    story.append(Spacer(1, 6))
    story.append(Paragraph("2. Danh sách lô cảnh báo hạn dùng & tồn dư dự kiến (Bảng 15.5)", h2_style))
    if len(alert_rows) > 1:
        t2 = Table(alert_rows, colWidths=[28 * mm, 21 * mm, 16 * mm, 24 * mm, 24 * mm, 67 * mm])
        t2.setStyle(TableStyle([
            *tbl_style.getCommands(),
            ("ALIGN", (5, 1), (5, -1), "LEFT"),
        ]))
        story.append(t2)
    else:
        story.append(Paragraph("Không có lô ở mức cảnh báo Cao/Trung bình/Quá hạn trong kỳ kế hoạch.", body_style))

    story.append(Spacer(1, 8))
    story.append(Paragraph(
        "<i>Ghi chú: Hệ thống chỉ hỗ trợ ra quyết định; mọi đề xuất nhập hàng, điều chuyển hoặc xử lý lô đều do cán bộ kho "
        "và người có thẩm quyền rà soát, phê duyệt. Cảnh báo tồn dư không đồng nghĩa phải loại bỏ lô hay tăng sử dụng không cần thiết.</i>",
        body_style,
    ))
    story.append(Spacer(1, 14))
    sign_tbl = Table(
        [
            [Paragraph("<b>Người lập / Cán bộ kho</b><br/><i>(Ký, ghi rõ họ tên)</i>", cell_style),
             Paragraph("<b>Trưởng khoa Dược / Phòng Vật tư</b><br/><i>(Ký duyệt)</i>", cell_style)],
        ],
        colWidths=[90 * mm, 90 * mm],
    )
    sign_tbl.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER")]))
    story.append(sign_tbl)

    doc.build(story)
    return buf.getvalue()
