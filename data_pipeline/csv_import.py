"""Nhập và kiểm tra chất lượng dữ liệu CSV 2 bảng (nhu cầu tuần & tồn kho theo lô) kèm báo lỗi rõ dòng/cột."""

from __future__ import annotations

import csv
from datetime import date
from io import StringIO

import numpy as np

from config import WEEK
from inventory.stock import Lot


def _decode_csv(file, label: str) -> str:
    try:
        return file.getvalue().decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError(f"{label}: không đọc được mã hóa UTF-8 ({error}).") from error


def _parse_rows(file, columns: tuple[str, ...], label: str) -> list[tuple[int, dict[str, str]]]:
    reader = csv.DictReader(StringIO(_decode_csv(file, label)))
    fieldnames = [name.strip() for name in (reader.fieldnames or []) if name]
    missing = [col for col in columns if col not in fieldnames]
    if missing:
        raise ValueError(f"{label}: thiếu cột {', '.join(missing)}.")
    rows: list[tuple[int, dict[str, str]]] = []
    for line_no, raw in enumerate(reader, start=2):
        cleaned = {k.strip(): (v.strip() if isinstance(v, str) else "") for k, v in raw.items() if k}
        if not any(cleaned.values()):
            continue
        rows.append((line_no, cleaned))
    return rows


def read_csv_files(history_file, lots_file):
    series: dict[str, dict[date, int]] = {}
    for line_no, row in _parse_rows(history_file, ("week", "item", "demand"), "Tệp nhu cầu"):
        item = row["item"]
        if not item:
            raise ValueError(f"Tệp nhu cầu dòng {line_no}: mã vật tư không được để trống.")
        try:
            week = date.fromisoformat(row["week"])
        except ValueError as error:
            raise ValueError(
                f"Tệp nhu cầu dòng {line_no} ({item}): ngày tuần '{row['week']}' sai định dạng YYYY-MM-DD."
            ) from error
        if week.weekday() != 0:
            raise ValueError(
                f"Tệp nhu cầu dòng {line_no} ({item}): ngày '{week.isoformat()}' không phải thứ Hai."
            )
        try:
            quantity = int(row["demand"])
        except ValueError as error:
            raise ValueError(
                f"Tệp nhu cầu dòng {line_no} ({item}): nhu cầu '{row['demand']}' không phải số nguyên."
            ) from error
        if quantity < 0:
            raise ValueError(f"Tệp nhu cầu dòng {line_no} ({item}): nhu cầu âm ({quantity}).")
        values = series.setdefault(item, {})
        if week in values:
            raise ValueError(f"Tệp nhu cầu dòng {line_no} ({item}): tuần trùng ({week.isoformat()}).")
        values[week] = quantity

    if not series:
        raise ValueError("Tệp nhu cầu không có dữ liệu.")

    weeks = sorted(next(iter(series.values())))
    if len(weeks) < 52:
        raise ValueError(f"Cần tối thiểu 52 tuần liên tục (hiện chỉ có {len(weeks)} tuần).")
    for prev_week, next_week in zip(weeks, weeks[1:]):
        if next_week - prev_week != WEEK:
            raise ValueError(
                f"Cần tối thiểu 52 tuần liên tục (phát hiện đứt đoạn giữa {prev_week.isoformat()} và {next_week.isoformat()})."
            )
    for item, values in series.items():
        if sorted(values) != weeks:
            raise ValueError(
                f"Các mã phải có cùng lịch tuần, kể cả tuần nhu cầu bằng 0 (mã '{item}' lệch {len(values)}/{len(weeks)} tuần)."
            )

    lots: dict[str, list[Lot]] = {item: [] for item in series}
    seen: set[tuple[str, str]] = set()
    for line_no, row in _parse_rows(lots_file, ("item", "lot", "quantity", "expiry", "unit_cost"), "Tệp lô"):
        item, code = row["item"], row["lot"]
        if item not in lots:
            raise ValueError(f"Tệp lô dòng {line_no}: mã vật tư '{item}' không có trong tệp nhu cầu.")
        if not code:
            raise ValueError(f"Tệp lô dòng {line_no} ({item}): mã lô không được để trống.")
        if (item, code) in seen:
            raise ValueError(f"Tệp lô dòng {line_no} ({item}): trùng mã lô '{code}'.")
        try:
            quantity = int(row["quantity"])
        except ValueError as error:
            raise ValueError(
                f"Tệp lô dòng {line_no} ({item}/{code}): số lượng '{row['quantity']}' không phải số nguyên."
            ) from error
        try:
            cost = float(row["unit_cost"])
        except ValueError as error:
            raise ValueError(
                f"Tệp lô dòng {line_no} ({item}/{code}): đơn giá '{row['unit_cost']}' không hợp lệ."
            ) from error
        if quantity < 0 or not np.isfinite(cost) or cost < 0:
            raise ValueError(
                f"Tệp lô dòng {line_no} ({item}/{code}): kiểm tra số lượng ({quantity}) và đơn giá ({cost})."
            )
        try:
            expiry = date.fromisoformat(row["expiry"])
        except ValueError as error:
            raise ValueError(
                f"Tệp lô dòng {line_no} ({item}/{code}): hạn dùng '{row['expiry']}' sai định dạng YYYY-MM-DD."
            ) from error
        seen.add((item, code))
        lots[item].append(Lot(code, quantity, expiry, cost))

    return weeks, {item: [series[item][week] for week in weeks] for item in series}, lots
