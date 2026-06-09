from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError, URLError

from .aemo import download_current_dispatch_reports, download_dispatchprice_month, iter_months
from .aemo import download_table_month_chunks
from .load import import_bid_file, import_dispatchprice_dataframe, import_file, import_mms_dataframe, import_mms_table_file
from .processing_maps import table_config
from .qa import ParsedQuestion, _find_duid
from .schema import init_db
from .watchlist import seed_default_watchlist, watchlist_duids


def auto_load_for_question(
    conn: sqlite3.Connection,
    question: str,
    cache_dir: Path,
    limit_days: int = 31,
    rebuild: bool = False,
) -> int:
    parsed = ParsedQuestion.from_text(question, 50)
    end_time = parsed.end_time or datetime.now().replace(microsecond=0)
    start_time = parsed.start_time or (end_time - timedelta(days=limit_days))
    if start_time < end_time - timedelta(days=limit_days):
        start_time = end_time - timedelta(days=limit_days)

    init_db(conn)
    cache_dir.mkdir(parents=True, exist_ok=True)

    if not rebuild and _cache_sufficient_for_question(conn, parsed, start_time, end_time):
        return 0

    if parsed.intent == "monthly_bid_stats":
        return _load_bids(conn, cache_dir, start_time, end_time, rebuild, _target_duids(question))
    if parsed.intent in {"daily_bid_monitor", "generator_snapshot", "generator_bid_detail"}:
        return (
            _load_bids(conn, cache_dir, start_time, end_time, rebuild, _target_duids(question))
            + _load_dispatch_prices(conn, cache_dir, start_time, end_time, rebuild)
            + _load_core_mms(conn, cache_dir, start_time, end_time, ("DISPATCHLOAD", "DISPATCH_UNIT_SCADA", "DISPATCHREGIONSUM"), rebuild, _target_duids(question))
        )
    if parsed.intent in {"latest_prices", "regional_price_summary"}:
        return _load_dispatch_prices(conn, cache_dir, start_time, end_time, rebuild)
    if parsed.intent == "unit_quantity":
        return _load_core_mms(conn, cache_dir, start_time, end_time, ("DISPATCHLOAD", "DISPATCH_UNIT_SCADA"), rebuild, _target_duids(question))
    if parsed.intent == "regional_quantity":
        return _load_core_mms(conn, cache_dir, start_time, end_time, ("DISPATCHREGIONSUM",), rebuild)
    if parsed.intent == "loss_factors":
        return _load_core_mms(conn, cache_dir, start_time, end_time, ("DUDETAIL",), rebuild, _target_duids(question))
    if parsed.intent == "generator_info":
        return 0
    return 0


def _load_dispatch_prices(
    conn: sqlite3.Connection,
    cache_dir: Path,
    start_time: datetime,
    end_time: datetime,
    rebuild: bool,
) -> int:
    total = 0
    total += _load_current_dispatch_reports(conn, cache_dir, start_time, end_time, rebuild, ("DISPATCHPRICE",))
    for year, month in iter_months(start_time, end_time):
        try:
            path = download_dispatchprice_month(cache_dir, year, month, rebuild=rebuild)
        except HTTPError as exc:
            if exc.code in {400, 403, 404}:
                continue
            raise
        except URLError:
            continue
        total += import_file(conn, path, start_time=start_time, end_time=end_time)
    return total


def _load_bids(
    conn: sqlite3.Connection,
    cache_dir: Path,
    start_time: datetime,
    end_time: datetime,
    rebuild: bool,
    target_duids: set[str] | None = None,
) -> int:
    duids = target_duids or watchlist_duids(conn, None)
    if not duids:
        seed_default_watchlist(conn)
        duids = watchlist_duids(conn, None)
    duid_filter = None if target_duids and len(target_duids) > 300 else duids
    total = 0
    for table_name in ("BIDDAYOFFER_D", "BIDPEROFFER_D"):
        config = table_config(table_name)
        search_start, search_end = config.setup(start_time, end_time) if config.setup else (start_time, end_time)
        for year_text, month_text, day_text, _ in config.date_gen(search_start, search_end):
            try:
                paths = config.downloader(cache_dir, table_name, int(year_text), month_text, day_text, rebuild)
            except FileNotFoundError:
                continue
            except URLError:
                continue
            for path in paths:
                table_start = None if table_name == "BIDDAYOFFER_D" else start_time
                table_end = None if table_name == "BIDDAYOFFER_D" else end_time
                total += import_bid_file(conn, table_name, path, start_time=table_start, end_time=table_end, duids=duid_filter)
    return total


