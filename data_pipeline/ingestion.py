"""Bộ thu thập và chuẩn hóa dữ liệu đa định dạng cho hệ thống chính thức.

Hỗ trợ tự động nhận diện và chuẩn hóa:
1. Excel 5 bảng chuẩn hóa Phụ lục 2A (.xlsx)
2. Excel 2 sheet (Nhu cầu + Tồn lô) (.xlsx)
3. Excel 1 sheet giao dịch / xuất-nhập-tồn (.xlsx)
4. JSON tích hợp HIS/ERP (.json)
5. Gói nén ZIP chứa 2 tệp CSV/TSV hoặc JSON/XLSX (.zip — có chống Zip Bomb & Path Traversal)
6. CSV / TSV linh hoạt dấu phân cách (`,`, `;`, tab) kèm ánh xạ cột tiếng Việt / tiếng Anh
"""

from __future__ import annotations

import csv
from datetime import date, datetime, timedelta
from io import BytesIO, StringIO
import json
import math
import re
import unicodedata
import zipfile

import openpyxl

from config import WEEK
from data_pipeline.five_tables import parse_five_table_excel

MAX_ZIP_ENTRIES = 20
MAX_ZIP_UNCOMPRESSED_BYTES = 25 * 1024 * 1024

_DEMAND_ALIASES = {
    "week": ("week", "tuan", "ngay", "date", "ngay_giao_dich", "ngay_xuat", "thoi_gian", "period"),
    "item": ("item", "item_code", "ma_vt", "ma_vat_tu", "ma", "code", "sku", "ma_hang"),
    "demand": ("demand", "so_luong", "sl", "qty", "quantity", "nhu_cau", "xuat", "luong_xuat", "usage"),
    "name": ("name", "ten_vt", "ten_vat_tu", "ten", "item_name", "ten_hang"),
    "unit": ("unit", "dvt", "don_vi_tinh", "don_vi"),
    "tx_type": ("loai_gd", "loai_giao_dich", "tx_type", "type", "loai"),
}

_LOT_ALIASES = {
    "item": ("item", "item_code", "ma_vt", "ma_vat_tu", "ma", "code", "sku", "ma_hang"),
    "lot": ("lot", "lot_code", "so_lo", "ma_lo", "batch", "batch_no"),
    "quantity": ("quantity", "so_luong", "ton", "ton_kho", "sl_ton", "sl", "qty", "so_luong_ton"),
    "expiry": ("expiry", "han_dung", "hsd", "exp", "expiry_date", "ngay_het_han"),
    "unit_cost": ("unit_cost", "don_gia", "gia", "cost", "price", "gia_von"),
    "name": ("name", "ten_vt", "ten_vat_tu", "ten", "item_name"),
    "unit": ("unit", "dvt", "don_vi_tinh", "don_vi"),
}


def _norm_key(raw: str) -> str:
    text = str(raw or "").strip().lower().replace("đ", "d")
    decomposed = unicodedata.normalize("NFD", text)
    ascii_str = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^a-z0-9]+", "_", ascii_str).strip("_")


def _parse_date_flex(value) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    if not text:
        raise ValueError("Ngày trống.")
    text = text.split("T")[0].split(" ")[0]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Không hiểu định dạng ngày '{value}' (hỗ trợ YYYY-MM-DD hoặc DD/MM/YYYY).")


def _to_monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _parse_number(value, *, as_int: bool = False) -> float | int:
    if isinstance(value, bool):
        raise ValueError(f"Giá trị số không hợp lệ: {value}")
    if isinstance(value, (int, float)):
        num = float(value)
    else:
        text = str(value or "").strip().replace(" ", "")
        if not text:
            raise ValueError("Giá trị số bị trống.")
        # Hỗ trợ định dạng phân tách hàng nghìn kiểu Việt Nam (1.200.000) hoặc Mỹ (1,200,000)
        if re.fullmatch(r"-?\d{1,3}(\.\d{3})+", text):
            text = text.replace(".", "")
        elif re.fullmatch(r"-?\d{1,3}(,\d{3})+", text):
            text = text.replace(",", "")
        elif "," in text and "." not in text:
            text = text.replace(",", ".")
        num = float(text)
    if not math.isfinite(num):
        raise ValueError(f"Giá trị số không hữu hạn: {value}")
    return int(round(num)) if as_int else num


