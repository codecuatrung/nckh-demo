"""Lịch ngày lễ/Tết Việt Nam và số ngày làm việc trong tuần (phục vụ đặc trưng lịch & Bảng 15.4)."""

from __future__ import annotations

from datetime import date, timedelta

# Mùng 1 Tết Nguyên đán (dương lịch) cho giai đoạn 2020–2030
LUNAR_NEW_YEAR: dict[int, date] = {
    2020: date(2020, 1, 25),
    2021: date(2021, 2, 12),
    2022: date(2022, 2, 1),
    2023: date(2023, 1, 22),
    2024: date(2024, 2, 10),
    2025: date(2025, 1, 29),
    2026: date(2026, 2, 17),
    2027: date(2027, 2, 6),
    2028: date(2028, 1, 26),
    2029: date(2029, 2, 13),
    2030: date(2030, 2, 3),
}

# Giỗ Tổ Hùng Vương (10/3 âm lịch — ngày dương lịch)
HUNG_KINGS_DAY: dict[int, date] = {
    2020: date(2020, 4, 2),
    2021: date(2021, 4, 21),
    2022: date(2022, 4, 10),
    2023: date(2023, 4, 29),
    2024: date(2024, 4, 18),
    2025: date(2025, 4, 7),
    2026: date(2026, 4, 26),
    2027: date(2027, 4, 16),
    2028: date(2028, 4, 4),
    2029: date(2029, 4, 23),
    2030: date(2030, 4, 12),
}


def holidays_for_year(year: int) -> set[date]:
    days = {
        date(year, 1, 1),   # Tết Dương lịch
        date(year, 4, 30),  # Ngày Giải phóng miền Nam
        date(year, 5, 1),   # Quốc tế Lao động
        date(year, 9, 2),   # Quốc khánh
        date(year, 9, 3),   # Nghỉ Quốc khánh (2 ngày)
    }
    tet = LUNAR_NEW_YEAR.get(year)
    if tet is not None:
        # Nghỉ Tết Nguyên đán: từ 29/30 Tết đến mùng 4 Tết
        for offset in range(-1, 5):
            days.add(tet + timedelta(days=offset))
    hung = HUNG_KINGS_DAY.get(year)
    if hung is not None:
        days.add(hung)
    return days


_CACHE: dict[int, set[date]] = {}


def is_holiday(day: date) -> bool:
    if day.year not in _CACHE:
        _CACHE[day.year] = holidays_for_year(day.year)
    return day in _CACHE[day.year]


def week_calendar_info(monday: date) -> tuple[int, int]:
    """Trả về (working_days, is_holiday_week) cho tuần bắt đầu từ thứ Hai."""
    holiday_found = False
    working = 0
    for offset in range(7):
        day = monday + timedelta(days=offset)
        hol = is_holiday(day)
        if hol:
            holiday_found = True
        if day.weekday() < 5 and not hol:
            working += 1
    return working, int(holiday_found)
