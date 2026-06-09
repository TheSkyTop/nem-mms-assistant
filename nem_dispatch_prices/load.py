from __future__ import annotations

import math
import sqlite3
from datetime import datetime
from pathlib import Path

from .aemo import sha256_file
from .parser import iter_dispatchprice_rows, iter_mms_rows
from .schema import BID_DAY_OFFER_PK, BID_PER_OFFER_PK, PRIMARY_KEY_COLUMNS, ensure_columns, ensure_table_columns, init_db
from .time_filters import parse_datetime, timestamp_in_range


INTEGER_COLUMNS = {"runno", "intervention", "apcflag", "marketsuspendedflag", "versionno", "periodid"}
BID_TABLES = {
    "BIDDAYOFFER_D": ("bid_day_offer", BID_DAY_OFFER_PK, "settlementdate"),
    "BIDPEROFFER_D": ("bid_per_offer", BID_PER_OFFER_PK, "interval_datetime"),
}
MMS_TABLES = {
    "DISPATCHLOAD": ("dispatch_load", ("settlementdate", "duid", "intervention", "dispatchinterval"), "settlementdate"),
    "DISPATCHREGIONSUM": ("dispatchregionsum", ("settlementdate", "regionid", "intervention"), "settlementdate"),
    "DISPATCH_UNIT_SCADA": ("dispatch_unit_scada", ("settlementdate", "duid"), "settlementdate"),
    "DUDETAIL": ("dudetail", ("effectivedate", "duid", "versionno"), "effectivedate"),
}


def import_file(
    conn: sqlite3.Connection,
    path: Path,
    batch_size: int = 5_000,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
) -> int:
    init_db(conn)
    source = str(path)
    digest = sha256_file(path)
    if source_already_imported(conn, source, digest, "DISPATCHPRICE"):
        return 0
    total = 0
    batch: list[dict[str, object]] = []

    for row in iter_dispatchprice_rows(path):
        if not row_in_time_range(row, start_time, end_time):
            continue
        typed = {column: coerce_value(column, value) for column, value in row.items()}
        typed.setdefault("dispatchinterval", "")
        typed["source_file"] = source
        batch.append(typed)
        if len(batch) >= batch_size:
            total += upsert_rows(conn, batch)
            batch.clear()

    if batch:
        total += upsert_rows(conn, batch)

    conn.execute(
        """
        INSERT INTO imports (source, table_name, sha256, rows_imported)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(source) DO UPDATE SET
            table_name = excluded.table_name,
            sha256 = excluded.sha256,
            rows_imported = excluded.rows_imported,
            imported_at = CURRENT_TIMESTAMP
        """,
        (source, "DISPATCHPRICE", digest, total),
    )
    conn.commit()
    return total


def import_bid_file(
    conn: sqlite3.Connection,
    table_name: str,
    path: Path,
    batch_size: int = 5_000,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    duids: set[str] | None = None,
) -> int:
    init_db(conn)
    table_name = table_name.upper()
    sqlite_table, pk_columns, date_column = BID_TABLES[table_name]
    source = str(path)
    digest = sha256_file(path)
    if duids is None and source_already_imported(conn, source, digest, table_name):
        return 0
    total = 0
    batch: list[dict[str, object]] = []

    for row in iter_mms_rows(path, table_name):
        duid = row.get("duid")
        if duids is not None and (duid is None or duid.upper() not in duids):
            continue
        if not row_in_time_range(row, start_time, end_time, date_column=date_column):
            continue
        typed = {column: coerce_value(column, value) for column, value in row.items()}
        typed["source_file"] = source
        batch.append(typed)
        if len(batch) >= batch_size:
            total += upsert_table_rows(conn, sqlite_table, pk_columns, batch)
            batch.clear()

    if batch:
        total += upsert_table_rows(conn, sqlite_table, pk_columns, batch)

    conn.execute(
        """
        INSERT INTO imports (source, table_name, sha256, rows_imported)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(source) DO UPDATE SET
            table_name = excluded.table_name,
            sha256 = excluded.sha256,
            rows_imported = excluded.rows_imported,
            imported_at = CURRENT_TIMESTAMP
        """,
        (source, table_name, digest, total),
    )
    conn.commit()
    return total


