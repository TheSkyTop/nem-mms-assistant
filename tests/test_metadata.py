from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pandas as pd

from nem_dispatch_prices.metadata import import_power_plants_workbook
from nem_dispatch_prices.schema import connect, init_db


class TestPowerPlantMetadata(unittest.TestCase):
    def test_import_power_plants_workbook(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plants.xlsx"
            pd.DataFrame(
                {
                    "电厂名称": ["Example Power Plant"],
                    "发电类型": ["Open Cycle"],
                    "运营者": ["Operator"],
                    "状态": ["Operational"],
                    "州/\n地区": ["NSW"],
                    "接入电网": ["NEM"],
                    "装机\n容量\nMW": [123],
                    "年发\n电量\nGWh": [456],
                    "容量\n因子\n%": [42.5],
                    "燃料类型": ["Gas"],
                    "服务区域": ["NSW"],
                    "调度类型": ["Scheduled"],
                    "退役\n计划": ["2035"],
                }
            ).to_excel(path, sheet_name="电厂基础数据", index=False)
            conn = connect(":memory:")
            try:
                init_db(conn)
                rows = import_power_plants_workbook(conn, path)
                record = conn.execute(
                    "SELECT plant_name, regionid, fuel_type, capacity_mw FROM generator_metadata"
                ).fetchone()
            finally:
                conn.close()
        self.assertEqual(1, rows)
        self.assertEqual(("Example Power Plant", "NSW1", "Gas", 123.0), tuple(record))


if __name__ == "__main__":
    unittest.main()
