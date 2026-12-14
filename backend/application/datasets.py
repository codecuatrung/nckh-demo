"""Bộ dữ liệu: kho chuẩn, CSV 2 bảng, Excel 5 bảng chuẩn hóa + lớp overlay vật tư mới / lô / giao dịch trực tiếp."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from io import BytesIO
import logging
import math
import os
import statistics
import zipfile

from backend.application.exceptions import Conflict, NotFound, ServiceUnavailable, ValidationFailed
from backend.infrastructure.app_db import AppDatabase
from backend.infrastructure.sqlserver import dataset_store
from data_pipeline.csv_import import read_csv_files
from data_pipeline.five_tables import parse_five_table_excel
from data_pipeline.ingestion import ingest_flexible_source
from demo_data.sample import ITEMS, demo
from inventory.reviews import dataset_id
from inventory.stock import Lot

logger = logging.getLogger(__name__)

DEMO = "demo"
demo_data = demo()
demo_id = dataset_id(*demo_data)

def _use_sqlserver() -> bool:
    return bool(os.environ.get("INVENTORY_SQL_CONNECTION"))

def access_store(operation, *args, **kwargs):
    try:
        import pyodbc
    except ImportError as error:
        raise ServiceUnavailable("Chưa cài trình kết nối SQL Server (pyodbc).") from error
    try:
        return operation(*args, **kwargs)
    except pyodbc.Error as error:
        logger.exception("SQL Server dataset operation failed")
        raise ServiceUnavailable("Kho dữ liệu SQL Server chưa sẵn sàng.") from error

def storage_key(identifier: str) -> str:
    return demo_id if identifier == DEMO else identifier

def get_metadata(identifier: str, app_db: AppDatabase | None = None) -> dict:
    meta: dict = {}
    if identifier != DEMO and app_db is not None:
        raw_row = app_db.raw_dataset(identifier)
        if raw_row and raw_row[2]:
            meta = dict(raw_row[2])
    if app_db is not None:
        custom_items = app_db.list_custom_items(identifier)
        if custom_items:
            items_meta = dict(meta.get("itemsMeta") or {})
            for ci in custom_items:
                items_meta[ci["code"]] = {
                    "name": ci["name"],
                    "pack": ci["pack"],
                    "unit": ci["unit"],
                    "cost": ci["cost"],
                    "moq": ci["moq"],
                    "leadWeeks": ci["lead_weeks"],
                    "reserve": ci["reserve"],
                    "shelf": ci["shelf"],
                    "initialDemand": ci["initial_demand"],
                    "isCustom": True,
                }
            meta["itemsMeta"] = items_meta
    return meta

def _load_base(identifier: str, app_db: AppDatabase | None = None):
    if identifier == DEMO:
        weeks, demand, lots = demo_data
        return (
            list(weeks),
            {k: list(v) for k, v in demand.items()},
            {k: [replace(l) for l in v] for k, v in lots.items()},
        )
    if _use_sqlserver():
        data = access_store(dataset_store.load, identifier)
        if data is not None:
            return data
    if app_db is not None:
        raw_row = app_db.raw_dataset(identifier)
        if raw_row is not None:
            return read_csv_files(BytesIO(raw_row[0].encode()), BytesIO(raw_row[1].encode()))
    raise NotFound("Không tìm thấy bộ dữ liệu đã lưu.")

def get_dataset_with_lifecycle(identifier: str, app_db: AppDatabase | None = None):
    """Trả về (weeks, demand, lots, lifecycle) đã ghép vật tư mới, lô bổ sung và giao dịch trực tiếp."""
    weeks, demand, lots = _load_base(identifier, app_db)
    lifecycle: dict[str, dict] = {
        code: {"observedWeeks": len(weeks), "initialDemand": None, "isNew": False}
        for code in demand
    }
    if app_db is None:
        return weeks, demand, lots, lifecycle

    # 1. Ghép vật tư thêm mới
    for ci in app_db.list_custom_items(identifier):
        code = ci["code"]
        if code not in demand:
            demand[code] = [0] * len(weeks)
            lots[code] = []
            lifecycle[code] = {
                "observedWeeks": 0,
                "initialDemand": float(ci["initial_demand"]),
                "isNew": True,
            }

    # 2. Ghép lô nhập bổ sung
    for cl in app_db.list_custom_lots(identifier):
        code = cl["code"]
        if code not in lots:
            continue
        expiry_d = date.fromisoformat(cl["expiry"])
        existing = next((l for l in lots[code] if l.code == cl["lot_code"]), None)
        if existing is not None:
            existing.quantity += int(cl["quantity"])
            existing.expiry = expiry_d
            existing.cost = float(cl["cost"])
        else:
            lots[code].append(Lot(cl["lot_code"], int(cl["quantity"]), expiry_d, float(cl["cost"])))

    # 3. Áp dụng giao dịch nhập/xuất/điều chuyển/hủy trực tiếp
    week_index = {w: idx for idx, w in enumerate(weeks)}
    tx_weeks_seen: dict[str, set[date]] = {}
    for tx in app_db.list_custom_transactions(identifier):
        code = tx["code"]
        if code not in lots:
            continue
        tx_type = tx["tx_type"]
        qty = int(tx["quantity"])
        lot_code = tx["lot_code"]
        tx_date = date.fromisoformat(tx["tx_date"])
        tx_monday = tx_date - timedelta(days=tx_date.weekday())

        if tx_type in ("nhập", "hoàn trả"):
            target = next((l for l in lots[code] if l.code == lot_code), None)
            if target is not None:
                target.quantity += qty
        elif tx_type in ("xuất sử dụng", "điều chuyển", "hủy"):
            if lot_code == "AUTO":
                rem = qty
                for l in sorted(lots[code], key=lambda x: (x.expiry, x.code)):
                    if rem <= 0:
                        break
                    if l.quantity > 0:
                        take = min(l.quantity, rem)
                        l.quantity -= take
                        rem -= take
            else:
                target = next((l for l in lots[code] if l.code == lot_code), None)
                if target is not None:
                    target.quantity = max(0, target.quantity - qty)
            if tx_type == "xuất sử dụng":
                idx = week_index.get(tx_monday, len(weeks) - 1)
                demand[code][idx] += qty
                if lifecycle[code]["isNew"]:
                    tx_weeks_seen.setdefault(code, set()).add(tx_monday)
                    lifecycle[code]["observedWeeks"] = len(tx_weeks_seen[code])

    return weeks, demand, lots, lifecycle

def get_dataset(identifier: str, app_db: AppDatabase | None = None):
    weeks, demand, lots, _ = get_dataset_with_lifecycle(identifier, app_db)
    return weeks, demand, lots

def item_name(identifier: str, code: str, app_db: AppDatabase | None = None) -> str:
    meta = get_metadata(identifier, app_db)
    if code in (meta.get("itemsMeta") or {}):
        return meta["itemsMeta"][code]["name"]
    if identifier == DEMO:
        return ITEMS.get(code, code)
    return code

def item_data(identifier: str, code: str, app_db: AppDatabase | None = None):
    weeks, demand, lots = get_dataset(identifier, app_db)
    if code not in demand:
        raise NotFound("Không tìm thấy mã vật tư.")
    return weeks, demand[code], lots[code]

def add_custom_item(identifier: str, payload: dict, app_db: AppDatabase) -> dict:
    code = payload["code"].strip().upper()
    weeks, demand, _, _ = get_dataset_with_lifecycle(identifier, app_db)
    if code in demand:
        raise Conflict(f"Mã vật tư '{code}' đã tồn tại trong bộ dữ liệu này.")
    item = app_db.upsert_custom_item(
        identifier,
        code=code,
        name=payload["name"].strip(),
        pack=int(payload.get("pack", 10)),
        unit=payload.get("unit", "đơn vị").strip() or "đơn vị",
        cost=float(payload.get("cost", 0)),
        moq=int(payload.get("moq", 0)),
        lead_weeks=int(payload.get("leadWeeks", 2)),
        reserve=int(payload.get("reserve", 15)),
        shelf=int(payload.get("shelf", 8)),
        initial_demand=float(payload.get("initialDemand", 20)),
    )
    if payload.get("initialLotCode") and int(payload.get("initialLotQty") or 0) > 0:
        expiry = payload.get("initialLotExpiry")
        if not expiry:
            expiry = (weeks[-1] + timedelta(weeks=int(payload.get("shelf", 12)))).isoformat()
        app_db.upsert_custom_lot(
            identifier,
            code=code,
            lot_code=payload["initialLotCode"].strip(),
            quantity=int(payload["initialLotQty"]),
            expiry=expiry,
            cost=float(payload.get("cost", 0)),
        )
    return item

def add_custom_lot(identifier: str, code: str, *, lot_code: str, quantity: int, expiry: str,
                   cost: float, app_db: AppDatabase) -> dict:
    item_data(identifier, code, app_db)
    try:
        date.fromisoformat(expiry)
    except ValueError as error:
        raise ValidationFailed("Ngày hết hạn phải theo định dạng YYYY-MM-DD.") from error
    return app_db.upsert_custom_lot(
        identifier, code=code, lot_code=lot_code.strip(), quantity=quantity, expiry=expiry, cost=cost
    )

def update_custom_item(identifier: str, code: str, payload: dict, app_db: AppDatabase) -> dict:
    existing = app_db.get_custom_item(identifier, code)
    if existing is None:
        raise ValidationFailed(
            f"Chỉ có thể sửa trực tiếp vật tư thêm mới; mã '{code}' thuộc bộ dữ liệu gốc (chỉnh qua trang Quản lý bộ dữ liệu)."
        )
    return app_db.upsert_custom_item(
        identifier,
        code=code,
        name=(payload.get("name") or existing["name"]).strip(),
        pack=int(payload["pack"]) if payload.get("pack") is not None else existing["pack"],
        unit=(payload.get("unit") or existing["unit"]).strip(),
        cost=float(payload["cost"]) if payload.get("cost") is not None else existing["cost"],
        moq=int(payload["moq"]) if payload.get("moq") is not None else existing["moq"],
        lead_weeks=int(payload["leadWeeks"]) if payload.get("leadWeeks") is not None else existing["lead_weeks"],
        reserve=int(payload["reserve"]) if payload.get("reserve") is not None else existing["reserve"],
        shelf=int(payload["shelf"]) if payload.get("shelf") is not None else existing["shelf"],
        initial_demand=float(payload["initialDemand"]) if payload.get("initialDemand") is not None else existing["initial_demand"],
    )

def delete_custom_item(identifier: str, code: str, app_db: AppDatabase) -> None:
    if not app_db.delete_custom_item(identifier, code):
        raise ValidationFailed(
            f"Không thể xóa mã '{code}' thuộc bộ dữ liệu gốc (chỉ xóa được vật tư mới thêm trực tiếp trên web)."
        )

def delete_custom_lot(identifier: str, code: str, lot_code: str, app_db: AppDatabase) -> None:
    if not app_db.delete_custom_lot(identifier, code, lot_code):
        raise ValidationFailed(
            f"Chỉ xóa được lô nhập bổ sung trực tiếp trên web; lô '{lot_code}' thuộc ảnh chụp dữ liệu gốc."
        )

def record_transaction(identifier: str, code: str, *, lot_code: str, tx_date: str, tx_type: str,
                       quantity: int, note: str, username: str, app_db: AppDatabase) -> dict:
    _, _, lots = item_data(identifier, code, app_db)
    allowed = {"nhập", "xuất sử dụng", "điều chuyển", "hoàn trả", "hủy"}
    if tx_type not in allowed:
        raise ValidationFailed(f"Loại giao dịch phải thuộc: {', '.join(sorted(allowed))}.")
    try:
        date.fromisoformat(tx_date)
    except ValueError as error:
        raise ValidationFailed("Ngày giao dịch phải theo định dạng YYYY-MM-DD.") from error
    lot_clean = lot_code.strip() or "AUTO"
    if lot_clean != "AUTO" and not any(l.code == lot_clean for l in lots):
        raise NotFound(f"Không tìm thấy lô '{lot_clean}' của mã {code}.")
    if tx_type in ("nhập", "hoàn trả") and lot_clean == "AUTO":
        raise ValidationFailed("Giao dịch nhập / hoàn trả cần chọn đúng số lô.")
    return app_db.insert_custom_transaction(
        identifier, code=code, lot_code=lot_clean, tx_date=tx_date,
        tx_type=tx_type, quantity=quantity, note=note.strip(), username=username,
    )

def catalog(app_db: AppDatabase | None = None) -> list[dict]:
    if _use_sqlserver():
        return access_store(dataset_store.catalog)
    if app_db is not None:
        return app_db.dataset_catalog()
    return []

_XLSX_MAGIC = b"PK\x03\x04"
MAX_UNCOMPRESSED_ZIP_BYTES = 50 * 1024 * 1024  # 50 MB chặn Excel Zip Bomb
MAX_ZIP_ENTRIES = 2000
MAX_ZIP_COMPRESSION_RATIO = 200.0

def validate_excel_bytes(
    content: bytes,
    *,
    max_uncompressed_bytes: int = MAX_UNCOMPRESSED_ZIP_BYTES,
    max_entries: int = MAX_ZIP_ENTRIES,
) -> None:
    """Xác thực magic bytes file .xlsx (PK\\x03\\x04) và chặn Excel Zip Bomb trước khi parse."""
    if not content or len(content) < 4 or not content.startswith(_XLSX_MAGIC):
        raise ValidationFailed("Tệp Excel (.xlsx) không hợp lệ (sai chữ ký đầu tệp PK\\x03\\x04).")
    try:
        with zipfile.ZipFile(BytesIO(content)) as zf:
            infos = zf.infolist()
            if len(infos) > max_entries:
                raise ValidationFailed(
                    f"Tệp nén chứa quá nhiều mục ({len(infos)} > {max_entries}), từ chối để đảm bảo an toàn."
                )
            total_uncompressed = 0
            for info in infos:
                if info.file_size < 0:
                    raise ValidationFailed("Cấu trúc tệp nén không hợp lệ.")
                total_uncompressed += info.file_size
                if total_uncompressed > max_uncompressed_bytes:
                    raise ValidationFailed(
                        f"Dung lượng giải nén vượt quá giới hạn an toàn ({max_uncompressed_bytes // (1024 * 1024)} MB)."
                    )
            compressed_size = max(1, len(content))
            if total_uncompressed > 5 * 1024 * 1024 and (total_uncompressed / compressed_size) > MAX_ZIP_COMPRESSION_RATIO:
                raise ValidationFailed("Phát hiện tỷ lệ nén bất thường (nghi ngờ Zip Bomb), đã chặn tệp tải lên.")
    except zipfile.BadZipFile as error:
        raise ValidationFailed("Tệp Excel/ZIP bị hỏng hoặc không đúng định dạng nén chuẩn.") from error

def build_quality_report(weeks: list[date], demand: dict[str, list], lots: dict[str, list]) -> dict:
    """Tạo báo cáo kiểm tra chất lượng dữ liệu khi nạp: tuần thiếu, bất thường IQR/Z-score, lô hết hạn/trùng, đơn giá <= 0."""
    missing_weeks: list[str] = []
    if len(weeks) >= 2:
        sorted_weeks = sorted(weeks)
        for prev_w, curr_w in zip(sorted_weeks, sorted_weeks[1:]):
            gap_days = (curr_w - prev_w).days
            if gap_days > 7:
                step = prev_w + timedelta(days=7)
                while step < curr_w and len(missing_weeks) < 52:
                    missing_weeks.append(step.isoformat())
                    step += timedelta(days=7)

    anomalies: list[dict] = []
    for code, values in demand.items():
        nums = [float(v) for v in values]
        if len(nums) < 8:
            continue
        sorted_nums = sorted(nums)
        n = len(sorted_nums)
        q1 = sorted_nums[n // 4]
        q3 = sorted_nums[(3 * n) // 4]
        iqr = q3 - q1
        mean_v = sum(nums) / n
        sd_v = statistics.pstdev(nums)
        upper_iqr = q3 + 1.5 * iqr if iqr > 0 else float("inf")
        lower_iqr = max(0.0, q1 - 1.5 * iqr) if iqr > 0 else -1.0
        for idx, val in enumerate(nums):
            z = ((val - mean_v) / sd_v) if sd_v > 0 else 0.0
            is_z = abs(z) >= 3.0
            is_iqr = iqr > 0 and (val > upper_iqr or val < lower_iqr)
            if is_z or is_iqr:
                anomalies.append({
                    "item": code,
                    "week": weeks[idx].isoformat() if idx < len(weeks) else "",
                    "value": round(val, 2),
                    "zScore": round(z, 2) if math.isfinite(z) else 0.0,
                    "method": "IQR+Z" if (is_z and is_iqr) else ("Z-score" if is_z else "IQR"),
                })
                if len(anomalies) >= 50:
                    break
        if len(anomalies) >= 50:
            break

    ref_date = weeks[-1] if weeks else date.today()
    expired_or_duplicate: list[dict] = []
    invalid_unit_costs: list[dict] = []
    for code, lot_list in lots.items():
        seen_codes: set[str] = set()
        for lot in lot_list:
            lot_code = str(getattr(lot, "code", ""))
            expiry = getattr(lot, "expiry", None)
            cost = float(getattr(lot, "cost", 0) or 0)
            if lot_code in seen_codes:
                expired_or_duplicate.append({"item": code, "lot": lot_code, "reason": "Trùng mã lô"})
            else:
                seen_codes.add(lot_code)
            if expiry is not None and expiry <= ref_date:
                expired_or_duplicate.append({
                    "item": code,
                    "lot": lot_code,
                    "expiry": expiry.isoformat(),
                    "reason": "Lô đã hết hạn tại ngày chốt dữ liệu",
                })
            if cost <= 0:
                invalid_unit_costs.append({
                    "item": code,
                    "lot": lot_code,
                    "unitCost": cost,
                    "reason": "Đơn giá bất thường (<= 0)",
                })

    return {
        "missingWeeks": missing_weeks,
        "anomalies": anomalies,
        "expiredOrDuplicateLots": expired_or_duplicate,
        "invalidUnitCosts": invalid_unit_costs,
        "summary": {
            "missingWeekCount": len(missing_weeks),
            "anomalyCount": len(anomalies),
            "expiredOrDuplicateLotCount": len(expired_or_duplicate),
            "invalidUnitCostCount": len(invalid_unit_costs),
        },
    }

def parse_upload(demand_csv: str, lots_csv: str):
    try:
        return read_csv_files(BytesIO(demand_csv.encode()), BytesIO(lots_csv.encode()))
    except (ValueError, TypeError, AttributeError, OverflowError) as error:
        raise ValidationFailed(f"CSV không hợp lệ. {error}") from error

def create(demand_csv: str, lots_csv: str, app_db: AppDatabase | None = None, *,
           metadata: dict | None = None, name: str | None = None) -> dict:
    data = parse_upload(demand_csv, lots_csv)
    identifier = dataset_id(*data)
    weeks, demand, lots = data
    quality_report = build_quality_report(weeks, demand, lots)
    meta = dict(metadata or {"sourceKind": "csv-2"})
    meta["qualityReport"] = quality_report
    if name and name.strip():
        meta["name"] = name.strip()
    if _use_sqlserver():
        access_store(dataset_store.save, identifier, demand_csv, lots_csv, len(demand), len(weeks))
    if app_db is not None:
        app_db.save_dataset(
            identifier, demand_csv, lots_csv, len(demand), len(weeks),
            metadata=meta,
        )
    return {
        "id": identifier,
        "name": meta.get("name"),
        "items": len(demand),
        "weeks": len(weeks),
        "metadata": meta,
        "qualityReport": quality_report,
    }

def _check_archive_if_applicable(content: bytes, filename: str) -> None:
    lower = (filename or "").lower()
    if lower.endswith((".xlsx", ".xlsm", ".zip")) or content.startswith(b"PK"):
        validate_excel_bytes(content)

def preview_universal_ingest(content: bytes, *, filename: str = "", name: str | None = None) -> dict:
    """Chế độ xem trước (dry-run): kiểm tra định dạng, chất lượng & cảnh báo trước khi lưu chính thức."""
    _check_archive_if_applicable(content, filename)
    try:
        parsed = ingest_flexible_source(content, filename=filename, dataset_name=name)
    except ValueError as error:
        raise ValidationFailed(str(error)) from error
    weeks, demand, lots = parse_upload(parsed["demandCsv"], parsed["lotsCsv"])
    quality_report = build_quality_report(weeks, demand, lots)
    return {
        "valid": True,
        "datasetName": parsed["metadata"]["name"],
        "detectedFormat": parsed["detectedFormat"],
        "formatLabel": parsed["formatLabel"],
        "items": parsed["itemCount"],
        "weeks": parsed["weekCount"],
        "lots": parsed["lotCount"],
        "weekRange": parsed["weekRange"],
        "warnings": parsed["warnings"],
        "qualityTable": parsed["metadata"]["qualityTable"],
        "qualityReport": quality_report,
        "sampleItems": parsed["sampleItems"],
    }

def create_universal_ingest(
    content: bytes,
    *,
    filename: str = "",
    app_db: AppDatabase | None = None,
    name: str | None = None,
) -> dict:
    """Nạp và lưu chính thức bộ dữ liệu từ mọi định dạng (.xlsx, .json, .zip, .csv/.tsv)."""
    _check_archive_if_applicable(content, filename)
    try:
        parsed = ingest_flexible_source(content, filename=filename, dataset_name=name)
    except ValueError as error:
        raise ValidationFailed(str(error)) from error
    return create(parsed["demandCsv"], parsed["lotsCsv"], app_db=app_db, metadata=parsed["metadata"], name=name)

def create_from_five_tables(content: bytes, app_db: AppDatabase | None = None, *, name: str | None = None) -> dict:
    validate_excel_bytes(content)
    try:
        parsed = parse_five_table_excel(content)
    except ValueError as error:
        raise ValidationFailed(str(error)) from error
    return create(parsed["demandCsv"], parsed["lotsCsv"], app_db=app_db, metadata=parsed["metadata"], name=name)

def source(identifier: str, app_db: AppDatabase | None = None) -> dict:
    if _use_sqlserver():
        raw_row = access_store(dataset_store.raw, identifier)
        if raw_row is None:
            raise NotFound("Không tìm thấy bộ CSV.")
        return {"demand": raw_row[0], "lots": raw_row[1], "edits": access_store(dataset_store.edits, identifier)}
    if app_db is not None:
        raw_row = app_db.raw_dataset(identifier)
        if raw_row is None:
            raise NotFound("Không tìm thấy bộ dữ liệu.")
        return {
            "demand": raw_row[0],
            "lots": raw_row[1],
            "metadata": raw_row[2],
            "edits": app_db.dataset_edits(identifier),
        }
    raise NotFound("Không tìm thấy bộ dữ liệu.")

def edit(identifier: str, demand_csv: str, lots_csv: str, note: str, editor: str,
         app_db: AppDatabase | None = None) -> dict:
    note = note.strip()
    if not note:
        raise ValidationFailed("Nhập lý do sửa dữ liệu.")
    existing = source(identifier, app_db=app_db)
    data = parse_upload(demand_csv, lots_csv)
    result = dataset_id(*data)
    weeks, demand, _ = data
    if _use_sqlserver():
        access_store(dataset_store.save, result, demand_csv, lots_csv, len(demand), len(weeks),
                     source=identifier, editor=editor, note=note)
    if app_db is not None:
        app_db.save_dataset(
            result, demand_csv, lots_csv, len(demand), len(weeks),
            metadata=existing.get("metadata"), source=identifier, editor=editor, note=note,
        )
    return {"id": result, "changed": result != identifier}