def import_mms_table_file(
    conn: sqlite3.Connection,
    table_name: str,
    path: Path,
    batch_size: int = 5_000,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    duids: set[str] | None = None,
) -> int:
    init_db(conn)
    table_name = table_name.upper()
    sqlite_table, pk_columns, date_column = MMS_TABLES[table_name]
    source = str(path)
    digest = sha256_file(path)
    if duids is None and source_already_imported(conn, source, digest, table_name):
        return 0
    total = 0
    batch: list[dict[str, object]] = []

    for row in iter_mms_rows(path, table_name):
        duid = row.get("duid")
        if duids is not None and (duid is None or duid.upper() not in duids):
            continue
        if date_column in row and not row_in_time_range(row, start_time, end_time, date_column=date_column):
            continue
        typed = {column: coerce_value(column, value) for column, value in row.items()}
        typed["source_file"] = source
        batch.append(typed)
        if len(batch) >= batch_size:
            total += upsert_table_rows(conn, sqlite_table, pk_columns, batch)
            batch.clear()

    if batch:
        total += upsert_table_rows(conn, sqlite_table, pk_columns, batch)

    conn.execute(
        """
        INSERT INTO imports (source, table_name, sha256, rows_imported)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(source) DO UPDATE SET
            table_name = excluded.table_name,
            sha256 = excluded.sha256,
            rows_imported = excluded.rows_imported,
            imported_at = CURRENT_TIMESTAMP
        """,
        (source, table_name, digest, total),
    )
    conn.commit()
    return total


def import_dispatchprice_dataframe(
    conn: sqlite3.Connection,
    frame,
    source: str = "nemosis",
    batch_size: int = 5_000,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
) -> int:
    init_db(conn)
    total = 0
    batch: list[dict[str, object]] = []
    for row in dataframe_records(frame):
        if not row_in_time_range(row, start_time, end_time):
            continue
        typed = {column: coerce_value(column, value) for column, value in row.items()}
        typed["source_file"] = source
        batch.append(typed)
        if len(batch) >= batch_size:
            total += upsert_rows(conn, batch)
            batch.clear()
    if batch:
        total += upsert_rows(conn, batch)
    conn.commit()
    return total


def import_mms_dataframe(
    conn: sqlite3.Connection,
    table_name: str,
    frame,
    source: str = "nemosis",
    batch_size: int = 5_000,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    duids: set[str] | None = None,
) -> int:
    init_db(conn)
    table_name = table_name.upper()
    sqlite_table, pk_columns, date_column = MMS_TABLES[table_name]
    total = 0
    batch: list[dict[str, object]] = []
    for row in dataframe_records(frame):
        duid = row.get("duid")
        if duids is not None and (duid is None or str(duid).upper() not in duids):
            continue
        if date_column in row and not row_in_time_range(row, start_time, end_time, date_column=date_column):
            continue
        typed = {column: coerce_value(column, value) for column, value in row.items()}
        typed["source_file"] = source
        batch.append(typed)
        if len(batch) >= batch_size:
            total += upsert_table_rows(conn, sqlite_table, pk_columns, batch)
            batch.clear()
    if batch:
        total += upsert_table_rows(conn, sqlite_table, pk_columns, batch)
    conn.commit()
    return total