def _resolve_columns(headers: list[str], alias_map: dict[str, tuple[str, ...]]) -> dict[str, int]:
    normalized = [_norm_key(h) for h in headers]
    mapping: dict[str, int] = {}
    for canonical, aliases in alias_map.items():
        for alias in aliases:
            if alias in normalized:
                mapping[canonical] = normalized.index(alias)
                break
    return mapping


def _detect_delimiter(sample: str) -> str:
    first_lines = "\n".join(sample.splitlines()[:10])
    counts = {sep: first_lines.count(sep) for sep in (",", ";", "\t")}
    best = max(counts, key=counts.get)
    return best if counts[best] > 0 else ","


def _read_delimited_table(raw_bytes: bytes, label: str) -> tuple[list[str], list[list[str]]]:
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError(f"{label}: tệp không đúng mã hóa UTF-8 ({error}).") from error
    delimiter = _detect_delimiter(text)
    rows = list(csv.reader(StringIO(text), delimiter=delimiter))
    rows = [r for r in rows if any(str(cell).strip() for cell in r)]
    if len(rows) < 2:
        raise ValueError(f"{label}: cần ít nhất 1 dòng tiêu đề và 1 dòng dữ liệu.")
    return [str(h).strip() for h in rows[0]], rows[1:]


def _build_canonical_result(
    *,
    demand_records: list[tuple[date, str, int]],
    lot_records: list[tuple[str, str, int, date, float]],
    items_meta: dict[str, dict],
    source_kind: str,
    format_label: str,
    dataset_name: str,
    warnings: list[str],
) -> dict:
    if not demand_records:
        raise ValueError("Không tìm thấy bản ghi nhu cầu hợp lệ nào để tổng hợp.")

    # Gom nhóm theo (mã vật tư, tuần thứ Hai) để chịu được dữ liệu theo ngày hoặc nhiều phiếu cùng tuần
    by_item: dict[str, dict[date, int]] = {}
    for raw_day, code, qty in demand_records:
        if qty < 0:
            raise ValueError(f"Mã '{code}' có nhu cầu âm ({qty}).")
        monday = _to_monday(raw_day)
        item_map = by_item.setdefault(code, {})
        item_map[monday] = item_map.get(monday, 0) + qty

    all_weeks_raw = sorted({w for m in by_item.values() for w in m})
    first_week, last_week = all_weeks_raw[0], all_weeks_raw[-1]
    full_weeks: list[date] = []
    cur = first_week
    while cur <= last_week:
        full_weeks.append(cur)
        cur += WEEK

    if len(full_weeks) < 52:
        raise ValueError(
            f"Chuỗi dữ liệu hiện trải dài {len(full_weeks)} tuần ({first_week.isoformat()} → {last_week.isoformat()}); "
            "hệ thống yêu cầu tối thiểu 52 tuần liên tục để huấn luyện mô hình dự báo."
        )

    filled_gaps = len(full_weeks) - len(all_weeks_raw)
    if filled_gaps > 0:
        warnings.append(f"Đã tự động điền nhu cầu = 0 cho {filled_gaps} tuần trống để bảo đảm chuỗi tuần liên tục.")

    # Tổng hợp lô hợp lệ (gộp nếu trùng mã lô cùng vật tư)
    merged_lots: dict[tuple[str, str], tuple[int, date, float]] = {}
    orphan_lots = 0
    for code, lot_code, qty, expiry, cost in lot_records:
        if code not in by_item:
            orphan_lots += 1
            continue
        if qty < 0 or cost < 0 or not math.isfinite(cost):
            raise ValueError(f"Lô '{lot_code}' của '{code}' có số lượng ({qty}) hoặc đơn giá ({cost}) không hợp lệ.")
        key = (code, lot_code)
        if key in merged_lots:
            prev_q, prev_exp, prev_cost = merged_lots[key]
            merged_lots[key] = (prev_q + qty, min(prev_exp, expiry), cost or prev_cost)
        else:
            merged_lots[key] = (qty, expiry, cost)
    if orphan_lots > 0:
        warnings.append(f"Đã bỏ qua {orphan_lots} bản ghi lô thuộc mã vật tư không có trong lịch sử nhu cầu.")

    # Tạo 2 CSV chuẩn nội bộ
    demand_buf = StringIO()
    dw = csv.writer(demand_buf, lineterminator="\n")
    dw.writerow(["week", "item", "demand"])
    codes_sorted = sorted(by_item)
    for code in codes_sorted:
        item_map = by_item[code]
        for week in full_weeks:
            dw.writerow([week.isoformat(), code, item_map.get(week, 0)])

    lots_buf = StringIO()
    lw = csv.writer(lots_buf, lineterminator="\n")
    lw.writerow(["item", "lot", "quantity", "expiry", "unit_cost"])
    for (code, lot_code), (qty, expiry, cost) in sorted(merged_lots.items()):
        lw.writerow([code, lot_code, qty, expiry.isoformat(), round(cost, 2)])

    quality_table = [
        {
            "Tiêu chí kiểm tra": "Định dạng nguồn nhận diện",
            "Số bản ghi/tuần – mã": f"{len(codes_sorted)} mã · {len(full_weeks)} tuần",
            "Đạt, n (%)": "100%",
            "Xử lý": format_label,
        },
        {
            "Tiêu chí kiểm tra": "Chuỗi tuần thứ Hai liên tục (≥ 52 tuần)",
            "Số bản ghi/tuần – mã": f"{first_week.isoformat()} → {last_week.isoformat()}",
            "Đạt, n (%)": "100%" if filled_gaps == 0 else f"{len(all_weeks_raw)}/{len(full_weeks)} tuần có số liệu",
            "Xử lý": "Đầy đủ liên tục" if filled_gaps == 0 else f"Tự động điền 0 cho {filled_gaps} tuần trống",
        },
        {
            "Tiêu chí kiểm tra": "Khớp tồn kho theo lô & hạn dùng",
            "Số bản ghi/tuần – mã": f"{len(merged_lots)} lô hợp lệ",
            "Đạt, n (%)": "100%" if orphan_lots == 0 else f"{len(merged_lots)}/{len(merged_lots) + orphan_lots}",
            "Xử lý": "Chuẩn hóa thành công" if orphan_lots == 0 else f"Đã loại {orphan_lots} lô không khớp mã",
        },
    ]

    sample_items = []
    for code in codes_sorted[:8]:
        total_dem = sum(by_item[code].values())
        lot_count = sum(1 for (c, _) in merged_lots if c == code)
        lot_qty = sum(q for (c, _), (q, _, _) in merged_lots.items() if c == code)
        sample_items.append({
            "code": code,
            "name": (items_meta.get(code) or {}).get("name") or code,
            "totalDemand": total_dem,
            "weeklyMean": round(total_dem / len(full_weeks), 1),
            "lots": lot_count,
            "stockQty": lot_qty,
        })

    return {
        "demandCsv": demand_buf.getvalue(),
        "lotsCsv": lots_buf.getvalue(),
        "itemCount": len(codes_sorted),
        "weekCount": len(full_weeks),
        "lotCount": len(merged_lots),
        "weekRange": {"start": first_week.isoformat(), "end": last_week.isoformat()},
        "detectedFormat": source_kind,
        "formatLabel": format_label,
        "warnings": warnings,
        "sampleItems": sample_items,
        "metadata": {
            "name": dataset_name,
            "sourceKind": source_kind,
            "formatLabel": format_label,
            "itemsMeta": items_meta,
            "qualityTable": quality_table,
            "warnings": warnings,
        },
    }


