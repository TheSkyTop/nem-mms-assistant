from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime
from pathlib import Path

from .aemo import (
    archive_dispatchprice_url,
    dispatchprice_archive_path,
    download,
    download_dispatchprice_month,
    download_table_month_chunks,
    iter_months,
)
from .autoload import auto_load_for_question
from .load import import_bid_file, import_file, import_mms_table_file
from .custom_tables import query_monthly_bid_stats
from .maintenance import sync_recent_operational_data
from .metadata import import_closure_workbook, import_power_plants_workbook
from .processing_maps import table_config
from .qa import answer_question
from .schema import connect, init_db
from .time_filters import dispatch_date_setup, parse_datetime
from .watchlist import import_watchlist_csv, seed_default_watchlist, watchlist_duids


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Import AEMO MMSDM DISPATCHPRICE data into SQLite.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init-db", help="Create or migrate the SQLite schema.")
    init_parser.add_argument("db", help="SQLite database path.")

    file_parser = subparsers.add_parser("import-file", help="Import a local AEMO MMSDM ZIP or CSV file.")
    file_parser.add_argument("path", help="Path to PUBLIC_DVD_DISPATCHPRICE ZIP or CSV.")
    file_parser.add_argument("--db", default="data/nem_prices.sqlite", help="SQLite database path.")

    month_parser = subparsers.add_parser("import-month", help="Download and import one historical month.")
    month_parser.add_argument("month", help="Month in YYYY-MM format.")
    month_parser.add_argument("--db", default="data/nem_prices.sqlite", help="SQLite database path.")
    month_parser.add_argument("--cache-dir", default="data/cache", help="Directory for downloaded ZIP files.")
    month_parser.add_argument("--rebuild", action="store_true", help="Re-download even when a cached ZIP exists.")

    range_parser = subparsers.add_parser("import-range", help="Download, cache, and import dispatch prices for a time range.")
    range_parser.add_argument("start_time", help="Inclusive start, e.g. '2024/01/01 00:05:00'.")
    range_parser.add_argument("end_time", help="Inclusive end, e.g. '2024/01/31 23:55:00'.")
    range_parser.add_argument("--db", default="data/nem_prices.sqlite", help="SQLite database path.")
    range_parser.add_argument("--cache-dir", default="data/cache", help="Directory for downloaded ZIP files.")
    range_parser.add_argument("--rebuild", action="store_true", help="Re-download cached monthly ZIPs.")
    range_parser.add_argument("--dispatch-day-padding", action="store_true", help="Expand the source search window to NEM dispatch-day boundaries.")

    query_parser = subparsers.add_parser("query", help="Print recent imported prices.")
    query_parser.add_argument("--db", default="data/nem_prices.sqlite", help="SQLite database path.")
    query_parser.add_argument("--region", default=None, help="Region ID, e.g. NSW1.")
    query_parser.add_argument("--limit", type=int, default=20)

    seed_parser = subparsers.add_parser("seed-watchlist", help="Seed an editable example battery/generator DUID watchlist.")
    seed_parser.add_argument("--db", default="data/nem_prices.sqlite", help="SQLite database path.")

    watchlist_parser = subparsers.add_parser("import-watchlist", help="Import DUID watchlist CSV.")
    watchlist_parser.add_argument("path", help="CSV with duid, unit_group, and optional unit_name, technology, regionid, notes.")
    watchlist_parser.add_argument("--db", default="data/nem_prices.sqlite", help="SQLite database path.")

    closure_parser = subparsers.add_parser("import-closure", help="Import AEMO generating unit expected closure workbook.")
    closure_parser.add_argument("path", help="Path to Generating Unit Expected Closure Year workbook.")
    closure_parser.add_argument("--db", default="data/nem_prices.sqlite", help="SQLite database path.")

    plant_parser = subparsers.add_parser("import-power-plants", help="Import generator fuel, state, and capacity workbook.")
    plant_parser.add_argument("path", help="Path to Australian Power Plants Data workbook.")
    plant_parser.add_argument("--db", default="data/nem_prices.sqlite", help="SQLite database path.")

    mms_parser = subparsers.add_parser("import-mms-range", help="Import supported MMS operational tables for a time range.")
    mms_parser.add_argument("table", choices=["DISPATCHLOAD", "DISPATCHREGIONSUM", "DISPATCH_UNIT_SCADA", "DUDETAIL"])
    mms_parser.add_argument("start_time")
    mms_parser.add_argument("end_time")
    mms_parser.add_argument("--db", default="data/nem_prices.sqlite")
    mms_parser.add_argument("--cache-dir", default="data/cache")
    mms_parser.add_argument("--duids", default=None)
    mms_parser.add_argument("--rebuild", action="store_true")

    bid_parser = subparsers.add_parser("import-bids-range", help="Download and import public bid data for selected DUIDs.")
    bid_parser.add_argument("start_time", help="Inclusive start, e.g. '2024/01/01 00:05:00'.")
    bid_parser.add_argument("end_time", help="Inclusive end, e.g. '2024/01/02 00:00:00'.")
    bid_parser.add_argument("--db", default="data/nem_prices.sqlite", help="SQLite database path.")
    bid_parser.add_argument("--cache-dir", default="data/cache", help="Directory for downloaded ZIP files.")
    bid_parser.add_argument("--duids", default=None, help="Comma-separated DUIDs. Defaults to unit_watchlist.")
    bid_parser.add_argument("--groups", default=None, help="Comma-separated unit_watchlist groups, e.g. battery,traditional.")
    bid_parser.add_argument("--rebuild", action="store_true", help="Re-download cached monthly ZIPs.")

    summary_parser = subparsers.add_parser("bid-summary", help="Compare ENERGY bid availability and price bands.")
    summary_parser.add_argument("--db", default="data/nem_prices.sqlite", help="SQLite database path.")
    summary_parser.add_argument("--start-time", default=None, help="Inclusive start datetime.")
    summary_parser.add_argument("--end-time", default=None, help="Inclusive end datetime.")
    summary_parser.add_argument("--groups", default=None, help="Comma-separated groups to include.")
    summary_parser.add_argument("--limit", type=int, default=50)

    monthly_parser = subparsers.add_parser("bid-monthly-stats", help="Monthly battery vs generator bid statistics.")
    monthly_parser.add_argument("--db", default="data/nem_prices.sqlite", help="SQLite database path.")
    monthly_parser.add_argument("--start-time", default=None, help="Exclusive start datetime.")
    monthly_parser.add_argument("--end-time", default=None, help="Inclusive end datetime.")
    monthly_parser.add_argument("--groups", default=None, help="Comma-separated groups to include.")
    monthly_parser.add_argument("--bidtype", default="ENERGY", help="Bid type, e.g. ENERGY, RAISE6SEC.")
    monthly_parser.add_argument("--limit", type=int, default=200)

    ask_parser = subparsers.add_parser("ask", help="Ask a plain-English question about imported MMS data.")
    ask_parser.add_argument("question", help="Question, e.g. 'average price in NSW1 from 2024/01/01 to 2024/01/31'.")
    ask_parser.add_argument("--db", default="data/nem_prices.sqlite", help="SQLite database path.")
    ask_parser.add_argument("--limit", type=int, default=50)
    ask_parser.add_argument("--show-sql", action="store_true", help="Show the SQL template used for supported questions.")
    ask_parser.add_argument("--auto-load", action="store_true", help="Download/import up to the latest month of data needed by the question.")
    ask_parser.add_argument("--cache-dir", default="data/cache", help="Directory for downloaded ZIP files.")

    sync_parser = subparsers.add_parser("sync-recent", help="Refresh recent MMS data for all known generators.")
    sync_parser.add_argument("--db", default="data/nem_prices.sqlite", help="SQLite database path.")
    sync_parser.add_argument("--cache-dir", default="data/cache", help="Directory for downloaded ZIP files.")
    sync_parser.add_argument("--days", type=int, default=7, help="Recent days to keep fresh.")
    sync_parser.add_argument("--rebuild", action="store_true", help="Re-download cached source files.")
    sync_parser.add_argument("--skip-dudetail", action="store_true", help="Skip DUDETAIL foundation sync.")

    args = parser.parse_args(argv)

    if args.command == "init-db":
        db_path = Path(args.db)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(connect(str(db_path))) as conn:
            init_db(conn)
        print(f"Initialized {db_path}")
        return

    if args.command == "import-file":
        db_path = Path(args.db)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(connect(str(db_path))) as conn:
            rows = import_file(conn, Path(args.path))
        print(f"Imported {rows} rows from {args.path} into {db_path}")
        return

    if args.command == "import-month":
        year, month = parse_month(args.month)
        url = archive_dispatchprice_url(year, month)
        cache_dir = Path(args.cache_dir)
        cache_path = dispatchprice_archive_path(cache_dir, year, month)
        if cache_path.exists() and not args.rebuild:
            print(f"Using cached {cache_path}")
        else:
            print(f"Downloading {url}")
            download(url, cache_path)
        db_path = Path(args.db)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(connect(str(db_path))) as conn:
            rows = import_file(conn, cache_path)
        print(f"Imported {rows} rows from {cache_path} into {db_path}")
        return

    if args.command == "import-range":
        start_time = parse_datetime_arg(args.start_time)
        end_time = parse_datetime_arg(args.end_time)
        if end_time < start_time:
            raise SystemExit("end_time must be greater than or equal to start_time")
        search_start, search_end = dispatch_date_setup(start_time, end_time) if args.dispatch_day_padding else (start_time, end_time)

        cache_dir = Path(args.cache_dir)
        db_path = Path(args.db)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        total = 0
        with closing(connect(str(db_path))) as conn:
            for year, month in iter_months(search_start, search_end):
                cache_path = download_dispatchprice_month(cache_dir, year, month, rebuild=args.rebuild)
                rows = import_file(conn, cache_path, start_time=start_time, end_time=end_time)
                total += rows
                print(f"Imported {rows} rows from {cache_path}")
        print(f"Imported {total} rows into {db_path}")
        return

    if args.command == "query":
        with closing(connect(args.db)) as conn:
            for row in query_prices(conn, args.region, args.limit):
                print("\t".join("" if value is None else str(value) for value in row))
        return

    if args.command == "seed-watchlist":
        db_path = Path(args.db)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(connect(str(db_path))) as conn:
            init_db(conn)
            rows = seed_default_watchlist(conn)
        print(f"Seeded {rows} watchlist rows in {db_path}")
        return

    if args.command == "import-watchlist":
        db_path = Path(args.db)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(connect(str(db_path))) as conn:
            init_db(conn)
            rows = import_watchlist_csv(conn, Path(args.path))
        print(f"Imported {rows} watchlist rows into {db_path}")
        return

    if args.command == "import-closure":
        db_path = Path(args.db)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(connect(str(db_path))) as conn:
            rows = import_closure_workbook(conn, Path(args.path))
        print(f"Imported {rows} closure rows into {db_path}")
        return

    if args.command == "import-power-plants":
        db_path = Path(args.db)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(connect(str(db_path))) as conn:
            rows = import_power_plants_workbook(conn, Path(args.path))
        print(f"Imported {rows} power plant metadata rows into {db_path}")
        return

    if args.command == "import-mms-range":
        start_time = parse_datetime_arg(args.start_time)
        end_time = parse_datetime_arg(args.end_time)
        duids = {duid.upper() for duid in parse_csv_arg(args.duids)} if args.duids else None
        total = 0
        db_path = Path(args.db)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(connect(str(db_path))) as conn:
            init_db(conn)
            for year, month in iter_months(start_time, end_time):
                paths = download_table_month_chunks(Path(args.cache_dir), args.table, year, month, rebuild=args.rebuild)
                for path in paths:
                    total += import_mms_table_file(conn, args.table, path, start_time=start_time, end_time=end_time, duids=duids)
        print(f"Imported {total} {args.table} rows into {db_path}")
        return

    if args.command == "import-bids-range":
        start_time = parse_datetime_arg(args.start_time)
        end_time = parse_datetime_arg(args.end_time)
        if end_time < start_time:
            raise SystemExit("end_time must be greater than or equal to start_time")
        db_path = Path(args.db)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        cache_dir = Path(args.cache_dir)
        groups = parse_csv_arg(args.groups)
        cli_duids = parse_csv_arg(args.duids)
        total = 0
        with closing(connect(str(db_path))) as conn:
            init_db(conn)
            duids = {duid.upper() for duid in cli_duids} if cli_duids else watchlist_duids(conn, groups)
            if not duids:
                raise SystemExit("No DUIDs supplied. Use --duids or seed/import unit_watchlist first.")
            for table_name in ("BIDDAYOFFER_D", "BIDPEROFFER_D"):
                config = table_config(table_name)
                search_start, search_end = config.setup(start_time, end_time) if config.setup else (start_time, end_time)
                for year_text, month_text, day_text, _ in config.date_gen(search_start, search_end):
                    cache_paths = config.downloader(cache_dir, table_name, int(year_text), month_text, day_text, args.rebuild)
                    for cache_path in cache_paths:
                        table_start = None if table_name == "BIDDAYOFFER_D" else start_time
                        table_end = None if table_name == "BIDDAYOFFER_D" else end_time
                        rows = import_bid_file(
                            conn,
                            table_name,
                            cache_path,
                            start_time=table_start,
                            end_time=table_end,
                            duids=duids,
                        )
                        total += rows
                        print(f"Imported {rows} {table_name} rows from {cache_path}")
        print(f"Imported {total} bid rows into {db_path}")
        return

    if args.command == "bid-summary":
        start_time = parse_datetime_arg(args.start_time) if args.start_time else None
        end_time = parse_datetime_arg(args.end_time) if args.end_time else None
        groups = parse_csv_arg(args.groups)
        with closing(connect(args.db)) as conn:
            for row in query_bid_summary(conn, start_time, end_time, groups, args.limit):
                print("\t".join("" if value is None else str(value) for value in row))
        return

    if args.command == "bid-monthly-stats":
        start_time = parse_datetime_arg(args.start_time) if args.start_time else None
        end_time = parse_datetime_arg(args.end_time) if args.end_time else None
        groups = parse_csv_arg(args.groups)
        with closing(connect(args.db)) as conn:
            for row in query_monthly_bid_stats(conn, start_time, end_time, groups, args.bidtype, args.limit):
                print("\t".join("" if value is None else str(value) for value in row))
        return

    if args.command == "ask":
        with closing(connect(args.db)) as conn:
            init_db(conn)
            if args.auto_load:
                rows = auto_load_for_question(conn, args.question, Path(args.cache_dir))
                print(f"Auto-loaded {rows} rows")
            answer = answer_question(conn, args.question, args.limit)
        print(answer.format(max_rows=args.limit))
        if args.show_sql and answer.sql:
            print()
            print("SQL:")
            print(answer.sql.strip())
            print(f"params={answer.params}")
        return

    if args.command == "sync-recent":
        db_path = Path(args.db)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(connect(str(db_path))) as conn:
            result = sync_recent_operational_data(
                conn,
                Path(args.cache_dir),
                days=args.days,
                rebuild=args.rebuild,
                include_dudetail=not args.skip_dudetail,
            )
        for key, value in result.items():
            print(f"{key}: {value}")
        return


