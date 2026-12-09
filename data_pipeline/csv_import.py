from datetime import date

import numpy as np

from config import WEEK
from inventory.stock import Lot

def read_csv_files(history_file, lots_file):
    import csv
    from io import StringIO

    def rows(file, columns):
        reader = csv.DictReader(StringIO(file.getvalue().decode("utf-8-sig")))
        if not set(columns).issubset(reader.fieldnames or []):
            raise ValueError("Thiếu cột " + ", ".join(columns))
        return reader

    series = {}
    for row in rows(history_file, ("week", "item", "demand")):
        item = row["item"].strip()
        week = date.fromisoformat(row["week"])
        quantity = int(row["demand"])
        values = series.setdefault(item, {})
        if not item or week.weekday() or quantity < 0 or week in values:
            raise ValueError("Mã trống, tuần trùng, ngày không phải thứ Hai hoặc nhu cầu âm.")
        values[week] = quantity
    if not series:
        raise ValueError("Tệp nhu cầu không có dữ liệu.")
    weeks = sorted(next(iter(series.values())))
    if len(weeks) < 52 or any(b-a != WEEK for a, b in zip(weeks, weeks[1:])):
        raise ValueError("Cần tối thiểu 52 tuần liên tục.")
    if any(sorted(values) != weeks for values in series.values()):
        raise ValueError("Các mã phải có cùng lịch tuần, kể cả tuần nhu cầu bằng 0.")
    lots = {item: [] for item in series}
    seen = set()
    for row in rows(lots_file, ("item", "lot", "quantity", "expiry", "unit_cost")):
        item, code = row["item"].strip(), row["lot"].strip()
        quantity, cost = int(row["quantity"]), float(row["unit_cost"])
        if item not in lots or not code or (item, code) in seen or quantity < 0 or not np.isfinite(cost) or cost < 0:
            raise ValueError("Kiểm tra mã vật tư, mã lô, số lượng và đơn giá.")
        seen.add((item, code))
        lots[item].append(Lot(code, quantity, date.fromisoformat(row["expiry"]), cost))
    return weeks, {item: [series[item][week] for week in weeks] for item in series}, lots