def _load_core_mms(
    conn: sqlite3.Connection,
    cache_dir: Path,
    start_time: datetime,
    end_time: datetime,
    tables: tuple[str, ...],
    rebuild: bool,
    target_duids: set[str] | None = None,
) -> int:
    total = 0
    if "DISPATCHREGIONSUM" in tables:
        total += _load_current_dispatch_reports(conn, cache_dir, start_time, end_time, rebuild, ("DISPATCHREGIONSUM",))
    for table in tables:
        if table == "DUDETAIL" and target_duids:
            total += _load_dudetail_for_duids(conn, cache_dir, end_time, rebuild, target_duids)
            continue
        table_total = 0
        duids = target_duids if target_duids and table in {"DISPATCHLOAD", "DISPATCH_UNIT_SCADA", "DUDETAIL"} else None
        if duids is None and table in {"DISPATCHLOAD", "DISPATCH_UNIT_SCADA", "DUDETAIL"}:
            duids = watchlist_duids(conn, None)
        if table == "DISPATCHLOAD":
            imported = _load_next_day_dispatchload_via_nemosis(conn, cache_dir, start_time, end_time, duids or None)
            table_total += imported
            total += imported
        if table == "DISPATCH_UNIT_SCADA":
            imported = _load_intermittent_scada_via_nemosis(conn, cache_dir, start_time, end_time, duids or None)
            table_total += imported
            total += imported
        for year, month in iter_months(start_time, end_time):
            if table in {"DISPATCHLOAD", "DISPATCH_UNIT_SCADA", "DISPATCHREGIONSUM"} and _is_current_month(year, month):
                continue
            try:
                paths = download_table_month_chunks(cache_dir, table, year, month, rebuild=rebuild)
            except HTTPError as exc:
                if exc.code in {400, 403, 404}:
                    continue
                raise
            except URLError:
                continue
            for path in paths:
                imported = import_mms_table_file(conn, table, path, start_time=start_time, end_time=end_time, duids=duids or None)
                table_total += imported
                total += imported
        if (
            table_total == 0
            and table in {"DISPATCHLOAD", "DISPATCH_UNIT_SCADA", "DISPATCHREGIONSUM"}
            and not _window_is_current_month_only(start_time, end_time)
        ):
            total += _load_core_mms_via_nemosis(conn, cache_dir, table, start_time, end_time, duids or None)
    return total


def _load_current_dispatch_reports(
    conn: sqlite3.Connection,
    cache_dir: Path,
    start_time: datetime,
    end_time: datetime,
    rebuild: bool,
    tables: tuple[str, ...],
) -> int:
    try:
        paths = download_current_dispatch_reports(cache_dir, start_time, end_time, rebuild=rebuild)
    except (HTTPError, URLError):
        return 0
    total = 0
    for path in paths:
        if "DISPATCHPRICE" in tables:
            total += import_file(conn, path, start_time=start_time, end_time=end_time)
        if "DISPATCHREGIONSUM" in tables:
            total += import_mms_table_file(conn, "DISPATCHREGIONSUM", path, start_time=start_time, end_time=end_time)
    return total


def _target_duids(question: str) -> set[str] | None:
    duid = _find_duid(question)
    return {duid} if duid else None


def _cache_sufficient_for_question(
    conn: sqlite3.Connection,
    parsed: ParsedQuestion,
    start_time: datetime,
    end_time: datetime,
) -> bool:
    duid = _find_duid(parsed.text)
    if parsed.intent in {"daily_bid_monitor", "generator_snapshot", "generator_bid_detail"}:
        if duid and not _has_rows(
            conn,
            "bid_per_offer",
            "interval_datetime",
            start_time,
            end_time,
            "duid = ? AND bidtype = ?",
            (duid, parsed.bidtype),
        ):
            return False
        return _has_rows(conn, "dispatch_price_effective", "settlementdate", start_time, end_time)
    if parsed.intent in {"latest_prices", "regional_price_summary"}:
        return _has_rows(conn, "dispatch_price_effective", "settlementdate", start_time, end_time)
    if parsed.intent == "unit_quantity":
        if not duid:
            return False
        return (
            _has_rows(conn, "dispatch_load", "settlementdate", start_time, end_time, "duid = ?", (duid,))
            or _has_rows(conn, "dispatch_unit_scada", "settlementdate", start_time, end_time, "duid = ?", (duid,))
        )
    if parsed.intent == "regional_quantity":
        return _has_rows(conn, "dispatchregionsum", "settlementdate", start_time, end_time)
    if parsed.intent == "loss_factors" and duid:
        return _has_rows(conn, "dudetail", "effectivedate", datetime(2000, 1, 1), end_time, "duid = ?", (duid,))
    return False


