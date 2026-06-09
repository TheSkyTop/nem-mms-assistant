from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from .autoload import _load_bids, _load_core_mms, _load_dispatch_prices
from .schema import init_db
from .watchlist import seed_default_watchlist


def known_generator_duids(conn: sqlite3.Connection) -> set[str]:
    init_db(conn)
    rows = conn.execute(
        """
        SELECT duid FROM generator_closure
        UNION
        SELECT duid FROM unit_watchlist
        UNION
        SELECT duid FROM dudetail
        """
    )
    return {str(row[0]).upper() for row in rows if row[0]}


def sync_recent_operational_data(
    conn: sqlite3.Connection,
    cache_dir: Path,
    days: int = 7,
    rebuild: bool = False,
    include_dudetail: bool = True,
) -> dict[str, object]:
    init_db(conn)
    cache_dir.mkdir(parents=True, exist_ok=True)
    end_time = datetime.now().replace(microsecond=0)
    start_time = end_time - timedelta(days=days)

    duids = known_generator_duids(conn)
    if not duids:
        seed_default_watchlist(conn)
        duids = known_generator_duids(conn)

    before = coverage_summary(conn, start_time, end_time, duids)
    bid_rows = _load_bids(conn, cache_dir, start_time, end_time, rebuild, duids)
    price_rows = _load_dispatch_prices(conn, cache_dir, start_time, end_time, rebuild)
    dispatchload_rows = _load_core_mms(conn, cache_dir, start_time, end_time, ("DISPATCHLOAD",), rebuild, duids)
    scada_rows = _load_core_mms(conn, cache_dir, start_time, end_time, ("DISPATCH_UNIT_SCADA",), rebuild, duids)
    regionsum_rows = _load_core_mms(conn, cache_dir, start_time, end_time, ("DISPATCHREGIONSUM",), rebuild, duids)
    dudetail_rows = 0
    if include_dudetail:
        dudetail_rows = _load_core_mms(
            conn,
            cache_dir,
            start_time,
            end_time,
            ("DUDETAIL",),
            rebuild,
            duids,
        )
    after = coverage_summary(conn, start_time, end_time, duids)
    missing = missing_operational_coverage(conn, start_time, end_time, limit=30)
    conn.execute("PRAGMA optimize")
    conn.commit()
    return {
        "start_time": _format_time(start_time),
        "end_time": _format_time(end_time),
        "known_duids": len(duids),
        "bid_rows_imported": bid_rows,
        "price_rows_imported": price_rows,
        "dispatchload_rows_imported": dispatchload_rows,
        "dispatch_unit_scada_rows_imported": scada_rows,
        "dispatchregionsum_rows_imported": regionsum_rows,
        "core_rows_imported": dispatchload_rows + scada_rows + regionsum_rows,
        "dudetail_rows_imported": dudetail_rows,
        "duids_with_bid_before": before["duids_with_bid"],
        "duids_with_bid_after": after["duids_with_bid"],
        "duids_with_dispatch_before": before["duids_with_dispatch"],
        "duids_with_dispatch_after": after["duids_with_dispatch"],
        "duids_with_scada_before": before["duids_with_scada"],
        "duids_with_scada_after": after["duids_with_scada"],
        "duids_with_dudetail_before": before["duids_with_dudetail"],
        "duids_with_dudetail_after": after["duids_with_dudetail"],
        "region_price_intervals": after["region_price_intervals"],
        "region_sum_intervals": after["region_sum_intervals"],
        "missing_coverage": [
            {
                "duid": row[0],
                "site_name": row[1],
                "regionid": row[2],
                "bid_rows": row[3],
                "dispatch_rows": row[4],
                "scada_rows": row[5],
                "dudetail_rows": row[6],
                "missing": row[7],
            }
            for row in missing
        ],
    }


def coverage_summary(
    conn: sqlite3.Connection,
    start_time: datetime,
    end_time: datetime,
    duids: set[str] | None = None,
) -> dict[str, int]:
    init_db(conn)
    duid_filter = ""
    params: list[object] = [_format_time(start_time), _format_time(end_time)]
    if duids:
        placeholders = ", ".join("?" for _ in duids)
        duid_filter = f" AND duid IN ({placeholders})"
        params.extend(sorted(duids))
    bid = _count_distinct_duids(conn, "bid_per_offer", "interval_datetime", params, duid_filter)
    dispatch = _count_distinct_duids(conn, "dispatch_load", "settlementdate", params, duid_filter)
    scada = _count_distinct_duids(conn, "dispatch_unit_scada", "settlementdate", params, duid_filter)
    detail_filter = ""
    detail_params: list[object] = []
    if duids:
        placeholders = ", ".join("?" for _ in duids)
        detail_filter = f" WHERE duid IN ({placeholders})"
        detail_params.extend(sorted(duids))
    detail = conn.execute(
        f"SELECT COUNT(DISTINCT duid) FROM dudetail{detail_filter}",
        tuple(detail_params),
    ).fetchone()[0]
    region_price = _count_table_rows(conn, "dispatch_price_effective", "settlementdate", [_format_time(start_time), _format_time(end_time)], "")
    region_sum = _count_table_rows(conn, "dispatchregionsum", "settlementdate", [_format_time(start_time), _format_time(end_time)], "")
    return {
        "duids_with_bid": int(bid or 0),
        "duids_with_dispatch": int(dispatch or 0),
        "duids_with_scada": int(scada or 0),
        "duids_with_dudetail": int(detail or 0),
        "region_price_intervals": int(region_price or 0),
        "region_sum_intervals": int(region_sum or 0),
    }


