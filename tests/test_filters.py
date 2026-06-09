from __future__ import annotations

import unittest
from datetime import datetime

import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal

from nem_dispatch_prices import filters


def dt(value: str) -> datetime:
    return datetime.strptime(value, "%Y/%m/%d %H:%M:%S")


def parsed_frame(values: dict[str, list[str]]) -> pd.DataFrame:
    frame = pd.DataFrame(values)
    for column in frame.columns:
        frame[column] = pd.to_datetime(frame[column], format="%Y/%m/%d %H:%M:%S")
    return frame


class TestFiltersStartDate(unittest.TestCase):
    def setUp(self):
        self.data = pd.DataFrame(
            {
                "START_DATE": ["2011/01/01 00:00:00", "2015/01/01 00:00:00"],
                "END_DATE": ["2015/01/01 00:00:00", "2015/07/01 00:12:00"],
            }
        )

    def test_start_end_overlap_cases(self):
        cases = [
            ("2014/06/01 00:00:00", "2014/09/01 00:13:00", [0]),
            ("2015/04/01 00:00:00", "2015/05/01 00:13:00", [1]),
            ("2011/04/01 00:00:00", "2015/05/01 00:13:00", [0, 1]),
            ("2018/04/01 00:00:00", "2019/05/01 00:13:00", []),
            ("2010/04/01 00:00:00", "2010/05/01 00:13:00", []),
        ]
        for start_time, end_time, indexes in cases:
            with self.subTest(start_time=start_time, end_time=end_time):
                result = filters.filter_on_start_and_end_date(self.data, dt(start_time), dt(end_time)).reset_index(drop=True)
                aim = self.data.iloc[indexes, :].reset_index(drop=True)
                aim["START_DATE"] = pd.to_datetime(aim["START_DATE"], format="%Y/%m/%d %H:%M:%S")
                aim["END_DATE"] = pd.to_datetime(aim["END_DATE"], format="%Y/%m/%d %H:%M:%S")
                assert_frame_equal(aim, result)


class TestFiltersEffectiveDate(unittest.TestCase):
    def setUp(self):
        self.data = pd.DataFrame({"EFFECTIVEDATE": ["2011/01/01 00:00:00", "2015/01/01 00:00:00"]})

    def test_effective_date_cases(self):
        cases = [
            ("2014/06/01 00:00:00", "2014/09/01 00:13:00", [0]),
            ("2015/04/01 00:00:00", "2015/05/01 00:13:00", [0, 1]),
            ("2011/04/01 00:00:00", "2015/05/01 00:13:00", [0, 1]),
            ("2018/04/01 00:00:00", "2019/05/01 00:13:00", [0, 1]),
            ("2010/04/01 00:00:00", "2010/05/01 00:13:00", []),
        ]
        for start_time, end_time, indexes in cases:
            with self.subTest(start_time=start_time, end_time=end_time):
                result = filters.filter_on_effective_date(self.data, dt(start_time), dt(end_time)).reset_index(drop=True)
                aim = self.data.iloc[indexes, :].reset_index(drop=True)
                aim["EFFECTIVEDATE"] = pd.to_datetime(aim["EFFECTIVEDATE"], format="%Y/%m/%d %H:%M:%S")
                assert_frame_equal(aim, result)


class DateColumnFilterMixin:
    column = ""
    filter_func = None

    def setUp(self):
        self.data = pd.DataFrame({self.column: ["2011/01/01 00:00:00", "2015/01/01 00:00:00"]})

    def test_date_column_cases(self):
        cases = [
            ("2010/06/01 00:00:00", "2011/09/01 00:13:00", [0]),
            ("2014/04/01 00:00:00", "2015/05/01 00:13:00", [1]),
            ("2010/12/31 23:59:00", "2015/05/01 00:00:00", [0, 1]),
            ("2018/04/01 00:00:00", "2019/05/01 00:13:00", []),
            ("2010/04/01 00:00:00", "2010/05/01 00:13:00", []),
            ("2010/04/01 00:00:00", "2010/12/31 23:59:00", []),
        ]
        for start_time, end_time, indexes in cases:
            with self.subTest(start_time=start_time, end_time=end_time):
                result = self.filter_func(self.data, dt(start_time), dt(end_time)).reset_index(drop=True)
                aim = self.data.iloc[indexes, :].reset_index(drop=True)
                aim[self.column] = pd.to_datetime(aim[self.column], format="%Y/%m/%d %H:%M:%S")
                assert_frame_equal(aim, result)