def upsert_rows(conn: sqlite3.Connection, rows: list[dict[str, object]]) -> int:
    columns = sorted(set().union(*(row.keys() for row in rows)))
    ensure_columns(conn, columns)
    placeholders = ", ".join(f":{column}" for column in columns)
    column_sql = ", ".join(f'"{column}"' for column in columns)
    update_columns = [column for column in columns if column not in primary_key_columns()]
    update_sql = ", ".join(f'"{column}" = excluded."{column}"' for column in update_columns)

    conn.executemany(
        f"""
        INSERT INTO dispatch_price ({column_sql})
        VALUES ({placeholders})
        ON CONFLICT(settlementdate, intervention, regionid, runno, dispatchinterval)
        DO UPDATE SET {update_sql}
        """,
        rows,
    )
    conn.commit()
    return len(rows)


def source_already_imported(conn: sqlite3.Connection, source: str, digest: str, table_name: str) -> bool:
    row = conn.execute(
        "SELECT sha256, table_name FROM imports WHERE source = ?",
        (source,),
    ).fetchone()
    if row is None:
        return False
    if row["sha256"] != digest:
        return False
    existing_table = (row["table_name"] or "").upper()
    requested_table = table_name.upper()
    if existing_table == requested_table:
        return True
    if existing_table.startswith("BID") and requested_table.startswith("BID"):
        return True
    dispatch_family = {"DISPATCHPRICE", "DISPATCHREGIONSUM"}
    return existing_table in dispatch_family and requested_table in dispatch_family


def upsert_table_rows(
    conn: sqlite3.Connection,
    sqlite_table: str,
    pk_columns: tuple[str, ...],
    rows: list[dict[str, object]],
) -> int:
    columns = sorted(set().union(*(row.keys() for row in rows)))
    ensure_table_columns(conn, sqlite_table, columns)
    placeholders = ", ".join(f":{column}" for column in columns)
    column_sql = ", ".join(f'"{column}"' for column in columns)
    update_columns = [column for column in columns if column not in pk_columns]
    update_sql = ", ".join(f'"{column}" = excluded."{column}"' for column in update_columns)
    conflict_sql = ", ".join(pk_columns)

    conn.executemany(
        f"""
        INSERT INTO {sqlite_table} ({column_sql})
        VALUES ({placeholders})
        ON CONFLICT({conflict_sql})
        DO UPDATE SET {update_sql}
        """,
        rows,
    )
    conn.commit()
    return len(rows)


def dataframe_records(frame) -> list[dict[str, object]]:
    return [
        {normalize_dataframe_column(column): normalize_dataframe_value(value) for column, value in record.items()}
        for record in frame.to_dict("records")
    ]


def normalize_dataframe_column(column: object) -> str:
    return str(column).strip().lower()


def normalize_dataframe_value(value: object) -> object:
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if hasattr(value, "strftime"):
        return value.strftime("%Y/%m/%d %H:%M:%S")
    if isinstance(value, str):
        return value.strip() or None
    return value


def coerce_value(column: str, value: object) -> object:
    if value is None:
        return None
    if column in INTEGER_COLUMNS or column.endswith("apcflag"):
        return int(float(value))
    if _looks_numeric_price_column(column):
        return float(value)
    return value


def row_in_time_range(
    row: dict[str, str | None],
    start_time: datetime | None,
    end_time: datetime | None,
    date_column: str = "settlementdate",
) -> bool:
    if start_time is None and end_time is None:
        return True
    settlementdate = row.get(date_column)
    if settlementdate is None:
        return False
    return timestamp_in_range(settlementdate, start_time, end_time)


def parse_aemo_datetime(value: str) -> datetime:
    return parse_datetime(value.strip())


def primary_key_columns() -> set[str]:
    return set(PRIMARY_KEY_COLUMNS)


def _looks_numeric_price_column(column: str) -> bool:
    numeric_names = {
        "rrp", "eep", "rop", "totalcleared", "initialmw", "availability", "scadavalue",
        "totaldemand", "availablegeneration", "availableload", "dispatchablegeneration",
        "dispatchableload", "transmissionlossfactor", "distributionlossfactor", "maxcapacity",
    }
    return column.endswith("rrp") or column.endswith("rop") or column.endswith("_price") or column in numeric_names
