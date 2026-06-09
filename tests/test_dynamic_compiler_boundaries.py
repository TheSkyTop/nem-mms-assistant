from __future__ import annotations

import shutil
import unittest
import zipfile
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from nem_dispatch_prices import data_fetch_methods
from nem_dispatch_prices.processing_maps import TABLE_CONFIGS


def _range_rows(start: str, end: str, freq: str) -> list[pd.Timestamp]:
    return list(pd.date_range(start=pd.Timestamp(start), end=pd.Timestamp(end), freq=freq))


class DynamicCompilerBoundaryTest(unittest.TestCase):
    def setUp(self):
        self.cache = Path("data/tmp/dynamic_compiler_boundaries")
        if self.cache.exists():
            shutil.rmtree(self.cache)
        self.cache.mkdir(parents=True)

    def tearDown(self):
        shutil.rmtree(self.cache, ignore_errors=True)

    def test_dispatchprice_start_end_and_straddle_month(self):
        cases = [
            ("2018/02/01 00:00:00", "2018/02/01 05:15:00", 63, "2018-02-01 00:05:00", "2018-02-01 05:15:00"),
            ("2018/02/28 21:00:00", "2018/03/01 00:00:00", 36, "2018-02-28 21:05:00", "2018-03-01 00:00:00"),
            ("2018/02/28 21:00:00", "2018/03/01 21:00:00", 288, "2018-02-28 21:05:00", "2018-03-01 21:00:00"),
            ("2017/12/31 23:00:00", "2018/01/01 01:00:00", 24, "2017-12-31 23:05:00", "2018-01-01 01:00:00"),
        ]
        config = replace(TABLE_CONFIGS["DISPATCHPRICE"], downloader=self.dispatchprice_downloader)
        with patch.dict(TABLE_CONFIGS, {"DISPATCHPRICE": config}):
            for start_time, end_time, expected_length, first_time, last_time in cases:
                data = data_fetch_methods.dynamic_data_compiler(
                    start_time,
                    end_time,
                    "DISPATCHPRICE",
                    self.cache,
                    select_columns=["SETTLEMENTDATE", "REGIONID", "INTERVENTION"],
                    filter_cols=("REGIONID", "INTERVENTION"),
                    filter_values=(["SA1"], [0]),
                    fformat="feather",
                    keep_csv=False,
                    rebuild=True,
                )
                self.assertEqual(expected_length, data.shape[0])
                self.assertEqual(3, data.shape[1])
                self.assertEqual(pd.Timestamp(first_time), data["SETTLEMENTDATE"].iloc[0])
                self.assertEqual(pd.Timestamp(last_time), data["SETTLEMENTDATE"].iloc[-1])

    def test_bid_tables_start_of_month(self):
        configs = {
            "BIDDAYOFFER_D": replace(TABLE_CONFIGS["BIDDAYOFFER_D"], downloader=self.bidday_downloader),
            "BIDPEROFFER_D": replace(TABLE_CONFIGS["BIDPEROFFER_D"], downloader=self.bidper_downloader),
        }
        with patch.dict(TABLE_CONFIGS, configs):
            day_offer = data_fetch_methods.dynamic_data_compiler(
                "2018/02/01 00:00:00",
                "2018/02/01 05:15:00",
                "BIDDAYOFFER_D",
                self.cache,
                select_columns=["SETTLEMENTDATE", "DUID", "BIDTYPE"],
                filter_cols=("DUID", "BIDTYPE"),
                filter_values=(["AGLHAL"], ["ENERGY"]),
                fformat="feather",
                keep_csv=False,
                rebuild=True,
            )
            self.assertEqual(2, day_offer.shape[0])
            self.assertEqual(pd.Timestamp("2018-01-31 00:00:00"), day_offer["SETTLEMENTDATE"].iloc[0])
            self.assertEqual(pd.Timestamp("2018-02-01 00:00:00"), day_offer["SETTLEMENTDATE"].iloc[-1])

            per_offer = data_fetch_methods.dynamic_data_compiler(
                "2018/02/01 00:00:00",
                "2018/02/01 05:15:00",
                "BIDPEROFFER_D",
                self.cache,
                select_columns=["INTERVAL_DATETIME", "DUID", "BIDTYPE"],
                filter_cols=("DUID", "BIDTYPE"),
                filter_values=(["AGLHAL"], ["ENERGY"]),
                fformat="feather",
                keep_csv=False,
                rebuild=True,
            )
            self.assertEqual(63, per_offer.shape[0])
            self.assertEqual(pd.Timestamp("2018-02-01 00:05:00"), per_offer["INTERVAL_DATETIME"].iloc[0])
            self.assertEqual(pd.Timestamp("2018-02-01 05:15:00"), per_offer["INTERVAL_DATETIME"].iloc[-1])

    def test_cache_compiler_writes_typed_feather_and_parquet(self):
        config = replace(TABLE_CONFIGS["DISPATCHPRICE"], downloader=self.dispatchprice_downloader)
        with patch.dict(TABLE_CONFIGS, {"DISPATCHPRICE": config}):
            for fformat in ("feather", "parquet"):
                data_fetch_methods.cache_compiler(
                    "2018/02/20 23:00:00",
                    "2018/02/20 23:30:00",
                    "DISPATCHPRICE",
                    self.cache,
                    select_columns=["SETTLEMENTDATE", "REGIONID", "RRP"],
                    fformat=fformat,
                    rebuild=True,
                )
                compiled = list(self.cache.glob(f"*.DISPATCHPRICE.{fformat}"))
                self.assertTrue(compiled)
                data = data_fetch_methods.dynamic_data_compiler(
                    "2018/02/20 23:00:00",
                    "2018/02/20 23:30:00",
                    "DISPATCHPRICE",
                    self.cache,
                    fformat=fformat,
                )
                self.assertEqual(pd.Timestamp, type(data["SETTLEMENTDATE"].iloc[0]))
                self.assertTrue(pd.api.types.is_numeric_dtype(data["RRP"]))

    def dispatchprice_downloader(self, cache_dir, table_name, year, month, day, rebuild):
        path = cache_dir / f"PUBLIC_DVD_DISPATCHPRICE_{year}{month}010000.zip"
        if path.exists() and not rebuild:
            return [path]
        month_start = datetime(year, int(month), 1)
        next_month = (month_start.replace(day=28) + timedelta(days=4)).replace(day=1)
        rows = ["I,DISPATCHPRICE,SETTLEMENTDATE,REGIONID,INTERVENTION,RUNNO,DISPATCHINTERVAL,RRP"]
        for when in _range_rows(month_start, next_month - timedelta(minutes=5), "5min"):
            rows.append(f"D,DISPATCHPRICE,{when.strftime('%Y/%m/%d %H:%M:%S')},SA1,0,1,1,100")
        self.write_zip(path, "PUBLIC_DVD_DISPATCHPRICE.csv", rows)
        return [path]

    def bidday_downloader(self, cache_dir, table_name, year, month, day, rebuild):
        path = cache_dir / f"PUBLIC_DVD_BIDDAYOFFER_D_{year}{month}010000.zip"
        rows = ["I,BIDDAYOFFER_D,SETTLEMENTDATE,DUID,BIDTYPE,DIRECTION,PRICEBAND1"]
        if month == "01":
            rows.append("D,BIDDAYOFFER_D,2018/01/31 00:00:00,AGLHAL,ENERGY,GEN,0")
        if month == "02":
            rows.append("D,BIDDAYOFFER_D,2018/02/01 00:00:00,AGLHAL,ENERGY,GEN,10")
        self.write_zip(path, "PUBLIC_DVD_BIDDAYOFFER_D.csv", rows)
        return [path]

    def bidper_downloader(self, cache_dir, table_name, year, month, day, rebuild):
        path = cache_dir / f"PUBLIC_DVD_BIDPEROFFER_D_{year}{month}010000.zip"
        rows = ["I,BIDPEROFFER_D,SETTLEMENTDATE,DUID,BIDTYPE,DIRECTION,INTERVAL_DATETIME,BANDAVAIL1"]
        for when in _range_rows(f"{year}-{month}-01 00:00:00", f"{year}-{month}-01 05:15:00", "5min"):
            rows.append(
                "D,BIDPEROFFER_D,"
                f"{when.strftime('%Y/%m/%d 00:00:00')},AGLHAL,ENERGY,GEN,{when.strftime('%Y/%m/%d %H:%M:%S')},1"
            )
        self.write_zip(path, "PUBLIC_DVD_BIDPEROFFER_D.csv", rows)
        return [path]

    def write_zip(self, path: Path, name: str, rows: list[str]) -> None:
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr(name, "\n".join(rows))


if __name__ == "__main__":
    unittest.main()
