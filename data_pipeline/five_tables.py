"""Chuẩn hóa dữ liệu tồn kho theo lô 5 bảng (Phụ lục 2A) và kiểm tra chất lượng (Bảng 15.2)."""

from __future__ import annotations

from collections import defaultdict
import csv
from datetime import date, datetime, timedelta
from io import BytesIO, StringIO
from math import ceil, sin
from random import Random
import unicodedata

import openpyxl

from config import WEEK

VALID_TX_TYPES = {
    "nhap": "nhập",
    "xuat su dung": "xuất sử dụng",
    "dieu chuyen": "điều chuyển",
    "hoan tra": "hoàn trả",
    "huy": "hủy",
    "dieu chinh": "điều chỉnh",
}

SHEET_ALIASES = {
    "danh_muc": ("danhmucvattu", "danh_muc_vat_tu", "danhmuc", "vat_tu", "items", "catalog"),
    "lo": ("lo", "lots", "danhsachlo", "so_lo"),
    "giao_dich": ("giaodich", "giao_dich", "transactions", "xuatnhap"),
    "kiem_ke": ("kiemke", "kiem_ke", "stocktake", "inventory_check"),
    "don_dat_hang": ("dondathang", "don_dat_hang", "orders", "purchase_orders"),
}


def _norm(text: str) -> str:
    raw = unicodedata.normalize("NFD", str(text or "").strip().lower())
    cleaned = "".join(ch for ch in raw if unicodedata.category(ch) != "Mn")
    return cleaned.replace("đ", "d").replace(" ", "").replace("-", "_")


def _norm_tx(text: str) -> str | None:
    raw = unicodedata.normalize("NFD", str(text or "").strip().lower())
    cleaned = "".join(ch for ch in raw if unicodedata.category(ch) != "Mn").replace("đ", "d")
    cleaned = " ".join(cleaned.replace("_", " ").split())
    return VALID_TX_TYPES.get(cleaned)


def _to_date(value) -> date | None:
    if value is None or str(value).strip() == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(text[:10], fmt).date()
        except ValueError:
            continue
    return None


def _to_float(value, default: float | None = None) -> float | None:
    if value is None or str(value).strip() == "":
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _sheet_rows(ws) -> list[dict]:
    iterator = ws.iter_rows(values_only=True)
    header_row = next(iterator, None)
    if not header_row:
        return []
    headers = [_norm(h) for h in header_row]
    rows = []
    for raw in iterator:
        if raw is None or all(cell is None or str(cell).strip() == "" for cell in raw):
            continue
        rows.append({headers[i]: raw[i] if i < len(raw) else None for i in range(len(headers)) if headers[i]})
    return rows


def _locate_sheet(wb, key: str):
    aliases = set(SHEET_ALIASES[key])
    for name in wb.sheetnames:
        if _norm(name) in aliases:
            return wb[name]
    return None


def _require_columns(rows: list[dict], required: tuple[str, ...], sheet_label: str) -> None:
    if not rows:
        return
    present = set(rows[0].keys())
    missing = [col for col in required if col not in present]
    if missing:
        raise ValueError(f"Bảng '{sheet_label}' thiếu cột: {', '.join(missing)}.")


