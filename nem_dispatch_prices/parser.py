from __future__ import annotations

import csv
import io
import zipfile
from collections.abc import Iterator
from pathlib import Path


def normalize_column(name: str) -> str:
    return name.strip().lower()


def iter_dispatchprice_rows(path: Path) -> Iterator[dict[str, str | None]]:
    yield from iter_mms_rows(path, "DISPATCHPRICE")


def iter_mms_rows(path: Path, table_name: str) -> Iterator[dict[str, str | None]]:
    for csv_name, text_stream in _iter_csv_streams(path):
        yield from _iter_mms_csv(text_stream, csv_name, table_name)


def _iter_csv_streams(path: Path) -> Iterator[tuple[str, io.TextIOBase]]:
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as archive:
            for member in archive.namelist():
                if member.lower().endswith(".csv"):
                    with archive.open(member) as raw:
                        yield member, io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")
    else:
        with path.open("r", encoding="utf-8-sig", newline="") as raw:
            yield path.name, raw


def _iter_mms_csv(stream: io.TextIOBase, csv_name: str, table_name: str) -> Iterator[dict[str, str | None]]:
    reader = csv.reader(stream)
    headers: list[str] | None = None
    header_prefix_length: int | None = None
    table_name = table_name.upper()

    for row_number, row in enumerate(reader, start=1):
        if not row:
            continue
        record_type = row[0].strip().upper()
        upper = [field.strip().upper() for field in row]

        if record_type in {"I", "C"} and _is_table_record(upper, table_name):
            header_start = _find_header_start(upper)
            if header_start is None:
                continue
            headers = [normalize_column(name) for name in row[header_start:]]
            header_prefix_length = header_start - 1 if len(upper) > 1 and upper[1] == "D" else header_start
            continue

        if record_type != "D" or headers is None or header_prefix_length is None:
            continue
        if not _is_table_record(upper, table_name):
            continue

        values = row[header_prefix_length : header_prefix_length + len(headers)]
        if len(values) != len(headers):
            raise ValueError(f"{csv_name}:{row_number} has {len(values)} values for {len(headers)} columns")
        yield {column: _clean(value) for column, value in zip(headers, values)}


def _is_table_record(upper_row: list[str], table_name: str) -> bool:
    prefix = upper_row[:6]
    return table_name in prefix or _legacy_split_table_match(prefix, table_name)


def _legacy_split_table_match(prefix: list[str], table_name: str) -> bool:
    if table_name == "DISPATCHPRICE":
        return "DREGION" in prefix or ("DISPATCH" in prefix and "PRICE" in prefix)
    if table_name == "DISPATCHREGIONSUM":
        return "DREGION" in prefix or ("DISPATCH" in prefix and "REGIONSUM" in prefix)
    return False


def _find_header_start(upper_row: list[str]) -> int | None:
    for column in ("SETTLEMENTDATE", "TRADINGDATE", "PARTICIPANTID"):
        if column in upper_row:
            return upper_row.index(column)
    return None


def _clean(value: str) -> str | None:
    stripped = value.strip()
    return stripped if stripped != "" else None
