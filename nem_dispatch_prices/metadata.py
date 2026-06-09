from __future__ import annotations

import sqlite3
import re
from pathlib import Path

import pandas as pd

from .schema import init_db


CLOSURE_COLUMNS = {
    "Region": "regionid",
    "AEMO Survey ID": "aemo_survey_id",
    "Gen Info Unit ID": "gen_info_unit_id",
    "Site Name": "site_name",
    "DUID": "duid",
    "Commitment Status": "commitment_status",
    "Expected Closure Year": "expected_closure_year",
    "Closure Date": "closure_date",
    "Survey Latest Update Date": "survey_latest_update_date",
    "Publication Date": "publication_date",
}

POWER_PLANT_COLUMNS = {
    "电厂名称": "plant_name",
    "发电类型": "generation_type",
    "运营者": "operator",
    "状态": "status",
    "州/\n地区": "state",
    "经度": "longitude",
    "纬度": "latitude",
    "接入电网": "network",
    "装机\n容量\nMW": "capacity_mw",
    "年发\n电量\nGWh": "annual_generation_gwh",
    "容量\n因子\n%": "capacity_factor_pct",
    "燃料类型": "fuel_type",
    "服务区域": "service_area",
    "调度类型": "dispatch_type",
    "退役\n计划": "retirement_plan",
}

STATE_TO_REGION = {
    "NSW": "NSW1",
    "ACT": "NSW1",
    "QLD": "QLD1",
    "VIC": "VIC1",
    "SA": "SA1",
    "TAS": "TAS1",
}


def import_closure_workbook(conn: sqlite3.Connection, path: Path, sheet_name: str = "Expected Closure Year") -> int:
    init_db(conn)
    data = pd.read_excel(path, sheet_name=sheet_name)
    data = data.loc[:, [column for column in CLOSURE_COLUMNS if column in data.columns]].rename(columns=CLOSURE_COLUMNS)
    data = data[data["duid"].notna()].copy()
    data["duid"] = data["duid"].astype(str).str.strip().str.upper()
    data = data[data["duid"] != ""]
    data["site_key"] = data.get("site_name", "").map(normalize_name)
    data = data.sort_values(["publication_date", "survey_latest_update_date"], na_position="first")
    data = data.drop_duplicates("duid", keep="last")
    for column in ("closure_date", "survey_latest_update_date", "publication_date"):
        if column in data.columns:
            data[column] = pd.to_datetime(data[column], errors="coerce").dt.strftime("%Y/%m/%d %H:%M:%S")
    for column in ("aemo_survey_id", "gen_info_unit_id", "expected_closure_year"):
        if column in data.columns:
            data[column] = pd.to_numeric(data[column], errors="coerce").astype("Int64")
    data["source_file"] = str(path)

    rows = []
    for record in data.to_dict("records"):
        clean = {key: (None if pd.isna(value) else value) for key, value in record.items()}
        rows.append(clean)
    if not rows:
        return 0

    columns = [
        "duid",
        "regionid",
        "site_name",
        "site_key",
        "aemo_survey_id",
        "gen_info_unit_id",
        "commitment_status",
        "expected_closure_year",
        "closure_date",
        "survey_latest_update_date",
        "publication_date",
        "source_file",
    ]
    placeholders = ", ".join(":" + column for column in columns)
    update_sql = ", ".join(f"{column}=excluded.{column}" for column in columns if column != "duid")
    conn.executemany(
        f"""
        INSERT INTO generator_closure ({", ".join(columns)})
        VALUES ({placeholders})
        ON CONFLICT(duid) DO UPDATE SET {update_sql}
        """,
        rows,
    )
    conn.commit()
    return len(rows)