def _parse_demand_rows(headers: list[str], rows: list[list], label: str) -> tuple[list[tuple[date, str, int]], dict[str, dict]]:
    cols = _resolve_columns(headers, _DEMAND_ALIASES)
    missing = [k for k in ("week", "item", "demand") if k not in cols]
    if missing:
        raise ValueError(f"{label}: thiếu cột {', '.join(missing)} (tìm thấy: {', '.join(headers[:8])}).")
    out: list[tuple[date, str, int]] = []
    meta: dict[str, dict] = {}
    for line_no, row in enumerate(rows, start=2):
        if len(row) <= max(cols["week"], cols["item"], cols["demand"]):
            continue
        code = str(row[cols["item"]] or "").strip().upper()
        if not code:
            continue
        # Nếu là bảng giao dịch tổng hợp có cột loại giao dịch, chỉ lấy dòng xuất sử dụng
        if "tx_type" in cols and len(row) > cols["tx_type"]:
            tx_norm = _norm_key(str(row[cols["tx_type"]] or ""))
            if tx_norm and not any(k in tx_norm for k in ("xuat", "out", "use", "consum")):
                continue
        try:
            day = _parse_date_flex(row[cols["week"]])
            qty = int(_parse_number(row[cols["demand"]], as_int=True))
        except ValueError as err:
            raise ValueError(f"{label} dòng {line_no} ({code}): {err}") from err
        out.append((day, code, qty))
        if "name" in cols and len(row) > cols["name"] and str(row[cols["name"]] or "").strip():
            entry = meta.setdefault(code, {})
            entry["name"] = str(row[cols["name"]]).strip()
        if "unit" in cols and len(row) > cols["unit"] and str(row[cols["unit"]] or "").strip():
            entry = meta.setdefault(code, {})
            entry["unit"] = str(row[cols["unit"]]).strip()
    return out, meta


