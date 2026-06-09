from __future__ import annotations

from datetime import datetime, timedelta

import pandas as pd


OPEN_END_DATE = "2999/12/31 00:00:00"
OPEN_END_REPLACEMENT = "2100/12/31 00:00:00"


def filter_on_start_and_end_date(data, start_time, end_time):
    data = data.copy()
    data["START_DATE"] = _parse_datetime_series(data["START_DATE"])
    data["END_DATE"] = data["END_DATE"].where(data["END_DATE"] != OPEN_END_DATE, OPEN_END_REPLACEMENT)
    data["END_DATE"] = _parse_datetime_series(data["END_DATE"])
    result = data[(data["START_DATE"] < end_time) & (data["END_DATE"] > start_time)]
    return _normalise_empty_datetime_precision(result, ("START_DATE", "END_DATE"))


def filter_on_effective_date(data, start_time, end_time):
    data = data.copy()
    data["EFFECTIVEDATE"] = _parse_datetime_series(data["EFFECTIVEDATE"])
    result = data[data["EFFECTIVEDATE"] < end_time]
    return _normalise_empty_datetime_precision(result, ("EFFECTIVEDATE",))


def filter_on_settlementdate(data, start_time, end_time):
    return _filter_on_datetime_column(data, "SETTLEMENTDATE", start_time, end_time)


def filter_on_run_datetime(data, start_time, end_time):
    return _filter_on_datetime_column(data, "RUN_DATETIME", start_time, end_time)


def filter_on_timestamp(data, start_time, end_time):
    data = data.copy()
    try:
        data["TIMESTAMP"] = _parse_datetime_series(data["TIMESTAMP"])
    except ValueError:
        median_length = data["TIMESTAMP"].str.len().median()
        data = data.loc[data["TIMESTAMP"].str.len() >= median_length, :].copy()
        data["TIMESTAMP"] = _parse_datetime_series(data["TIMESTAMP"])
    result = data[(data["TIMESTAMP"] > start_time) & (data["TIMESTAMP"] <= end_time)]
    return _normalise_empty_datetime_precision(result, ("TIMESTAMP",))


def filter_on_interval_datetime(data, start_time, end_time):
    return _filter_on_datetime_column(data, "INTERVAL_DATETIME", start_time, end_time)


def filter_on_date_and_period(data, start_time, end_time):
    data = construct_interval_datetime_from_period_id(data)
    return data[
        (data["SETTLEMENTDATE"] > start_time)
        & (data["SETTLEMENTDATE"] - timedelta(minutes=30) <= end_time)
    ]


def filter_on_date_and_peroid(data, start_time, end_time):
    return filter_on_date_and_period(data, start_time, end_time)


def filter_on_date_and_interval(data, start_time, end_time):
    return filter_on_settlementdate(data, start_time, end_time)


def filter_on_last_changed(data, start_time, end_time):
    data = data.copy()
    data["LASTCHANGED"] = _parse_datetime_series(data["LASTCHANGED"])
    result = data[data["LASTCHANGED"] < end_time]
    return _normalise_empty_datetime_precision(result, ("LASTCHANGED",))


def filter_on_column_value(data, filter_cols, filter_values):
    for filter_col, values in zip(filter_cols, filter_values):
        if values is not None:
            data = data[data[filter_col].isin(values)]
    return data


def construct_interval_datetime_from_period_id(data):
    data = data.copy()
    data["SETTLEMENTDATE"] = [
        date_2_interval_datetime(date, period)
        for date, period in zip(data["SETTLEMENTDATE"], data["PERIODID"])
    ]
    return data


def date_2_interval_datetime(date, period):
    datetime_obj = datetime.strptime(date, "%Y/%m/%d %H:%M:%S") if isinstance(date, str) else date
    interval_start = datetime(year=datetime_obj.year, month=datetime_obj.month, day=datetime_obj.day, hour=4)
    return interval_start + timedelta(minutes=float(period) * 30)


def _filter_on_datetime_column(data, column, start_time, end_time):
    data = data.copy()
    data[column] = _parse_datetime_series(data[column])
    result = data[(data[column] > start_time) & (data[column] <= end_time)]
    return _normalise_empty_datetime_precision(result, (column,))


def _parse_datetime_series(series):
    try:
        return pd.to_datetime(series, format="%Y/%m/%d %H:%M:%S")
    except ValueError:
        return pd.to_datetime(series, format="mixed")


def _normalise_empty_datetime_precision(data, columns):
    if not data.empty:
        return data
    data = data.copy()
    for column in columns:
        data[column] = data[column].astype("datetime64[s]")
    return data
