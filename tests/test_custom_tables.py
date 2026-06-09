from __future__ import annotations

import math
import unittest
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from nem_dispatch_prices import custom_tables


class TestVolumeWeightedAveragePrice(unittest.TestCase):
    def setUp(self):
        self.volume = pd.Series([55, 0, math.nan, 60, 40])
        self.price = pd.Series([88, 90, -100, -100, 50])
        self.pricing_data = pd.DataFrame(
            {
                "SCADAVALUE": [8, 9, 50, 11, 10, 0],
                "TRADING_TOTALCLEARED": [20, math.nan, math.nan, 80, math.nan, math.nan],
                "TRADING_RRP": [80, math.nan, math.nan, 100, math.nan, math.nan],
                "DISPATCH_RRP": [80, 90, 89, 111, 110, 75],
            }
        )

    def test_volume_weighted_average_price(self):
        self.assertAlmostEqual(custom_tables.volume_weighted_average_price(self.volume, self.price), 5.419354839, 4)

    def test_trading_price(self):
        self.assertAlmostEqual(custom_tables.volume_weighted_average_trading_price(self.pricing_data), 96, 4)

    def test_spot_price(self):
        self.assertAlmostEqual(custom_tables.volume_weighted_average_spot_price(self.pricing_data), 93.42045455, 4)


class TestCapacityStats(unittest.TestCase):
    def test_capacity_factor_and_volume(self):
        data = pd.DataFrame({"MAXCAPACITY": [68, 68, 68, 68, 68], "SCADAVALUE": [8, 9, 50, 11, 10]})
        self.assertAlmostEqual(custom_tables.capacity_factor(data), 0.258823529, 4)
        self.assertAlmostEqual(custom_tables.volume(data), 7.3333, 4)

    def test_performance_at_nodal_peak(self):
        data = pd.DataFrame(
            {
                "MAXCAPACITY": [68, 68, 68, 68, 68, 68],
                "SCADAVALUE": [8, 9, 50, 11, 10, 0],
                "TOTALDEMAND": [1000, 1100, 13000, 900, 800, 1000],
            }
        )
        self.assertAlmostEqual(custom_tables.performance_at_nodal_peak(data), 50 / 68, 4)
        data.loc[2, "SCADAVALUE"] = math.nan
        self.assertAlmostEqual(custom_tables.performance_at_nodal_peak(data), 0.0, 4)

    def test_capacity_factor_over_90th_percentile(self):
        data = pd.DataFrame(
            {
                "MAXCAPACITY": [68] * 12,
                "SCADAVALUE": [8, 9, 50, 11, 10, 0, 8, 9, 50, 11, 10, 90],
                "TOTALDEMAND": [10000, 11000, 13000, 900, 800, 1000, 1000, 11000, 13000, 900, 800, 18000],
            }
        )
        self.assertAlmostEqual(custom_tables.capacity_factor_over_90th_percentile_of_nodal_demand(data), (50 / 68 + 90 / 68) / 2, 4)
        data.loc[11, "SCADAVALUE"] = math.nan
        self.assertAlmostEqual(custom_tables.capacity_factor_over_90th_percentile_of_nodal_demand(data), (50 / 68 + 0.0 / 68) / 2, 4)
        data.loc[[0, 1, 2], "MAXCAPACITY"] = math.nan
        data.loc[[0, 1, 2], "SCADAVALUE"] = math.nan
        data.loc[11, "SCADAVALUE"] = 90
        self.assertAlmostEqual(custom_tables.capacity_factor_over_90th_percentile_of_nodal_demand(data), 90 / 68, 4)


class TestMonthlyGroupingForStats(unittest.TestCase):
    def test_one_duid_two_months_example(self):
        data = pd.DataFrame(
            {
                "SETTLEMENTDATE": pd.to_datetime(
                    [
                        "2015/01/01 00:00:00",
                        "2015/01/01 00:05:00",
                        "2015/01/01 00:10:00",
                        "2015/02/01 00:00:00",
                        "2015/02/01 00:05:00",
                        "2015/02/01 00:10:00",
                    ]
                ),
                "DUID": ["A", "A", "A", "A", "A", "A"],
                "MAXCAPACITY": [68, 68, 68, 68, 68, 68],
                "SCADAVALUE": [8, 9, 50, 11, 10, 0],
                "TRADING_TOTALCLEARED": [111, math.nan, math.nan, 250, math.nan, math.nan],
                "TRADING_RRP": [115, math.nan, math.nan, 250, math.nan, math.nan],
                "DISPATCH_RRP": [112, 97, 102, 81, 85, 91],
                "TOTALDEMAND": [1000, 1020, 1100, 990, 1100, 897],
            }
        )
        result = custom_tables.stats_by_month_and_plant(data).reset_index(drop=True)
        expected = pd.DataFrame(
            {
                "Month": ["2015-01", "2015-02"],
                "DUID": ["A", "A"],
                "CapacityFactor": [0.328431373, 0.102941176],
                "Volume": [67.0 / 12, 21.0 / 12],
                "TRADING_VWAP": [115.0, 250.0],
                "DISPATCH_VWAP": [102.5223881, 82.9047619],
                "NodalPeakCapacityFactor": [0.735294118, 0.147058824],
                "Nodal90thPercentileCapacityFactor": [0.735294118, 0.147058824],
            }
        )
        pd.testing.assert_frame_equal(result, expected)


