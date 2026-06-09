from __future__ import annotations

import shutil
import unittest
import zipfile
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from nem_dispatch_prices import data_fetch_methods
from nem_dispatch_prices.processing_maps import TABLE_CONFIGS


class TestFormatOptions(unittest.TestCase):
    def setUp(self):
        self.cache = Path("data/tmp/data_fetch_methods")
        if self.cache.exists():
            shutil.rmtree(self.cache)
        self.cache.mkdir(parents=True)
        self.original_config = TABLE_CONFIGS["BIDDAYOFFER_D"]
        self.config = replace(self.original_config, downloader=self.fake_downloader, setup=None)

    def tearDown(self):
        shutil.rmtree(self.cache, ignore_errors=True)

    def fake_downloader(self, cache_dir, table_name, year, month, day, rebuild):
        path = cache_dir / f"PUBLIC_DVD_{table_name}_{year}{month}010000.zip"
        if path.exists() and not rebuild:
            return [path]
        rows = ["I,BIDDAYOFFER_D,SETTLEMENTDATE,DUID,BIDTYPE,DIRECTION,PRICEBAND1"]
        if month == "01":
            rows.append("D,BIDDAYOFFER_D,2018/01/31 00:00:00,AGLHAL,ENERGY,GEN,0")
        if month == "02":
            rows.extend(
                [
                    "D,BIDDAYOFFER_D,2018/02/01 00:00:00,AGLHAL,ENERGY,GEN,10",
                    "D,BIDDAYOFFER_D,2018/02/02 00:00:00,OTHER,ENERGY,GEN,20",
                ]
            )
        csv_text = "\n".join(rows)
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("PUBLIC_DVD_BIDDAYOFFER_D.csv", csv_text)
        return [path]

    def compile(self, fformat="csv", keep_csv=True):
        with patch.dict(TABLE_CONFIGS, {"BIDDAYOFFER_D": self.config}):
            return data_fetch_methods.dynamic_data_compiler(
                "2018/01/30 23:59:59",
                "2018/02/01 00:00:00",
                "BIDDAYOFFER_D",
                self.cache,
                select_columns=["SETTLEMENTDATE", "DUID", "BIDTYPE"],
                filter_cols=("DUID", "BIDTYPE"),
                filter_values=(["AGLHAL"], ["ENERGY"]),
                fformat=fformat,
                keep_csv=keep_csv,
            )

    def assert_bidday_result(self, data):
        self.assertEqual((2, 3), data.shape)
        self.assertEqual(pd.Timestamp("2018-01-31 00:00:00"), data["SETTLEMENTDATE"][0])
        self.assertEqual(pd.Timestamp("2018-02-01 00:00:00"), data["SETTLEMENTDATE"].iloc[-1])
        self.assertEqual(["AGLHAL", "AGLHAL"], data["DUID"].tolist())

    def test_csv_format_keep_cache(self):
        data = self.compile(fformat="csv", keep_csv=True)
        self.assert_bidday_result(data)
        self.assertTrue(list(self.cache.iterdir()))
        second_pass = self.compile(fformat="csv", keep_csv=True)
        self.assert_bidday_result(second_pass)

    def test_csv_format_dont_keep_cache(self):
        data = self.compile(fformat="csv", keep_csv=False)
        self.assert_bidday_result(data)
        self.assertEqual([], list(self.cache.iterdir()))

    def test_feather_format(self):
        data = self.compile(fformat="feather", keep_csv=True)
        self.assert_bidday_result(data)

    def test_parquet_format(self):
        data = self.compile(fformat="parquet", keep_csv=True)
        self.assert_bidday_result(data)
        self.assertFalse(all(dtype == object for dtype in data.dtypes))
