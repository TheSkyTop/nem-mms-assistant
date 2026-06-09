from __future__ import annotations

from datetime import datetime, timedelta

import pandas as pd


PRIMARY_DATE_COLUMNS = {
    "dummy": "EFFECTIVEDATE",
}
EFFECTIVE_DATE_GROUP_COL = {
    "dummy": ["GENCONID"],
}


def dispatch_date_setup(start_time, end_time):
    start = _parse_datetime(start_time)
    start = start - timedelta(hours=4)
    start = start.replace(hour=0, minute=0, second=0, microsecond=0)
    start = start - timedelta(seconds=1)

    end = _parse_datetime(end_time)
    end = end - timedelta(hours=4, seconds=1)
    end = end.replace(hour=0, minute=0, second=0, microsecond=0)
    return _format_datetime(start), _format_datetime(end)


def dispatch_half_hour_setup(start_time, end_time):
    start = _parse_datetime(start_time)
    start = datetime(
        year=start.year,
        month=start.month,
        day=start.day,
        hour=start.hour,
        minute=(start.minute // 30) * 30,
    )
    return _format_datetime(start), end


def fcas4s_finalise(data, start_time, table_name):
    data = data.copy()
    for column in data.select_dtypes(include=["object", "str"]).columns:
        data[column] = data[column].map(lambda value: value.strip() if isinstance(value, str) else value)
    return data


def most_recent_records_before_start_time(data, start_time, table_name):
    date_col = PRIMARY_DATE_COLUMNS[table_name]
    group_cols = EFFECTIVE_DATE_GROUP_COL[table_name]
    records_from_after_start = data[data[date_col] >= start_time].copy()
    records_from_before_start = data[data[date_col] < start_time].copy()
    records_from_before_start = records_from_before_start.sort_values(date_col)
    if group_cols:
        most_recent_from_before_start = records_from_before_start.groupby(group_cols, as_index=False).last()
        merge_cols = group_cols + [date_col]
        most_recent_from_before_start = pd.merge(
            most_recent_from_before_start.loc[:, merge_cols],
            records_from_before_start,
            "inner",
            merge_cols,
        )
    else:
        most_recent_from_before_start = records_from_before_start.tail(1)
    return pd.concat([records_from_after_start, most_recent_from_before_start], sort=False)


def drop_duplicates_by_primary_key(data, start_time, table_name, primary_keys=None):
    if primary_keys is None:
        raise ValueError("primary_keys must be supplied for this project-local wrapper")
    return data.drop_duplicates(primary_keys)


def convert_genconid_effectivedate_to_datetime_format(data, start_time, table_name):
    data = data.copy()
    if "GENCONID_EFFECTIVEDATE" in data.columns:
        data["GENCONID_EFFECTIVEDATE"] = pd.to_datetime(data["GENCONID_EFFECTIVEDATE"], format="%Y/%m/%d %H:%M:%S")
    return data


def _parse_datetime(value):
    if isinstance(value, datetime):
        return value
    return datetime.strptime(value, "%Y/%m/%d %H:%M:%S")


def _format_datetime(value):
    return value.isoformat().replace("-", "/").replace("T", " ")