def _has_rows(
    conn: sqlite3.Connection,
    table: str,
    date_col: str,
    start_time: datetime,
    end_time: datetime,
    extra_where: str | None = None,
    extra_params: tuple[object, ...] = (),
) -> bool:
    where = [f"{date_col} > ?", f"{date_col} <= ?"]
    params: list[object] = [_format_time(start_time), _format_time(end_time)]
    if extra_where:
        where.append(extra_where)
        params.extend(extra_params)
    try:
        row = conn.execute(
            f"SELECT 1 FROM {table} WHERE {' AND '.join(where)} LIMIT 1",
            tuple(params),
        ).fetchone()
    except sqlite3.Error:
        return False
    return row is not None


def _load_dispatch_prices_via_nemosis(
    conn: sqlite3.Connection,
    cache_dir: Path,
    start_time: datetime,
    end_time: datetime,
) -> int:
    try:
        from nemosis import data_fetch_methods
    except ImportError:
        return 0
    try:
        data = data_fetch_methods.dynamic_data_compiler(
            _format_time(start_time),
            _format_time(end_time),
            "DISPATCHPRICE",
            str(cache_dir),
            select_columns=[
                "SETTLEMENTDATE",
                "REGIONID",
                "INTERVENTION",
                "RUNNO",
                "DISPATCHINTERVAL",
                "RRP",
            ],
        )
    except Exception:
        return 0
    return import_dispatchprice_dataframe(conn, data, "nemosis:DISPATCHPRICE", start_time=start_time, end_time=end_time)


def _load_core_mms_via_nemosis(
    conn: sqlite3.Connection,
    cache_dir: Path,
    table: str,
    start_time: datetime,
    end_time: datetime,
    duids: set[str] | None = None,
) -> int:
    try:
        from nemosis import data_fetch_methods
    except ImportError:
        return 0
    filter_cols = None
    filter_values = None
    if duids and table in {"DISPATCHLOAD", "DISPATCH_UNIT_SCADA", "DUDETAIL"}:
        filter_cols = ("DUID",)
        filter_values = (sorted(duids),)
    try:
        data = data_fetch_methods.dynamic_data_compiler(
            _format_time(start_time),
            _format_time(end_time),
            table,
            str(cache_dir),
            select_columns=_nemosis_columns(table),
            filter_cols=filter_cols,
            filter_values=filter_values,
        )
    except Exception:
        return 0
    return import_mms_dataframe(conn, table, data, f"nemosis:{table}", start_time=start_time, end_time=end_time, duids=duids)


def _load_next_day_dispatchload_via_nemosis(
    conn: sqlite3.Connection,
    cache_dir: Path,
    start_time: datetime,
    end_time: datetime,
    duids: set[str] | None = None,
) -> int:
    try:
        from nemosis import data_fetch_methods
    except ImportError:
        return 0
    filter_cols = None
    filter_values = None
    if duids:
        filter_cols = ("DUID",)
        filter_values = (sorted(duids),)
    try:
        data = data_fetch_methods.dynamic_data_compiler(
            _format_time(start_time),
            _format_time(end_time),
            "NEXT_DAY_DISPATCHLOAD",
            str(cache_dir),
            select_columns=[
                "SETTLEMENTDATE",
                "DUID",
                "INTERVENTION",
                "TOTALCLEARED",
                "INITIALMW",
                "AVAILABILITY",
                "SEMIDISPATCHCAP",
            ],
            filter_cols=filter_cols,
            filter_values=filter_values,
        )
    except Exception:
        return 0
    return import_mms_dataframe(conn, "DISPATCHLOAD", data, "nemosis:NEXT_DAY_DISPATCHLOAD", start_time=start_time, end_time=end_time, duids=duids)