def parse_five_table_excel(content: bytes) -> dict:
    """Đọc tệp Excel 5 bảng chuẩn hóa (Phụ lục 2A), kiểm tra chất lượng (Bảng 15.2) và xuất CSV chuẩn."""
    try:
        wb = openpyxl.load_workbook(BytesIO(content), data_only=True)
    except Exception as error:
        raise ValueError(f"Không đọc được tệp Excel (.xlsx): {error}") from error

    ws_cat = _locate_sheet(wb, "danh_muc")
    ws_lot = _locate_sheet(wb, "lo")
    ws_tx = _locate_sheet(wb, "giao_dich")
    ws_kk = _locate_sheet(wb, "kiem_ke")
    ws_po = _locate_sheet(wb, "don_dat_hang")

    if not ws_cat or not ws_lot or not ws_tx:
        raise ValueError(
            "Tệp Excel cần ít nhất 3 sheet bắt buộc (DanhMucVatTu, Lo, GiaoDich) "
            "và 2 sheet tùy chọn/đầy đủ (KiemKe, DonDatHang) theo Phụ lục 2A."
        )

    cat_rows = _sheet_rows(ws_cat)
    lot_rows = _sheet_rows(ws_lot)
    tx_rows = _sheet_rows(ws_tx)
    kk_rows = _sheet_rows(ws_kk) if ws_kk else []
    po_rows = _sheet_rows(ws_po) if ws_po else []

    _require_columns(cat_rows, ("ma_vt", "ten_vt", "quy_cach", "don_vi_chuan", "he_so_quy_doi", "don_gia"), "Danh mục vật tư")
    _require_columns(lot_rows, ("ma_vt", "so_lo", "han_dung", "ngay_nhap", "sl_nhap", "don_gia_lo"), "Lô")
    _require_columns(tx_rows, ("ngay", "ma_vt", "so_lo", "loai_gd", "so_luong"), "Giao dịch")
    if kk_rows:
        _require_columns(kk_rows, ("ngay_kk", "ma_vt", "so_lo", "sl_thuc_te"), "Kiểm kê")
    if po_rows:
        _require_columns(po_rows, ("ngay_dat", "ma_vt", "sl_dat"), "Đơn đặt hàng")

    if not cat_rows or not lot_rows or not tx_rows:
        raise ValueError("Các bảng Danh mục vật tư, Lô và Giao dịch không được để trống.")

    discrepancies: list[dict] = []

    # 1. Danh mục vật tư
    items_meta: dict[str, dict] = {}
    for idx, row in enumerate(cat_rows, start=2):
        code = str(row.get("ma_vt") or "").strip()
        if not code:
            continue
        if code in items_meta:
            discrepancies.append({"bang": "Danh mục", "dong": idx, "ma_vt": code, "ly_do": "Trùng mã vật tư (bỏ qua dòng trùng)."})
            continue
        conv = _to_float(row.get("he_so_quy_doi"), 1.0)
        if conv is None or conv <= 0:
            raise ValueError(f"Hệ số quy đổi phải > 0 tại dòng {idx} ({code}).")
        pack = max(1, int(round(_to_float(row.get("quy_cach"), 1.0) or 1)))
        cost = max(0.0, _to_float(row.get("don_gia"), 0.0) or 0.0)
        moq = max(0, int(round(_to_float(row.get("luong_dat_toi_thieu"), 0.0) or 0)))
        items_meta[code] = {
            "name": str(row.get("ten_vt") or code).strip(),
            "pack": pack,
            "unit": str(row.get("don_vi_chuan") or "đơn vị").strip(),
            "conversion": conv,
            "cost": cost,
            "moq": moq,
        }

    if not items_meta:
        raise ValueError("Bảng Danh mục vật tư không có mã hợp lệ.")

    # 2. Lô — kiểm tra hạn dùng hợp lệ (han_dung > ngay_nhap)
    lots_info: dict[tuple[str, str], dict] = {}
    lots_total = 0
    lots_valid_expiry = 0
    for idx, row in enumerate(lot_rows, start=2):
        code = str(row.get("ma_vt") or "").strip()
        lot_no = str(row.get("so_lo") or "").strip()
        if not code or not lot_no or code not in items_meta:
            continue
        lots_total += 1
        ngay_nhap = _to_date(row.get("ngay_nhap"))
        han_dung = _to_date(row.get("han_dung"))
        sl_nhap = _to_float(row.get("sl_nhap"), 0.0)
        don_gia = _to_float(row.get("don_gia_lo"), items_meta[code]["cost"])
        if (code, lot_no) in lots_info:
            discrepancies.append({"bang": "Lô", "dong": idx, "ma_vt": code, "so_lo": lot_no, "ly_do": "Trùng khóa (ma_vt, so_lo)."})
            continue
        if ngay_nhap is None or han_dung is None or han_dung <= ngay_nhap or sl_nhap is None or sl_nhap < 0:
            discrepancies.append({
                "bang": "Lô", "dong": idx, "ma_vt": code, "so_lo": lot_no,
                "ly_do": "Hạn dùng thiếu/không lớn hơn ngày nhập hoặc số lượng âm (loại khỏi phân tích tồn dư).",
            })
            continue
        lots_valid_expiry += 1
        conv = items_meta[code]["conversion"]
        lots_info[(code, lot_no)] = {
            "code": lot_no,
            "item": code,
            "expiry": han_dung,
            "received": ngay_nhap,
            "initial_qty": int(round(sl_nhap * conv)),
            "cost": float(don_gia or items_meta[code]["cost"]),
        }

    # 3. Giao dịch — kiểm tra khớp lô & ngày xuất >= ngày nhập & tách xuất sử dụng
    parsed_tx = []
    outbound_total = 0
    outbound_matched = 0
    for idx, row in enumerate(tx_rows, start=2):
        tx_date = _to_date(row.get("ngay"))
        code = str(row.get("ma_vt") or "").strip()
        lot_no = str(row.get("so_lo") or "").strip()
        tx_type = _norm_tx(row.get("loai_gd"))
        qty_raw = _to_float(row.get("so_luong"))
        if tx_date is None or code not in items_meta or tx_type is None or qty_raw is None:
            discrepancies.append({"bang": "Giao dịch", "dong": idx, "ma_vt": code, "so_lo": lot_no, "ly_do": "Thiếu ngày, loại giao dịch không hợp lệ hoặc số lượng lỗi."})
            continue
        if tx_type != "điều chỉnh" and qty_raw < 0:
            discrepancies.append({"bang": "Giao dịch", "dong": idx, "ma_vt": code, "so_lo": lot_no, "ly_do": "Số lượng âm không hợp lệ."})
            continue
        is_outbound = tx_type in ("xuất sử dụng", "điều chuyển", "hủy")
        lot_meta = lots_info.get((code, lot_no))
        if is_outbound:
            outbound_total += 1
            if lot_meta is None or tx_date < lot_meta["received"]:
                discrepancies.append({
                    "bang": "Giao dịch", "dong": idx, "ma_vt": code, "so_lo": lot_no,
                    "ly_do": "Lô xuất không khớp bảng Lô hoặc xuất trước ngày nhập.",
                })
                continue
            outbound_matched += 1
        elif lot_meta is None:
            discrepancies.append({"bang": "Giao dịch", "dong": idx, "ma_vt": code, "so_lo": lot_no, "ly_do": "Lô không tồn tại trong bảng Lô."})
            continue
        conv = items_meta[code]["conversion"]
        parsed_tx.append({
            "date": tx_date,
            "week": _monday(tx_date),
            "item": code,
            "lot": lot_no,
            "type": tx_type,
            "qty": int(round(qty_raw * conv)),
        })

    if not parsed_tx:
        raise ValueError("Không có giao dịch hợp lệ sau khi kiểm tra.")

    # Xây lịch tuần thứ Hai liên tục từ tuần đầu đến tuần cuối
    first_week = min(tx["week"] for tx in parsed_tx)
    last_week = max(tx["week"] for tx in parsed_tx)
    weeks: list[date] = []
    cur = first_week
    while cur <= last_week:
        weeks.append(cur)
        cur += WEEK

    if len(weeks) < 52:
        raise ValueError(f"Chuỗi giao dịch mới có {len(weeks)} tuần; cần tối thiểu 52 tuần liên tiếp theo đề cương.")

    # Tái dựng tồn kho theo lô theo ngày/tuần để kiểm tra cân bằng & kiểm kê & tuần hết hàng
    tx_by_week: dict[date, list[dict]] = defaultdict(list)
    for tx in parsed_tx:
        tx_by_week[tx["week"]].append(tx)

    # Kiểm tra xem có giao dịch "nhập" cho từng lô không; nếu không có thì khởi tạo tồn từ sl_nhap vào ngày nhập
    has_inbound_tx = {(tx["item"], tx["lot"]) for tx in parsed_tx if tx["type"] == "nhập"}
    lot_balance: dict[tuple[str, str], int] = defaultdict(int)
    for key, info in lots_info.items():
        if key not in has_inbound_tx and _monday(info["received"]) < first_week:
            lot_balance[key] = info["initial_qty"]

    lots_arriving_by_week: dict[date, list[tuple[str, str]]] = defaultdict(list)
    for key, info in lots_info.items():
        if key not in has_inbound_tx and _monday(info["received"]) >= first_week:
            lots_arriving_by_week[_monday(info["received"])].append(key)

    demand_series: dict[str, list[int]] = {code: [] for code in items_meta}
    stockout_weeks: dict[str, list[str]] = {code: [] for code in items_meta}
    balance_checks_total = 0
    balance_checks_passed = 0

    # Chuẩn bị lịch kiểm kê theo tuần để đối chiếu cuối tuần gần nhất
    kk_by_week: dict[date, list[tuple[int, dict]]] = defaultdict(list)
    for idx, row in enumerate(kk_rows, start=2):
        d = _to_date(row.get("ngay_kk"))
        code = str(row.get("ma_vt") or "").strip()
        lot_no = str(row.get("so_lo") or "").strip()
        actual = _to_float(row.get("sl_thuc_te"))
        if d is not None and code in items_meta and lot_no and actual is not None:
            kk_by_week[_monday(d)].append((idx, {"item": code, "lot": lot_no, "actual": int(round(actual * items_meta[code]["conversion"])), "date": d}))

    kk_total = 0
    kk_matched = 0

    for week in weeks:
        # Khởi tạo tồn cho lô không có dòng giao dịch nhập tường minh
        for key in lots_arriving_by_week.get(week, []):
            lot_balance[key] += lots_info[key]["initial_qty"]

        opening_item = {code: sum(qty for (c, _), qty in lot_balance.items() if c == code) for code in items_meta}
        inflow_item = defaultdict(int)
        outflow_item = defaultdict(int)
        adj_item = defaultdict(int)
        usage_item = defaultdict(int)
        week_negative = set()

        for tx in sorted(tx_by_week.get(week, []), key=lambda t: t["date"]):
            key = (tx["item"], tx["lot"])
            t = tx["type"]
            q = tx["qty"]
            if t in ("nhập", "hoàn trả"):
                lot_balance[key] += q
                inflow_item[tx["item"]] += q
            elif t == "xuất sử dụng":
                lot_balance[key] -= q
                outflow_item[tx["item"]] += q
                usage_item[tx["item"]] += q
            elif t in ("điều chuyển", "hủy"):
                lot_balance[key] -= q
                outflow_item[tx["item"]] += q
            elif t == "điều chỉnh":
                lot_balance[key] += q
                adj_item[tx["item"]] += q

            if lot_balance[key] < 0:
                week_negative.add(tx["item"])
                discrepancies.append({
                    "bang": "Cân bằng", "tuan": week.isoformat(), "ma_vt": tx["item"], "so_lo": tx["lot"],
                    "ly_do": f"Tồn lô âm ({lot_balance[key]}) sau giao dịch {t}; đã kẹp về 0.",
                })
                lot_balance[key] = 0

        for code in items_meta:
            balance_checks_total += 1
            closing = sum(qty for (c, _), qty in lot_balance.items() if c == code)
            expected = opening_item[code] + inflow_item[code] - outflow_item[code] + adj_item[code]
            if code not in week_negative and closing == expected and closing >= 0:
                balance_checks_passed += 1
            demand_series[code].append(usage_item[code])
            if closing == 0 and usage_item[code] == 0:
                stockout_weeks[code].append(week.isoformat())

        for idx, rec in kk_by_week.get(week, []):
            kk_total += 1
            book = lot_balance.get((rec["item"], rec["lot"]), 0)
            if book == rec["actual"]:
                kk_matched += 1
            else:
                discrepancies.append({
                    "bang": "Kiểm kê", "dong": idx, "ma_vt": rec["item"], "so_lo": rec["lot"],
                    "ly_do": f"Chênh lệch kiểm kê ngày {rec['date'].isoformat()}: sổ sách {book} vs thực tế {rec['actual']}.",
                })

    # 5. Đơn đặt hàng — tính thời gian giao thực tế & trích xuất hàng chờ về
    lead_days: dict[str, list[int]] = defaultdict(list)
    pending_orders: dict[str, list[dict]] = {code: [] for code in items_meta}
    end_cutoff = last_week + timedelta(days=6)
    for idx, row in enumerate(po_rows, start=2):
        code = str(row.get("ma_vt") or "").strip()
        if code not in items_meta:
            continue
        ngay_dat = _to_date(row.get("ngay_dat"))
        ngay_ve = _to_date(row.get("ngay_ve"))
        sl_dat = _to_float(row.get("sl_dat"), 0.0) or 0.0
        sl_nhan = _to_float(row.get("sl_nhan"))
        if ngay_dat is None or sl_dat <= 0:
            continue
        conv = items_meta[code]["conversion"]
        qty_std = int(round(sl_dat * conv))
        if ngay_ve is not None and ngay_ve < ngay_dat:
            discrepancies.append({"bang": "Đơn đặt hàng", "dong": idx, "ma_vt": code, "ly_do": "Ngày về nhỏ hơn ngày đặt."})
            continue
        if ngay_ve is not None and ngay_ve <= end_cutoff:
            lead_days[code].append((ngay_ve - ngay_dat).days)
            if sl_nhan is not None and sl_nhan < sl_dat:
                pending_orders[code].append({
                    "orderDate": ngay_dat.isoformat(),
                    "expectedDate": (last_week + WEEK).isoformat(),
                    "quantity": int(round((sl_dat - sl_nhan) * conv)),
                })
        else:
            # Đơn đang chờ về (chưa có ngày về hoặc dự kiến về sau cuối kỳ)
            avg_days = int(round(sum(lead_days[code]) / len(lead_days[code]))) if lead_days[code] else 14
            eta = ngay_ve or max(last_week + WEEK, ngay_dat + timedelta(days=avg_days))
            pending_orders[code].append({
                "orderDate": ngay_dat.isoformat(),
                "expectedDate": _monday(eta).isoformat(),
                "quantity": qty_std,
            })

    lead_summary = {}
    for code, info in items_meta.items():
        days = lead_days.get(code, [])
        if days:
            avg_d = sum(days) / len(days)
            info["leadWeeks"] = max(1, min(8, int(round(avg_d / 7)) or 1))
            lead_summary[code] = {
                "orders": len(days),
                "meanDays": round(avg_d, 1),
                "minDays": min(days),
                "maxDays": max(days),
                "recommendedLeadWeeks": info["leadWeeks"],
            }
        else:
            info["leadWeeks"] = 2

    # Tạo 2 CSV chuẩn (week,item,demand) và (item,lot,quantity,expiry,unit_cost)
    demand_buf = StringIO()
    dw = csv.writer(demand_buf, lineterminator="\n")
    dw.writerow(["week", "item", "demand"])
    for code in items_meta:
        for w, val in zip(weeks, demand_series[code]):
            dw.writerow([w.isoformat(), code, val])

    lots_buf = StringIO()
    lw = csv.writer(lots_buf, lineterminator="\n")
    lw.writerow(["item", "lot", "quantity", "expiry", "unit_cost"])
    for (code, lot_no), info in sorted(lots_info.items()):
        qty = lot_balance.get((code, lot_no), 0)
        if qty > 0:
            lw.writerow([code, lot_no, qty, info["expiry"].isoformat(), info["cost"]])

    def _pct(ok: int, total: int) -> str:
        return f"{ok} ({100.0 * ok / total:.1f}%)" if total else "0 (Không có dữ liệu)"

    quality_table = [
        {
            "Tiêu chí kiểm tra": "Cân bằng xuất – nhập – tồn theo tuần",
            "Số bản ghi/tuần – mã": balance_checks_total,
            "Đạt, n (%)": _pct(balance_checks_passed, balance_checks_total),
            "Xử lý": "Đạt toàn bộ" if balance_checks_passed == balance_checks_total else "Kẹp tồn âm về 0 và ghi nhật ký truy vết",
        },
        {
            "Tiêu chí kiểm tra": "Khớp số lô giao dịch xuất với lô nhập",
            "Số bản ghi/tuần – mã": outbound_total,
            "Đạt, n (%)": _pct(outbound_matched, outbound_total),
            "Xử lý": "Khớp toàn bộ" if outbound_matched == outbound_total else "Loại giao dịch sai lô/ngày xuất và ghi nhật ký",
        },
        {
            "Tiêu chí kiểm tra": "Hạn dùng hợp lệ",
            "Số bản ghi/tuần – mã": lots_total,
            "Đạt, n (%)": _pct(lots_valid_expiry, lots_total),
            "Xử lý": "Hợp lệ toàn bộ" if lots_valid_expiry == lots_total else "Loại lô hạn dùng không hợp lệ khỏi phân tích tồn dư",
        },
        {
            "Tiêu chí kiểm tra": "Khớp kiểm kê",
            "Số bản ghi/tuần – mã": kk_total,
            "Đạt, n (%)": _pct(kk_matched, kk_total),
            "Xử lý": "Khớp kiểm kê" if kk_matched == kk_total else "Ghi chênh lệch sổ sách – thực tế để đối chiếu cán bộ kho",
        },
    ]

    metadata = {
        "sourceKind": "excel-5",
        "itemsMeta": items_meta,
        "pendingOrders": pending_orders,
        "stockoutWeeks": stockout_weeks,
        "leadTimeSummary": lead_summary,
        "qualityTable": quality_table,
        "discrepancies": discrepancies[:200],
        "stats": {
            "totalItems": len(items_meta),
            "totalLots": lots_total,
            "totalTransactions": len(tx_rows),
            "validTransactions": len(parsed_tx),
            "totalWeeks": len(weeks),
            "stockoutWeekCount": sum(len(v) for v in stockout_weeks.values()),
        },
    }
    return {
        "demandCsv": demand_buf.getvalue(),
        "lotsCsv": lots_buf.getvalue(),
        "metadata": metadata,
    }


