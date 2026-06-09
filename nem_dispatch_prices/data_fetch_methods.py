from __future__ import annotations

from pathlib import Path

import pandas as pd

from . import filters
from .parser import iter_mms_rows
from .processing_maps import table_config
from .time_filters import parse_datetime


def dynamic_data_compiler(
    start_time,
    end_time,
    table_name,
    raw_data_location,
    select_columns=None,
    filter_cols=None,
    filter_values=None,
    fformat="feather",
    keep_csv=True,
    parse_data_types=True,
    rebuild=False,
    **kwargs,
):
    cache_dir = Path(raw_data_location)
    if not cache_dir.is_dir():
        raise ValueError("The raw_data_location provided does not exist.")
    if fformat not in {"csv", "feather", "parquet"}:
        raise ValueError("Argument fformat must be 'csv', 'feather' or 'parquet'")

    table_name = table_name.upper()
    config = table_config(table_name)
    start = parse_datetime(start_time)
    end = parse_datetime(end_time)
    search_start, search_end = config.setup(start, end) if config.setup else (start, end)
    filter_start, filter_end = _filter_window(table_name, start, end, search_start, search_end)
    frames = []

    for year, month, day, _ in config.date_gen(search_start, search_end):
        for source_path in config.downloader(cache_dir, table_name, int(year), month, day, rebuild):
            cache_path = _compiled_cache_path(source_path, table_name, fformat)
            if cache_path.exists() and not rebuild:
                frame = _read_frame(cache_path, fformat)
            else:
                frame = _read_mms_table(source_path, table_name)
                frame = _apply_table_filter(frame, table_name, filter_start, filter_end)
                frame = _perform_column_selection(frame, select_columns)
                _write_frame(frame, cache_path, fformat, **kwargs)
            if not keep_csv:
                source_path.unlink(missing_ok=True)
                if fformat == "csv":
                    cache_path.unlink(missing_ok=True)
            frames.append(frame)

    if not frames:
        raise ValueError(f"No data returned for {table_name}")
    data = pd.concat(frames, ignore_index=True, sort=False)
    data = _apply_table_filter(data, table_name, filter_start, filter_end)
    data = _perform_column_selection(data, select_columns)
    if parse_data_types:
        data = _infer_basic_types(data)
    if filter_cols is not None:
        data = filters.filter_on_column_value(data, filter_cols, filter_values)
    return data.reset_index(drop=True)


def cache_compiler(
    start_time,
    end_time,
    table_name,
    raw_data_location,
    select_columns=None,
    fformat="feather",
    rebuild=False,
    keep_csv=False,
    **kwargs,
):
    if fformat not in {"feather", "parquet"}:
        raise ValueError("Argument fformat must be 'feather' or 'parquet'")
    dynamic_data_compiler(
        start_time,
        end_time,
        table_name,
        raw_data_location,
        select_columns=select_columns,
        fformat=fformat,
        keep_csv=keep_csv,
        parse_data_types=True,
        rebuild=rebuild,
        **kwargs,
    )
    return None


def _read_mms_table(path: Path, table_name: str) -> pd.DataFrame:
    rows = [{column.upper(): value for column, value in row.items()} for row in iter_mms_rows(path, table_name)]
    return pd.DataFrame(rows)


def _filter_window(table_name: str, start, end, search_start, search_end):
    if table_name == "BIDDAYOFFER_D":
        return search_start, search_end
    return start, end


def _apply_table_filter(data: pd.DataFrame, table_name: str, start, end) -> pd.DataFrame:
    if data.empty:
        return data
    if table_name == "DISPATCHPRICE":
        return filters.filter_on_settlementdate(data, start, end)
    if table_name == "BIDDAYOFFER_D":
        return filters.filter_on_settlementdate(data, start, end)
    if table_name == "BIDPEROFFER_D":
        return filters.filter_on_interval_datetime(data, start, end)
    return data


def _perform_column_selection(data: pd.DataFrame, select_columns):
    if select_columns is None or select_columns == "all":
        return data
    columns = [column for column in select_columns if column in data.columns]
    if not columns:
        raise ValueError(f"None of columns {select_columns} are in data.")
    return data.loc[:, columns]


def _compiled_cache_path(source_path: Path, table_name: str, fformat: str) -> Path:
    return source_path.with_name(f"{source_path.stem}.{table_name}.{fformat}")


def _read_frame(path: Path, fformat: str) -> pd.DataFrame:
    if fformat == "csv":
        return pd.read_csv(path)
    if fformat == "feather":
        return pd.read_feather(path)
    if fformat == "parquet":
        return pd.read_parquet(path)
    raise ValueError(fformat)


def _write_frame(data: pd.DataFrame, path: Path, fformat: str, **kwargs) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if fformat == "csv":
        data.to_csv(path, index=False, **kwargs)
    elif fformat == "feather":
        data.reset_index(drop=True).to_feather(path, **kwargs)
    elif fformat == "parquet":
        data.to_parquet(path, index=False, **kwargs)
    else:
        raise ValueError(fformat)


def _infer_basic_types(data: pd.DataFrame) -> pd.DataFrame:
    data = data.copy()
    for column in data.columns:
        if column.endswith("DATE") or column in {"INTERVAL_DATETIME", "LASTCHANGED", "OFFERDATE"}:
            try:
                data[column] = pd.to_datetime(data[column], format="%Y/%m/%d %H:%M:%S")
                continue
            except (TypeError, ValueError):
                pass
        try:
            data[column] = pd.to_numeric(data[column])
        except (TypeError, ValueError):
            pass
    return data