def import_power_plants_workbook(conn: sqlite3.Connection, path: Path, sheet_name: str = "电厂基础数据") -> int:
    init_db(conn)
    try:
        data = pd.read_excel(path, sheet_name=sheet_name)
    except ValueError:
        data = pd.read_excel(path, sheet_name=0)
    data = data.loc[:, [column for column in POWER_PLANT_COLUMNS if column in data.columns]].rename(columns=POWER_PLANT_COLUMNS)
    data = data[data["plant_name"].notna()].copy()
    data["plant_name"] = data["plant_name"].astype(str).str.strip()
    data = data[data["plant_name"] != ""]
    data["plant_key"] = data["plant_name"].map(normalize_name)
    data["state"] = data.get("state", "").astype(str).str.strip().str.upper()
    data["regionid"] = data["state"].map(STATE_TO_REGION)
    for column in ("longitude", "latitude", "capacity_mw", "annual_generation_gwh", "capacity_factor_pct"):
        if column in data.columns:
            data[column] = pd.to_numeric(data[column], errors="coerce")
    data["source_file"] = str(path)
    data["plant_id"] = data.apply(_plant_metadata_id, axis=1)
    data["plant_id"] = _make_unique_ids(data["plant_id"])

    columns = [
        "plant_id",
        "plant_key",
        "plant_name",
        "generation_type",
        "fuel_type",
        "operator",
        "status",
        "state",
        "regionid",
        "longitude",
        "latitude",
        "network",
        "capacity_mw",
        "annual_generation_gwh",
        "capacity_factor_pct",
        "dispatch_type",
        "service_area",
        "retirement_plan",
        "source_file",
    ]
    rows = []
    for record in data.to_dict("records"):
        rows.append({column: clean_excel_value(record.get(column)) for column in columns})
    if not rows:
        return 0

    conn.execute("DROP TABLE IF EXISTS generator_metadata")
    init_db(conn)
    conn.execute("DELETE FROM generator_metadata")
    placeholders = ", ".join(":" + column for column in columns)
    update_sql = ", ".join(f"{column}=excluded.{column}" for column in columns if column != "plant_id")
    conn.executemany(
        f"""
        INSERT INTO generator_metadata ({", ".join(columns)})
        VALUES ({placeholders})
        ON CONFLICT(plant_id) DO UPDATE SET {update_sql}
        """,
        rows,
    )
    conn.commit()
    return len(rows)


def _plant_metadata_id(record: pd.Series) -> str:
    parts = [
        normalize_name(record.get("plant_name")),
        normalize_name(record.get("state")),
        normalize_name(record.get("fuel_type")),
        normalize_name(record.get("generation_type")),
        _numeric_id_part(record.get("capacity_mw")),
        _numeric_id_part(record.get("longitude")),
        _numeric_id_part(record.get("latitude")),
    ]
    return "_".join(part for part in parts if part) or "plant"


def _numeric_id_part(value: object) -> str:
    number = pd.to_numeric(value, errors="coerce")
    if pd.isna(number):
        return ""
    return str(round(float(number), 4)).replace("-", "m").replace(".", "p")


def _make_unique_ids(values: pd.Series) -> pd.Series:
    counts: dict[str, int] = {}
    result = []
    for value in values.astype(str):
        counts[value] = counts.get(value, 0) + 1
        result.append(value if counts[value] == 1 else f"{value}_{counts[value]}")
    return pd.Series(result, index=values.index)


def normalize_name(value: object) -> str:
    text = "" if value is None else str(value).lower()
    text = re.sub(r"\([^)]*\)", "", text)
    text = re.sub(r"\bmt\b", "mount", text)
    text = re.sub(r"\benergy\s+storage\s+system\b", "", text)
    text = re.sub(r"\bconnection\s+[a-z0-9]+\b", "", text)
    text = re.sub(r"\b[a-z0-9]\s*$", "", text)
    text = re.sub(r"\b(power|plant|station|farm|wind|solar|project|system|storage|energy|big)\b", "", text)
    return re.sub(r"[^a-z0-9]+", "", text)


def clean_excel_value(value: object) -> object:
    if pd.isna(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y/%m/%d %H:%M:%S")
    return value