def build_sample_five_table_workbook() -> bytes:
    """Sinh tệp Excel mẫu 5 bảng đúng lược đồ Phụ lục 2A (60 tuần, 3 vật tư tiêu hao y tế)."""
    wb = openpyxl.Workbook()
    rng = Random(42)

    items = [
        ("VT01", "Bơm tiêm 5 ml vô khuẩn", 10, "chiếc", 1, 1800, 20),
        ("VT02", "Kim tiêm 23G", 20, "chiếc", 1, 900, 40),
        ("VT03", "Dây truyền dịch", 10, "bộ", 1, 5500, 10),
    ]

    ws_cat = wb.active
    ws_cat.title = "DanhMucVatTu"
    ws_cat.append(["ma_vt", "ten_vt", "quy_cach", "don_vi_chuan", "he_so_quy_doi", "don_gia", "luong_dat_toi_thieu"])
    for row in items:
        ws_cat.append(list(row))

    ws_lot = wb.create_sheet("Lo")
    ws_lot.append(["ma_vt", "so_lo", "han_dung", "ngay_nhap", "sl_nhap", "don_gia_lo"])

    ws_tx = wb.create_sheet("GiaoDich")
    ws_tx.append(["ngay", "ma_vt", "so_lo", "loai_gd", "so_luong", "noi_nhan"])

    ws_kk = wb.create_sheet("KiemKe")
    ws_kk.append(["ngay_kk", "ma_vt", "so_lo", "sl_thuc_te"])

    ws_po = wb.create_sheet("DonDatHang")
    ws_po.append(["ngay_dat", "ngay_ve", "ma_vt", "sl_dat", "sl_nhan"])

    end = date(2026, 11, 30)
    num_weeks = 60
    weeks = [end - (num_weeks - 1 - i) * WEEK for i in range(num_weeks)]

    for idx, (code, _, pack, _, _, cost, _) in enumerate(items):
        base = 45 + idx * 15
        # Lô đầu kỳ đủ dùng cho 55 tuần, kèm 2 lô cuối kỳ có lô cận hạn & lô còn xa
        lot_main = f"{code}-L01"
        main_recv = weeks[0] - timedelta(days=7)
        main_exp = end + 4 * WEEK
        main_qty = base * 70
        ws_lot.append([code, lot_main, main_exp.isoformat(), main_recv.isoformat(), main_qty, cost])
        ws_tx.append([weeks[0].isoformat(), code, lot_main, "nhập", main_qty, "Kho chính"])

        balance_main = main_qty
        for w_i, w in enumerate(weeks):
            if idx == 2 and rng.random() < 0.25:
                used = 0
            else:
                used = max(0, round(base + 0.2 * w_i + 12 * sin(w_i / 6) + rng.gauss(0, 6)))
            used = min(used, balance_main)
            if used > 0:
                ws_tx.append([(w + timedelta(days=1)).isoformat(), code, lot_main, "xuất sử dụng", used, "Khoa Ngoại"])
                balance_main -= used

        # Điều chỉnh về mức tồn cuối sát thực tế (để lộ rõ kịch bản tồn dư)
        target_rem = base * 3
        if balance_main > target_rem:
            ws_tx.append([(end + timedelta(days=2)).isoformat(), code, lot_main, "điều chuyển", balance_main - target_rem, "Kho vệ tinh"])
            balance_main = target_rem

        # Thêm 1 lô nhập mới hạn xa hơn
        lot_new = f"{code}-L02"
        new_recv = end - 3 * WEEK
        new_exp = end + 12 * WEEK
        new_qty = base * 2
        ws_lot.append([code, lot_new, new_exp.isoformat(), new_recv.isoformat(), new_qty, cost])
        ws_tx.append([new_recv.isoformat(), code, lot_new, "nhập", new_qty, "Kho chính"])

        # Kiểm kê cuối kỳ khớp hoàn toàn
        ws_kk.append([(end + timedelta(days=4)).isoformat(), code, lot_main, balance_main])
        ws_kk.append([(end + timedelta(days=4)).isoformat(), code, lot_new, new_qty])

        # 3 đơn đặt hàng lịch sử + 1 đơn đang chờ về
        for k in (10, 25, 42):
            order_d = weeks[k]
            lead_d = 10 + (k + idx) % 8
            ws_po.append([order_d.isoformat(), (order_d + timedelta(days=lead_d)).isoformat(), code, base * 4, base * 4])
        # Đơn chờ về cho VT01
        if idx == 0:
            ws_po.append([(end - timedelta(days=4)).isoformat(), (end + 2 * WEEK).isoformat(), code, 60, None])

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
