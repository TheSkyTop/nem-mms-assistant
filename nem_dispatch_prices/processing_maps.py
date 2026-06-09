from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import date_generators
from . import time_filters
from .aemo import download_current_bidmove, download_dispatchprice_month, download_table_month_chunks


DateGen = Callable[[datetime, datetime], object]
SetupFunc = Callable[[datetime, datetime], tuple[datetime, datetime]]
DownloaderFunc = Callable[[Path, str, int, str, str | None, bool], list[Path]]


@dataclass(frozen=True)
class TableConfig:
    name: str
    table_type: str
    date_columns: tuple[str, ...]
    search_type: str
    setup: SetupFunc | None
    date_gen: DateGen
    downloader: DownloaderFunc
    sqlite_table: str


def mms_downloader(cache_dir: Path, table_name: str, year: int, month: str, day: str | None, rebuild: bool) -> list[Path]:
    if table_name == "DISPATCHPRICE":
        return [download_dispatchprice_month(cache_dir, int(year), int(month), rebuild=rebuild)]
    return download_table_month_chunks(cache_dir, table_name, int(year), int(month), rebuild=rebuild)


def bidding_downloader(cache_dir: Path, table_name: str, year: int, month: str, day: str | None, rebuild: bool) -> list[Path]:
    if day is None:
        return download_table_month_chunks(cache_dir, table_name, int(year), int(month), rebuild=rebuild)
    return [download_current_bidmove(cache_dir, int(year), month, day, rebuild=rebuild)]


TABLE_CONFIGS: dict[str, TableConfig] = {
    "DISPATCHPRICE": TableConfig(
        name="DISPATCHPRICE",
        table_type="MMS",
        date_columns=("SETTLEMENTDATE",),
        search_type="start_to_end",
        setup=None,
        date_gen=date_generators.year_and_month_gen,
        downloader=mms_downloader,
        sqlite_table="dispatch_price",
    ),
    "BIDDAYOFFER_D": TableConfig(
        name="BIDDAYOFFER_D",
        table_type="BIDDING",
        date_columns=("SETTLEMENTDATE",),
        search_type="start_to_end",
        setup=time_filters.dispatch_date_setup,
        date_gen=date_generators.bid_table_gen,
        downloader=bidding_downloader,
        sqlite_table="bid_day_offer",
    ),
    "BIDPEROFFER_D": TableConfig(
        name="BIDPEROFFER_D",
        table_type="BIDDING",
        date_columns=("INTERVAL_DATETIME",),
        search_type="start_to_end",
        setup=None,
        date_gen=date_generators.bid_table_gen,
        downloader=bidding_downloader,
        sqlite_table="bid_per_offer",
    ),
}


def table_config(table_name: str) -> TableConfig:
    return TABLE_CONFIGS[table_name.upper()]