def missing_operational_coverage(
    conn: sqlite3.Connection,
    start_time: datetime,
    end_time: datetime,
    limit: int = 200,
) -> list[tuple[str, str, str, int, int, int, int, str]]:
    init_db(conn)
    params = (_format_time(start_time), _format_time(end_time)) * 3 + (limit,)
    return [
        tuple(row)
        for row in conn.execute(
            """
            WITH known AS (
                SELECT duid, site_name, regionid FROM generator_closure
                UNION
                SELECT duid, unit_name AS site_name, regionid FROM unit_watchlist
                UNION
                SELECT duid, '' AS site_name, regionid FROM dudetail
            ),
            bid AS (
                SELECT duid, COUNT(*) AS rows FROM bid_per_offer
                WHERE interval_datetime > ? AND interval_datetime <= ?
                GROUP BY duid
            ),
            dispatch AS (
                SELECT duid, COUNT(*) AS rows FROM dispatch_load
                WHERE settlementdate > ? AND settlementdate <= ?
                GROUP BY duid
            ),
            scada AS (
                SELECT duid, COUNT(*) AS rows FROM dispatch_unit_scada
                WHERE settlementdate > ? AND settlementdate <= ?
                GROUP BY duid
            ),
            detail AS (
                SELECT duid, COUNT(*) AS rows FROM dudetail GROUP BY duid
            )
            SELECT
                k.duid,
                MAX(k.site_name) AS site_name,
                MAX(k.regionid) AS regionid,
                COALESCE(MAX(bid.rows), 0) AS bid_rows,
                COALESCE(MAX(dispatch.rows), 0) AS dispatch_rows,
                COALESCE(MAX(scada.rows), 0) AS scada_rows,
                COALESCE(MAX(detail.rows), 0) AS dudetail_rows,
                TRIM(
                    CASE WHEN COALESCE(MAX(bid.rows), 0) = 0 THEN ' BID' ELSE '' END ||
                    CASE WHEN COALESCE(MAX(dispatch.rows), 0) = 0 THEN ' DISPATCHLOAD' ELSE '' END ||
                    CASE WHEN COALESCE(MAX(scada.rows), 0) = 0 THEN ' SCADA' ELSE '' END ||
                    CASE WHEN COALESCE(MAX(detail.rows), 0) = 0 THEN ' DUDETAIL' ELSE '' END
                ) AS missing
            FROM known k
            LEFT JOIN bid ON bid.duid = k.duid
            LEFT JOIN dispatch ON dispatch.duid = k.duid
            LEFT JOIN scada ON scada.duid = k.duid
            LEFT JOIN detail ON detail.duid = k.duid
            GROUP BY k.duid
            HAVING bid_rows = 0 OR dispatch_rows = 0 OR scada_rows = 0 OR dudetail_rows = 0
            ORDER BY bid_rows, dispatch_rows, scada_rows, k.duid
            LIMIT ?
            """,
            params,
        )
    ]


def _count_distinct_duids(
    conn: sqlite3.Connection,
    table: str,
    date_col: str,
    params: list[object],
    duid_filter: str,
) -> int:
    row = conn.execute(
        f"""
        SELECT COUNT(DISTINCT duid)
        FROM {table}
        WHERE {date_col} > ? AND {date_col} <= ?{duid_filter}
        """,
        tuple(params),
    ).fetchone()
    return int(row[0] or 0)


def _count_table_rows(
    conn: sqlite3.Connection,
    table: str,
    date_col: str,
    params: list[object],
    extra_filter: str,
) -> int:
    row = conn.execute(
        f"""
        SELECT COUNT(*)
        FROM {table}
        WHERE {date_col} > ? AND {date_col} <= ?{extra_filter}
        """,
        tuple(params),
    ).fetchone()
    return int(row[0] or 0)


def _format_time(value: datetime) -> str:
    return value.strftime("%Y/%m/%d %H:%M:%S")
