from __future__ import annotations

from calendar import monthrange
from collections.abc import Iterator
from datetime import datetime, timedelta


MONTHS = [f"{month:02d}" for month in range(1, 13)]


def year_and_month_gen(start_time: datetime, end_time: datetime) -> Iterator[tuple[str, str, None, None]]:
    if start_time.day == 1 and start_time.hour == 0 and start_time.minute == 0:
        if start_time.month == 1:
            start_time = start_time.replace(month=12, year=start_time.year - 1)
        else:
            start_time = start_time.replace(month=start_time.month - 1)

    for year in range(start_time.year, end_time.year + 1):
        end_month = end_time.month if year == end_time.year else 12
        start_month = start_time.month - 1 if year == start_time.year else 0
        for month in MONTHS[start_month:end_month]:
            yield str(year), month, None, None


def year_month_day_index_gen(start_time: datetime, end_time: datetime) -> Iterator[tuple[str, str, str, str]]:
    for year in range(start_time.year, end_time.year + 1):
        end_month = end_time.month if year == end_time.year else 12
        start_month = start_time.month - 1 if year == start_time.year else 0
        for month in MONTHS[start_month:end_month]:
            for day in range(1, monthrange(year, int(month))[1] + 1):
                if day < start_time.day and int(month) == start_time.month and year == start_time.year:
                    continue
                if day > end_time.day and int(month) == end_time.month and year == end_time.year:
                    continue
                for hour in range(23, -1, -1):
                    if hour < start_time.hour and int(month) == start_time.month and year == start_time.year and day == start_time.day:
                        continue
                    if hour > end_time.hour and int(month) == end_time.month and year == end_time.year and day == end_time.day:
                        continue
                    for minute in range(55, -1, -5):
                        yield str(year), month, f"{day:02d}", f"{hour:02d}{minute:02d}"


def bid_table_gen(start_time: datetime, end_time: datetime) -> Iterator[tuple[str, str, str | None, None]]:
    if (start_time.year >= 2021 and start_time.month >= 4) or start_time.year >= 2022:
        start_time = start_time - timedelta(days=1)
    elif start_time.day == 1 and start_time.hour == 0 and start_time.minute == 0:
        if start_time.month == 1:
            start_time = start_time.replace(month=12, year=start_time.year - 1)
        else:
            start_time = start_time.replace(month=start_time.month - 1)

    for year in range(start_time.year, end_time.year + 1):
        end_month = end_time.month if year == end_time.year else 12
        start_month = start_time.month - 1 if year == start_time.year else 0
        for month in MONTHS[start_month:end_month]:
            if (year >= 2021 and int(month) >= 4) or year >= 2022:
                for day in range(1, monthrange(year, int(month))[1] + 1):
                    if day < start_time.day and int(month) == start_time.month and year == start_time.year:
                        continue
                    if day > end_time.day and int(month) == end_time.month and year == end_time.year:
                        continue
                    yield str(year), month, f"{day:02d}", None
            else:
                yield str(year), month, None, None


def current_gen(start_time: datetime, end_time: datetime) -> Iterator[tuple[str, str, str, None]]:
    start_time = start_time - timedelta(days=1)
    for year in range(start_time.year, end_time.year + 1):
        end_month = end_time.month if year == end_time.year else 12
        start_month = start_time.month - 1 if year == start_time.year else 0
        for month in MONTHS[start_month:end_month]:
            for day in range(1, monthrange(year, int(month))[1] + 1):
                if day < start_time.day and int(month) == start_time.month and year == start_time.year:
                    continue
                if day > end_time.day and int(month) == end_time.month and year == end_time.year:
                    continue
                yield str(year), month, f"{day:02d}", None