def _load_intermittent_scada_via_nemosis(
    conn: sqlite3.Connection,
    cache_dir: Path,
    start_time: datetime,
    end_time: datetime,
    duids: set[str] | None = None,
) -> int:
    try:
        import pandas as pd
        from nemosis import data_fetch_methods
    except ImportError:
        return 0
    filter_cols = None
    filter_values = None
    if duids:
        filter_cols = ("DUID",)
        filter_values = (sorted(duids),)
    try:
        data = data_fetch_methods.dynamic_data_compiler(
            _format_time(start_time),
            _format_time(end_time),
            "INTERMITTENT_GEN_SCADA",
            str(cache_dir),
            select_columns=["RUN_DATETIME", "DUID", "SCADA_TYPE", "SCADA_VALUE"],
            filter_cols=filter_cols,
            filter_values=filter_values,
        )
    except Exception:
        return 0
    if data.empty:
        return 0
    scada_type = data["SCADA_TYPE"].astype(str).str.strip().str.lower()
    usable = scada_type.isin({"scada", "scadavalue", "mw", "actual_mw", "generation_mw"})
    usable = usable | scada_type.str.contains("scada", na=False)
    if not usable.any():
        return 0
    frame = pd.DataFrame(
        {
            "SETTLEMENTDATE": data.loc[usable, "RUN_DATETIME"],
            "DUID": data.loc[usable, "DUID"],
            "SCADAVALUE": data.loc[usable, "SCADA_VALUE"],
        }
    )
    return import_mms_dataframe(conn, "DISPATCH_UNIT_SCADA", frame, "nemosis:INTERMITTENT_GEN_SCADA", start_time=start_time, end_time=end_time, duids=duids)


def _load_dudetail_for_duids(
    conn: sqlite3.Connection,
    cache_dir: Path,
    end_time: datetime,
    rebuild: bool,
    duids: set[str],
) -> int:
    missing = _missing_dudetail_duids(conn, duids)
    if not missing:
        return 0
    start_time = datetime(2010, 1, 1)
    total = 0
    for year, month in iter_months(start_time, end_time):
        if not missing:
            break
        try:
            paths = download_table_month_chunks(cache_dir, "DUDETAIL", year, month, rebuild=rebuild)
        except (HTTPError, URLError):
            continue
        for path in paths:
            total += import_mms_table_file(conn, "DUDETAIL", path, start_time=None, end_time=None, duids=missing)
        missing = _missing_dudetail_duids(conn, duids)
    if missing:
        total += _load_core_mms_via_nemosis(conn, cache_dir, "DUDETAIL", start_time, end_time, missing)
    return total


def _missing_dudetail_duids(conn: sqlite3.Connection, duids: set[str]) -> set[str]:
    if not duids:
        return set()
    placeholders = ", ".join("?" for _ in duids)
    existing = {
        row[0]
        for row in conn.execute(
            f"SELECT DISTINCT duid FROM dudetail WHERE duid IN ({placeholders})",
            tuple(sorted(duids)),
        )
    }
    return set(duids) - existing


def _nemosis_columns(table: str) -> list[str]:
    return {
        "DISPATCHLOAD": [
            "SETTLEMENTDATE",
            "DUID",
            "INTERVENTION",
            "DISPATCHINTERVAL",
            "TOTALCLEARED",
            "INITIALMW",
            "AVAILABILITY",
            "SEMIDISPATCHCAP",
        ],
        "DISPATCH_UNIT_SCADA": ["SETTLEMENTDATE", "DUID", "SCADAVALUE"],
        "DISPATCHREGIONSUM": [
            "SETTLEMENTDATE",
            "REGIONID",
            "INTERVENTION",
            "TOTALDEMAND",
            "AVAILABLEGENERATION",
            "AVAILABLELOAD",
            "DISPATCHABLEGENERATION",
            "DISPATCHABLELOAD",
        ],
        "DUDETAIL": [
            "EFFECTIVEDATE",
            "DUID",
            "VERSIONNO",
            "CONNECTIONPOINTID",
            "REGIONID",
            "TRANSMISSIONLOSSFACTOR",
            "DISTRIBUTIONLOSSFACTOR",
            "MAXCAPACITY",
            "STARTTYPE",
        ],
    }[table]


def _format_time(value: datetime) -> str:
    return value.strftime("%Y/%m/%d %H:%M:%S")


def _is_current_month(year: int, month: int) -> bool:
    now = datetime.now()
    return year == now.year and month == now.month


def _window_is_current_month_only(start_time: datetime, end_time: datetime) -> bool:
    now = datetime.now()
    return (
        start_time.year == now.year
        and end_time.year == now.year
        and start_time.month == now.month
        and end_time.month == now.month
    )
