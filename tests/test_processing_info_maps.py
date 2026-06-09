from __future__ import annotations

import shutil
import unittest
import zipfile
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from nem_dispatch_prices import data_fetch_methods
from nem_dispatch_prices.processing_maps import TABLE_CONFIGS
from nem_dispatch_prices.schema import BID_DAY_OFFER_PK, BID_PER_OFFER_PK, PRIMARY_KEY_COLUMNS


PRIMARY_KEYS = {
    "DISPATCHPRICE": tuple(column.upper() for column in PRIMARY_KEY_COLUMNS),
    "BIDDAYOFFER_D": tuple(column.upper() for column in BID_DAY_OFFER_PK),
    "BIDPEROFFER_D": tuple(column.upper() for column in BID_PER_OFFER_PK),
}


class TestSearchTypeValidity(unittest.TestCase):
    def setUp(self):
        self.cache = Path("data/tmp/processing_info_maps")
        if self.cache.exists():
            shutil.rmtree(self.cache)
        self.cache.mkdir(parents=True)

    def tearDown(self):
        shutil.rmtree(self.cache, ignore_errors=True)

    def test_start_to_end_has_filterable_date_column(self):
        allowed = {"SETTLEMENTDATE", "INTERVAL_DATETIME", "TIMESTAMP", "RUN_DATETIME"}
        for table_name, config in TABLE_CONFIGS.items():
            if config.search_type == "start_to_end":
                self.assertTrue(
                    allowed.intersection(config.date_columns),
                    f"{table_name} should have a filterable date column",
                )

    def test_supported_search_types(self):
        for table_name, config in TABLE_CONFIGS.items():
            self.assertIn(config.search_type, {"start_to_end", "all", "end"}, table_name)

    def test_date_generators_do_not_duplicate_batches(self):
        start_time = datetime.strptime("2018/01/01 00:00:00", "%Y/%m/%d %H:%M:%S")
        end_time = datetime.strptime("2018/03/01 00:00:00", "%Y/%m/%d %H:%M:%S")
        for table_name, config in TABLE_CONFIGS.items():
            search_start, search_end = config.setup(start_time, end_time) if config.setup else (start_time, end_time)
            batches = list(config.date_gen(search_start, search_end))
            self.assertEqual(len(batches), len(set(batches)), table_name)

    def test_compiler_has_no_duplicate_primary_keys_between_batches(self):
        config = replace(TABLE_CONFIGS["BIDDAYOFFER_D"], downloader=self.fake_bidday_downloader, setup=None)
        with patch.dict(TABLE_CONFIGS, {"BIDDAYOFFER_D": config}):
            data = data_fetch_methods.dynamic_data_compiler(
                "2018/01/30 23:59:59",
                "2018/02/01 00:00:00",
                "BIDDAYOFFER_D",
                self.cache,
                select_columns=list(PRIMARY_KEYS["BIDDAYOFFER_D"]),
                fformat="csv",
                keep_csv=False,
            )
        self.assertFalse(data.duplicated().any())

    def fake_bidday_downloader(self, cache_dir, table_name, year, month, day, rebuild):
        path = cache_dir / f"PUBLIC_DVD_{table_name}_{year}{month}010000.zip"
        rows = ["I,BIDDAYOFFER_D,SETTLEMENTDATE,DUID,BIDTYPE,DIRECTION,PRICEBAND1"]
        if month == "01":
            rows.append("D,BIDDAYOFFER_D,2018/01/31 00:00:00,AGLHAL,ENERGY,GEN,0")
        if month == "02":
            rows.append("D,BIDDAYOFFER_D,2018/02/01 00:00:00,AGLHAL,ENERGY,GEN,10")
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("PUBLIC_DVD_BIDDAYOFFER_D.csv", "\n".join(rows))
        return [path]