def _parse_lot_rows(headers: list[str], rows: list[list], label: str) -> tuple[list[tuple[str, str, int, date, float]], dict[str, dict]]:
    cols = _resolve_columns(headers, _LOT_ALIASES)
    missing = [k for k in ("item", "lot", "quantity", "expiry", "unit_cost") if k not in cols]
    if missing:
        raise ValueError(f"{label}: thiếu cột {', '.join(missing)} (tìm thấy: {', '.join(headers[:8])}).")
    out: list[tuple[str, str, int, date, float]] = []
    meta: dict[str, dict] = {}
    for line_no, row in enumerate(rows, start=2):
        if len(row) <= max(cols["item"], cols["lot"], cols["quantity"], cols["expiry"], cols["unit_cost"]):
            continue
        code = str(row[cols["item"]] or "").strip().upper()
        lot_code = str(row[cols["lot"]] or "").strip()
        if not code or not lot_code:
            continue
        try:
            qty = int(_parse_number(row[cols["quantity"]], as_int=True))
            expiry = _parse_date_flex(row[cols["expiry"]])
            cost = float(_parse_number(row[cols["unit_cost"]], as_int=False))
        except ValueError as err:
            raise ValueError(f"{label} dòng {line_no} ({code}/{lot_code}): {err}") from err
        out.append((code, lot_code, qty, expiry, cost))
        if "name" in cols and len(row) > cols["name"] and str(row[cols["name"]] or "").strip():
            meta.setdefault(code, {})["name"] = str(row[cols["name"]]).strip()
        if "unit" in cols and len(row) > cols["unit"] and str(row[cols["unit"]] or "").strip():
            meta.setdefault(code, {})["unit"] = str(row[cols["unit"]]).strip()
    return out, meta