class TestSelectHelpers(unittest.TestCase):
    def test_select_highest_version_number(self):
        data = pd.DataFrame(
            {
                "EFFECTIVEDATE": pd.to_datetime(["2014/01/01", "2017/01/01", "2014/01/01", "2014/01/01"]),
                "VERSIONNO": ["1", "1", "1", "2"],
                "DUID": ["A", "A", "B", "B"],
                "MAXCAPACITY": [333, 400, 250, 800],
            }
        )
        result = custom_tables.select_highest_version_number(data, ["EFFECTIVEDATE", "VERSIONNO", "DUID"])
        self.assertEqual([333, 400, 800], result["MAXCAPACITY"].tolist())

    def test_select_intervention_if_present(self):
        data = pd.DataFrame(
            {
                "REGIONID": ["NSW1", "NSW1", "NSW1", "VIC1", "VIC1"],
                "SETTLEMENTDATE": pd.to_datetime(
                    ["2015/01/01 00:00:00", "2015/01/01 00:05:00", "2015/01/01 00:05:00", "2015/01/01 00:00:00", "2015/01/01 00:05:00"]
                ),
                "RRP": [99, 110, 112, 300, 500],
                "INTERVENTION": ["0", "0", "1", "0", "1"],
            }
        )
        result = custom_tables.select_intervention_if_present(data, ["REGIONID", "SETTLEMENTDATE", "INTERVENTION"])
        self.assertEqual([99, 112, 300, 500], result["RRP"].tolist())


class TestMergeTables(unittest.TestCase):
    def test_merge_tables(self):
        gen_info = pd.DataFrame(
            {
                "EFFECTIVEDATE": pd.to_datetime(["2014/01/01", "2017/01/01", "2014/01/01"]),
                "DUID": ["A", "A", "B"],
                "MAXCAPACITY": [333, 400, 250],
            }
        )
        gen_region = pd.DataFrame(
            {
                "START_DATE": pd.to_datetime(["2014/01/01", "2017/01/01", "2014/01/01"]),
                "DUID": ["A", "A", "B"],
                "REGIONID": ["NSW1", "NSW1", "VIC1"],
            }
        )
        scada = pd.DataFrame(
            {
                "DUID": ["A", "A", "B", "B"],
                "SETTLEMENTDATE": pd.to_datetime(["2015/01/01 00:00:00", "2015/01/01 00:05:00", "2015/01/01 00:00:00", "2015/01/01 00:05:00"]),
                "SCADAVALUE": [150, 150, 200, 220],
            }
        )
        trading_load = pd.DataFrame(
            {
                "DUID": ["A", "B"],
                "SETTLEMENTDATE": pd.to_datetime(["2015/01/01 00:00:00", "2015/01/01 00:00:00"]),
                "TOTALCLEARED": [150, 200],
            }
        )
        dispatch_price = pd.DataFrame(
            {
                "REGIONID": ["NSW1", "NSW1", "VIC1", "VIC1"],
                "SETTLEMENTDATE": pd.to_datetime(["2015/01/01 00:00:00", "2015/01/01 00:05:00", "2015/01/01 00:00:00", "2015/01/01 00:05:00"]),
                "RRP": [99, 110, 300, 500],
            }
        )
        trading_price = pd.DataFrame(
            {
                "REGIONID": ["NSW1", "VIC1"],
                "SETTLEMENTDATE": pd.to_datetime(["2015/01/01 00:00:00", "2015/01/01 00:00:00"]),
                "RRP": [99, 300],
            }
        )
        region_summary = pd.DataFrame(
            {
                "REGIONID": ["NSW1", "NSW1", "VIC1", "VIC1"],
                "SETTLEMENTDATE": pd.to_datetime(["2015/01/01 00:00:00", "2015/01/01 00:05:00", "2015/01/01 00:00:00", "2015/01/01 00:05:00"]),
                "TOTALDEMAND": [5000, 5010, 8000, 8700],
            }
        )
        ix = pd.date_range(start=datetime(2015, 1, 1, 0, 0), end=datetime(2015, 1, 1, 0, 10) - timedelta(minutes=5), freq="5min")
        timeseries_df = pd.DataFrame({"SETTLEMENTDATE": ix})
        merged = custom_tables.merge_tables_for_plant_stats(
            timeseries_df, gen_info, gen_region, scada, trading_load, dispatch_price, trading_price, region_summary
        )
        self.assertEqual((4, 10), merged.shape)
        self.assertEqual(["A", "B", "A", "B"], merged.sort_values(["SETTLEMENTDATE", "DUID"])["DUID"].tolist())