class TestFiltersSettlementDate(DateColumnFilterMixin, unittest.TestCase):
    column = "SETTLEMENTDATE"
    filter_func = staticmethod(filters.filter_on_settlementdate)


class TestFiltersTimestamp(DateColumnFilterMixin, unittest.TestCase):
    column = "TIMESTAMP"
    filter_func = staticmethod(filters.filter_on_timestamp)


class TestFiltersIntervalDatetime(DateColumnFilterMixin, unittest.TestCase):
    column = "INTERVAL_DATETIME"
    filter_func = staticmethod(filters.filter_on_interval_datetime)


class TestFiltersColumnValue(unittest.TestCase):
    def setUp(self):
        self.int_filter_data = pd.DataFrame({"INTCOL": [1, 10, 100, -5, 0, 10, 10]})
        self.int_and_string_filter_data = pd.DataFrame(
            {
                "INTCOL": [1, 10, 100, -5, 0, 10, 10],
                "STRINGCOL": ["1", "10", "100", "-5", "0", "10", "10"],
            }
        )

    def test_filter_one_col_one_value_positive_ints(self):
        result = filters.filter_on_column_value(self.int_filter_data, ("INTCOL",), ([10],)).reset_index(drop=True)
        assert_frame_equal(pd.DataFrame({"INTCOL": [10, 10, 10]}), result)

    def test_filter_one_col_two_values_positive_and_negative_ints(self):
        result = filters.filter_on_column_value(self.int_filter_data, ("INTCOL",), ([10, -5],)).reset_index(drop=True)
        assert_frame_equal(pd.DataFrame({"INTCOL": [10, -5, 10, 10]}), result)

    def test_filter_two_cols_one_value_each_not_matching(self):
        result = filters.filter_on_column_value(
            self.int_and_string_filter_data, ("INTCOL", "STRINGCOL"), ([10], ["100"])
        ).reset_index(drop=True)
        aim = pd.DataFrame({"INTCOL": [], "STRINGCOL": []}).astype(dtype={"INTCOL": np.int64, "STRINGCOL": str})
        assert_frame_equal(aim, result)

    def test_filter_two_cols_one_value_each_matching(self):
        result = filters.filter_on_column_value(
            self.int_and_string_filter_data, ("INTCOL", "STRINGCOL"), ([10], ["10"])
        ).reset_index(drop=True)
        aim = pd.DataFrame({"INTCOL": [10, 10, 10], "STRINGCOL": ["10", "10", "10"]})
        assert_frame_equal(aim, result)

    def test_filter_just_one_of_two_cols(self):
        result = filters.filter_on_column_value(self.int_and_string_filter_data, ("INTCOL",), ([10],)).reset_index(drop=True)
        aim = pd.DataFrame({"INTCOL": [10, 10, 10], "STRINGCOL": ["10", "10", "10"]})
        assert_frame_equal(aim, result)

    def test_filter_one_empty_values_returns_empty_data_frame(self):
        result = filters.filter_on_column_value(self.int_and_string_filter_data, ("INTCOL",), ([],)).reset_index(drop=True)
        aim = pd.DataFrame({"INTCOL": [], "STRINGCOL": []}).astype(dtype={"INTCOL": np.int64, "STRINGCOL": str})
        assert_frame_equal(aim, result)
