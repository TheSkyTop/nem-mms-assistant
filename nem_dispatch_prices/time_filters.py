from __future__ import annotations

from datetime import datetime, timedelta


DATETIME_FORMAT = "%Y/%m/%d %H:%M:%S"


def dispatch_date_setup(start_time: str | datetime, end_time: str | datetime) -> tuple[datetime, datetime]:
    start = parse_datetime(start_time)
    start = start - timedelta(hours=4)
    start = start.replace(hour=0, minute=0, second=0, microsecond=0)
    start = start - timedelta(seconds=1)

    end = parse_datetime(end_time)
    end = end - timedelta(hours=4, seconds=1)
    end = end.replace(hour=0, minute=0, second=0, microsecond=0)
    return start, end


def dispatch_half_hour_setup(start_time: str | datetime, end_time: str | datetime) -> tuple[datetime, datetime]:
    start = parse_datetime(start_time)
    start = datetime(
        year=start.year,
        month=start.month,
        day=start.day,
        hour=start.hour,
        minute=(start.minute // 30) * 30,
    )
    return start, parse_datetime(end_time)


def parse_datetime(value: str | datetime) -> datetime:
    if isinstance(value, datetime):
        return value
    for fmt in (DATETIME_FORMAT, "%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            pass
    raise ValueError(f"datetime must be like 'YYYY/MM/DD HH:MM:SS': {value!r}")


def to_aemo_datetime(value: datetime) -> str:
    return value.strftime(DATETIME_FORMAT)


def timestamp_in_range(
    value: str | datetime,
    start_time: datetime | None,
    end_time: datetime | None,
    *,
    start_inclusive: bool = False,
    end_inclusive: bool = True,
) -> bool:
    parsed = parse_datetime(value)
    if start_time is not None:
        if start_inclusive:
            if parsed < start_time:
                return False
        elif parsed <= start_time:
            return False
    if end_time is not None:
        if end_inclusive:
            if parsed > end_time:
                return False
        elif parsed >= end_time:
            return False
    return True


def start_end_overlap(
    row_start: str | datetime,
    row_end: str | datetime,
    start_time: datetime,
    end_time: datetime,
) -> bool:
    parsed_start = parse_datetime(row_start)
    parsed_end = parse_open_end_datetime(row_end)
    return parsed_start < end_time and parsed_end > start_time


def effective_before_end(value: str | datetime, end_time: datetime) -> bool:
    return parse_datetime(value) < end_time


def date_2_interval_datetime(date: str | datetime, period: str | int | float) -> datetime:
    base = parse_datetime(date)
    interval_start = datetime(year=base.year, month=base.month, day=base.day, hour=4)
    return interval_start + timedelta(minutes=float(period) * 30)


def filter_where_sql(column: str, start_param: str = ":start_time", end_param: str = ":end_time") -> str:
    quoted = _quote_identifier(column)
    return f"{quoted} > {start_param} AND {quoted} <= {end_param}"


def overlap_where_sql(
    start_column: str = "START_DATE",
    end_column: str = "END_DATE",
    start_param: str = ":start_time",
    end_param: str = ":end_time",
) -> str:
    return f"{_quote_identifier(start_column)} < {end_param} AND {_quote_identifier(end_column)} > {start_param}"


def latest_effective_records_sql(
    table_name: str,
    date_column: str,
    group_columns: list[str],
    selected_columns: list[str] | None = None,
    start_param: str = ":start_time",
) -> str:
    columns = "*" if selected_columns is None else ", ".join(_quote_identifier(column) for column in selected_columns)
    if group_columns:
        group_sql = ", ".join(_quote_identifier(column) for column in group_columns)
        join_sql = " AND ".join(f"t.{_quote_identifier(column)} = latest.{_quote_identifier(column)}" for column in group_columns)
        return f"""
        SELECT {columns}
        FROM {_quote_identifier(table_name)} t
        JOIN (
            SELECT {group_sql}, MAX({_quote_identifier(date_column)}) AS max_effective_date
            FROM {_quote_identifier(table_name)}
            WHERE {_quote_identifier(date_column)} < {start_param}
            GROUP BY {group_sql}
        ) latest
          ON {join_sql}
         AND t.{_quote_identifier(date_column)} = latest.max_effective_date
        """
    return f"""
    SELECT {columns}
    FROM {_quote_identifier(table_name)}
    WHERE {_quote_identifier(date_column)} = (
        SELECT MAX({_quote_identifier(date_column)})
        FROM {_quote_identifier(table_name)}
        WHERE {_quote_identifier(date_column)} < {start_param}
    )
    """


def _quote_identifier(identifier: str) -> str:
    escaped = identifier.replace('"', '""')
    return f'"{escaped}"'


def parse_open_end_datetime(value: str | datetime) -> datetime:
    if isinstance(value, str) and value.strip() == "2999/12/31 00:00:00":
        return datetime(2100, 12, 31)
    return parse_datetime(value)