def _parse_excel_workbook(content: bytes, dataset_name: str) -> dict:
    try:
        wb = openpyxl.load_workbook(BytesIO(content), data_only=True, read_only=True)
    except Exception as error:
        raise ValueError(f"Không mở được tệp Excel (.xlsx): {error}") from error

    sheet_names = list(wb.sheetnames)
    norm_sheets = {_norm_key(s): s for s in sheet_names}

    # 1. Thử chế độ Excel 5 bảng chuẩn Phụ lục 2A nếu có >= 4 sheet chuẩn
    five_table_hints = ("vat_tu", "lo_nhap", "nhap_xuat_ton", "kiem_ke", "don_hang")
    if sum(1 for h in five_table_hints if any(h in ns for ns in norm_sheets)) >= 3:
        wb.close()
        parsed = parse_five_table_excel(content)
        meta = dict(parsed.get("metadata") or {})
        meta["name"] = dataset_name
        meta["sourceKind"] = "excel-5"
        meta["formatLabel"] = "Excel 5 bảng chuẩn hóa (Phụ lục 2A)"
        return {
            "demandCsv": parsed["demandCsv"],
            "lotsCsv": parsed["lotsCsv"],
            "itemCount": parsed["itemCount"],
            "weekCount": parsed["weekCount"],
            "lotCount": len(parsed["lotsCsv"].splitlines()) - 1,
            "weekRange": {
                "start": parsed["demandCsv"].splitlines()[1].split(",")[0] if len(parsed["demandCsv"].splitlines()) > 1 else "",
                "end": parsed["demandCsv"].splitlines()[-1].split(",")[0] if len(parsed["demandCsv"].splitlines()) > 1 else "",
            },
            "detectedFormat": "excel-5",
            "formatLabel": "Excel 5 bảng chuẩn hóa (Phụ lục 2A)",
            "warnings": [],
            "sampleItems": [],
            "metadata": meta,
        }

    # 2. Chế độ Excel 2 sheet (Nhu cầu + Lô) hoặc tự phân loại sheet theo tiêu đề cột
    demand_sheet = None
    lots_sheet = None
    for sname in sheet_names:
        ws = wb[sname]
        rows = [list(r) for r in ws.iter_rows(values_only=True) if any(c is not None and str(c).strip() for c in r)]
        if len(rows) < 2:
            continue
        headers = [str(c or "").strip() for c in rows[0]]
        d_cols = _resolve_columns(headers, _DEMAND_ALIASES)
        l_cols = _resolve_columns(headers, _LOT_ALIASES)
        if lots_sheet is None and all(k in l_cols for k in ("item", "lot", "quantity", "expiry", "unit_cost")):
            lots_sheet = (sname, headers, rows[1:])
        elif demand_sheet is None and all(k in d_cols for k in ("week", "item", "demand")):
            demand_sheet = (sname, headers, rows[1:])
    wb.close()

    if demand_sheet is None:
        raise ValueError(
            "Không tìm thấy sheet nhu cầu hợp lệ trong tệp Excel. "
            "Cần Excel 5 bảng Phụ lục 2A hoặc 2 sheet gồm cột (week/tuần, item/mã, demand/số lượng) và (item, lot/số lô, quantity/tồn, expiry/HSD, unit_cost/đơn giá)."
        )

    warnings: list[str] = []
    demand_recs, meta_d = _parse_demand_rows(demand_sheet[1], demand_sheet[2], f"Sheet '{demand_sheet[0]}'")
    lot_recs: list[tuple[str, str, int, date, float]] = []
    meta_l: dict[str, dict] = {}
    if lots_sheet is not None:
        lot_recs, meta_l = _parse_lot_rows(lots_sheet[1], lots_sheet[2], f"Sheet '{lots_sheet[0]}'")
    else:
        warnings.append("Tệp Excel chỉ có sheet nhu cầu (chưa có sheet tồn lô); hệ thống khởi tạo tồn lô = 0 để người dùng bổ sung sau.")

    merged_meta = {**meta_l}
    for k, v in meta_d.items():
        merged_meta.setdefault(k, {}).update(v)

    return _build_canonical_result(
        demand_records=demand_recs,
        lot_records=lot_recs,
        items_meta=merged_meta,
        source_kind="excel-2" if lots_sheet else "excel-1",
        format_label="Excel 2 sheet (Nhu cầu + Lô)" if lots_sheet else "Excel 1 sheet nhu cầu",
        dataset_name=dataset_name,
        warnings=warnings,
    )