def parse_month(value: str) -> tuple[int, int]:
    try:
        year_text, month_text = value.split("-", maxsplit=1)
        year, month = int(year_text), int(month_text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("month must be in YYYY-MM format") from exc
    if month < 1 or month > 12:
        raise argparse.ArgumentTypeError("month must be between 01 and 12")
    return year, month


def parse_datetime_arg(value: str) -> datetime:
    try:
        return parse_datetime(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def parse_csv_arg(value: str | None) -> list[str]:
    if not value:
        return []
    return [part.strip() for part in value.split(",") if part.strip()]


def query_prices(conn, region: str | None, limit: int):
    if region:
        return conn.execute(
            """
            SELECT settlementdate, regionid, rrp, price_status, intervention
            FROM dispatch_price
            WHERE regionid = ?
            ORDER BY settlementdate DESC
            LIMIT ?
            """,
            (region, limit),
        )
    return conn.execute(
        """
        SELECT settlementdate, regionid, rrp, price_status, intervention
        FROM dispatch_price
        ORDER BY settlementdate DESC
        LIMIT ?
        """,
        (limit,),
    )


def query_bid_summary(conn, start_time: datetime | None, end_time: datetime | None, groups: list[str], limit: int):
    where = ["p.bidtype = 'ENERGY'"]
    params: list[object] = []
    if start_time is not None:
        where.append("p.interval_datetime > ?")
        params.append(start_time.strftime("%Y/%m/%d %H:%M:%S"))
    if end_time is not None:
        where.append("p.interval_datetime <= ?")
        params.append(end_time.strftime("%Y/%m/%d %H:%M:%S"))
    if groups:
        placeholders = ", ".join("?" for _ in groups)
        where.append(f"w.unit_group IN ({placeholders})")
        params.extend(group.lower() for group in groups)
    params.append(limit)
    where_sql = " AND ".join(where)
    weighted_price_sql = " + ".join(
        f"COALESCE(p.bandavail{i}, 0) * COALESCE(d.priceband{i}, 0)" for i in range(1, 11)
    )
    avail_sql = " + ".join(f"COALESCE(p.bandavail{i}, 0)" for i in range(1, 11))
    return conn.execute(
        f"""
        SELECT
            w.unit_group,
            w.technology,
            p.duid,
            p.direction,
            COUNT(*) AS intervals,
            ROUND(AVG(p.maxavail), 3) AS avg_maxavail_mw,
            ROUND(AVG(({avail_sql})), 3) AS avg_band_avail_mw,
            ROUND(AVG(CASE WHEN ({avail_sql}) > 0 THEN ({weighted_price_sql}) / ({avail_sql}) END), 3)
                AS avg_weighted_bid_price,
            MIN(p.interval_datetime) AS first_interval,
            MAX(p.interval_datetime) AS last_interval
        FROM bid_per_offer p
        JOIN bid_day_offer d
          ON d.settlementdate = p.settlementdate
         AND d.duid = p.duid
         AND d.bidtype = p.bidtype
         AND d.direction = p.direction
        LEFT JOIN unit_watchlist w
          ON w.duid = p.duid
        WHERE {where_sql}
        GROUP BY w.unit_group, w.technology, p.duid, p.direction
        ORDER BY w.unit_group, w.technology, p.duid, p.direction
        LIMIT ?
        """,
        params,
    )