def _parse_json_payload(content: bytes, dataset_name: str) -> dict:
    try:
        data = json.loads(content.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(f"Tệp JSON không hợp lệ: {error}") from error
    if not isinstance(data, dict):
        raise ValueError("Tệp JSON phải là một đối tượng gồm trường 'demand' và 'lots'.")

    raw_demand = data.get("demand") or data.get("nhu_cau") or []
    raw_lots = data.get("lots") or data.get("ton_lo") or []
    if not isinstance(raw_demand, list) or not raw_demand:
        raise ValueError("JSON phải chứa mảng 'demand' có dữ liệu.")
    if not isinstance(raw_lots, list):
        raise ValueError("Trường 'lots' trong JSON phải là mảng.")

    d_headers = list(raw_demand[0].keys()) if isinstance(raw_demand[0], dict) else []
    d_rows = [[entry.get(h) for h in d_headers] for entry in raw_demand if isinstance(entry, dict)]
    demand_recs, meta_d = _parse_demand_rows(d_headers, d_rows, "JSON demand")

    lot_recs: list[tuple[str, str, int, date, float]] = []
    meta_l: dict[str, dict] = {}
    warnings: list[str] = []
    if raw_lots and isinstance(raw_lots[0], dict):
        l_headers = list(raw_lots[0].keys())
        l_rows = [[entry.get(h) for h in l_headers] for entry in raw_lots if isinstance(entry, dict)]
        lot_recs, meta_l = _parse_lot_rows(l_headers, l_rows, "JSON lots")
    else:
        warnings.append("Tệp JSON chưa có danh sách 'lots'; hệ thống khởi tạo danh sách lô rỗng.")

    items_meta = dict(data.get("itemsMeta") or {})
    for src in (meta_l, meta_d):
        for k, v in src.items():
            items_meta.setdefault(k, {}).update(v)

    return _build_canonical_result(
        demand_records=demand_recs,
        lot_records=lot_recs,
        items_meta=items_meta,
        source_kind="json",
        format_label="JSON chuẩn tích hợp HIS/ERP",
        dataset_name=str(data.get("name") or dataset_name),
        warnings=warnings,
    )


def _parse_zip_archive(content: bytes, dataset_name: str) -> dict:
    try:
        zf = zipfile.ZipFile(BytesIO(content))
    except zipfile.BadZipFile as error:
        raise ValueError("Tệp ZIP bị hỏng hoặc không hợp lệ.") from error

    with zf:
        infos = [info for info in zf.infolist() if not info.is_dir() and not info.filename.startswith("__MACOSX/")]
        if not infos:
            raise ValueError("Tệp ZIP không chứa dữ liệu.")
        if len(infos) > MAX_ZIP_ENTRIES:
            raise ValueError(f"Tệp ZIP vượt quá giới hạn tối đa {MAX_ZIP_ENTRIES} tệp.")

        total_uncompressed = 0
        extracted: dict[str, bytes] = {}
        for info in infos:
            # Chống Path Traversal & Zip Bomb
            if ".." in info.filename or info.filename.startswith(("/", "\\")):
                raise ValueError(f"Đường dẫn trong ZIP không an toàn: {info.filename}")
            total_uncompressed += info.file_size
            if total_uncompressed > MAX_ZIP_UNCOMPRESSED_BYTES:
                raise ValueError("Dung lượng giải nén ZIP vượt quá giới hạn an toàn 25 MB (chống Zip Bomb).")
            extracted[info.filename.lower()] = zf.read(info)

    # Nếu bên trong có JSON hoặc XLSX thì xử lý thẳng
    for fname, blob in extracted.items():
        if fname.endswith(".xlsx"):
            return _parse_excel_workbook(blob, dataset_name)
        if fname.endswith(".json"):
            return _parse_json_payload(blob, dataset_name)

    # Nếu có các tệp CSV/TSV: tự nhận diện tệp nhu cầu và tệp lô
    demand_tbl = None
    lots_tbl = None
    for fname, blob in extracted.items():
        if not fname.endswith((".csv", ".tsv", ".txt")):
            continue
        headers, rows = _read_delimited_table(blob, fname)
        d_cols = _resolve_columns(headers, _DEMAND_ALIASES)
        l_cols = _resolve_columns(headers, _LOT_ALIASES)
        if lots_tbl is None and all(k in l_cols for k in ("item", "lot", "quantity", "expiry", "unit_cost")):
            lots_tbl = (fname, headers, rows)
        elif demand_tbl is None and all(k in d_cols for k in ("week", "item", "demand")):
            demand_tbl = (fname, headers, rows)

    if demand_tbl is None:
        raise ValueError("Tệp ZIP cần chứa ít nhất 1 tệp nhu cầu (.csv/.tsv) hoặc .xlsx/.json hợp lệ.")

    warnings: list[str] = []
    demand_recs, meta_d = _parse_demand_rows(demand_tbl[1], demand_tbl[2], demand_tbl[0])
    lot_recs: list[tuple[str, str, int, date, float]] = []
    meta_l: dict[str, dict] = {}
    if lots_tbl is not None:
        lot_recs, meta_l = _parse_lot_rows(lots_tbl[1], lots_tbl[2], lots_tbl[0])
    else:
        warnings.append("Gói ZIP chưa có tệp tồn lô; hệ thống khởi tạo tồn lô trống.")

    merged_meta = {**meta_l}
    for k, v in meta_d.items():
        merged_meta.setdefault(k, {}).update(v)

    return _build_canonical_result(
        demand_records=demand_recs,
        lot_records=lot_recs,
        items_meta=merged_meta,
        source_kind="zip-csv",
        format_label="Gói ZIP (CSV/TSV chuẩn hóa tự động)",
        dataset_name=dataset_name,
        warnings=warnings,
    )


def ingest_flexible_source(content: bytes, *, filename: str = "", dataset_name: str | None = None) -> dict:
    """Tự động nhận diện định dạng tệp tải lên (.xlsx, .json, .zip, .csv/.tsv) và chuẩn hóa."""
    if not content:
        raise ValueError("Tệp tải lên đang rỗng.")
    clean_name = (dataset_name or "").strip() or (filename.rsplit(".", 1)[0].strip() if filename else "Bộ dữ liệu kho")
    lower = (filename or "").lower()

    # Nhận diện theo magic bytes trước, sau đó theo đuôi tệp
    is_zip_magic = content[:4] in (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")
    if lower.endswith(".xlsx") or (is_zip_magic and not lower.endswith(".zip") and _looks_like_xlsx(content)):
        return _parse_excel_workbook(content, clean_name)
    if lower.endswith(".zip") or is_zip_magic:
        return _parse_zip_archive(content, clean_name)
    if lower.endswith(".json") or content.lstrip()[:1] in (b"{", b"["):
        return _parse_json_payload(content, clean_name)

    # Tệp đơn CSV/TSV (nhu cầu đơn lẻ — hỗ trợ tách dấu phẩy, chấm phẩy hoặc tab)
    headers, rows = _read_delimited_table(content, filename or "Tệp CSV/TSV")
    demand_recs, meta_d = _parse_demand_rows(headers, rows, filename or "Tệp CSV/TSV")
    return _build_canonical_result(
        demand_records=demand_recs,
        lot_records=[],
        items_meta=meta_d,
        source_kind="csv-single",
        format_label="CSV/TSV linh hoạt (tự nhận diện dấu phân cách)",
        dataset_name=clean_name,
        warnings=["Tệp đơn CSV/TSV chỉ chứa lịch sử nhu cầu; bạn có thể bổ sung lô tồn kho trực tiếp sau khi nạp."],
    )


def _looks_like_xlsx(content: bytes) -> bool:
    try:
        with zipfile.ZipFile(BytesIO(content)) as zf:
            names = set(zf.namelist())
            return "[Content_Types].xml" in names and any(n.startswith("xl/") for n in names)
    except zipfile.BadZipFile:
        return False
