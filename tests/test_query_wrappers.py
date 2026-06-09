from __future__ import annotations

import unittest
from datetime import datetime

import pandas as pd
from pandas.testing import assert_frame_equal

from nem_dispatch_prices import query_wrappers


class TestDispatchDateSetup(unittest.TestCase):
    def test_start_time_and_end_time(self):
        start_time, end_time = query_wrappers.dispatch_date_setup(
            "2017/01/01 00:10:00",
            "2019/06/03 12:15:00",
        )
        self.assertEqual(start_time, "2016/12/30 23:59:59")
        self.assertEqual(end_time, "2019/06/03 00:00:00")


class TestFCASFinalise(unittest.TestCase):
    def test_string_cleanup(self):
        data = pd.DataFrame(
            {
                "StingsWithSpaces": [" HELLO ", "foo and baa ", " at front"],
                "INTs2ignore": [1, 2, 3],
                "StingsWithSpaces2": [" HELLO ", "foo and baa ", " at front"],
            }
        )
        result = query_wrappers.fcas4s_finalise(data, None, None)
        aim = pd.DataFrame(
            {
                "StingsWithSpaces": ["HELLO", "foo and baa", "at front"],
                "INTs2ignore": [1, 2, 3],
                "StingsWithSpaces2": ["HELLO", "foo and baa", "at front"],
            }
        )
        assert_frame_equal(aim, result)


class TestMostRecent(unittest.TestCase):
    def setUp(self):
        self.data = pd.DataFrame(
            {
                "EFFECTIVEDATE": ["2017/01/01 00:00:00", "2017/01/04 00:15:00", "2018/05/01 00:00:00"],
                "VERSIONNO": ["5", "1", "1"],
                "GENCONID": ["ID1", "ID1", "ID1"],
            }
        )
        self.data["EFFECTIVEDATE"] = pd.to_datetime(self.data["EFFECTIVEDATE"], format="%Y/%m/%d %H:%M:%S")

        self.repeated = pd.DataFrame(
            {
                "EFFECTIVEDATE": ["2017/01/01 00:00:00", "2017/01/04 00:15:00", "2017/01/04 00:15:00"],
                "VERSIONNO": ["5", "1", "2"],
                "GENCONID": ["ID1", "ID1", "ID1"],
            }
        )
        self.repeated["EFFECTIVEDATE"] = pd.to_datetime(self.repeated["EFFECTIVEDATE"], format="%Y/%m/%d %H:%M:%S")

        self.two_ids = pd.concat(
            [self.repeated, self.repeated.assign(GENCONID="ID2")],
            ignore_index=True,
        )

    def test_one_id_start_date_after_all(self):
        result = query_wrappers.most_recent_records_before_start_time(
            self.data,
            datetime.strptime("2019/06/01 00:00:00", "%Y/%m/%d %H:%M:%S"),
            "dummy",
        ).reset_index(drop=True)
        aim = pd.DataFrame({"EFFECTIVEDATE": ["2018/05/01 00:00:00"], "VERSIONNO": ["1"], "GENCONID": ["ID1"]})
        aim["EFFECTIVEDATE"] = pd.to_datetime(aim["EFFECTIVEDATE"], format="%Y/%m/%d %H:%M:%S")
        assert_frame_equal(aim, result)

    def test_one_id_start_date_after_first(self):
        start_time = datetime.strptime("2017/01/01 01:00:00", "%Y/%m/%d %H:%M:%S")
        result = query_wrappers.most_recent_records_before_start_time(self.data, start_time, "dummy")
        result = result.sort_values("EFFECTIVEDATE", ascending=False).reset_index(drop=True)
        aim = self.data.sort_values("EFFECTIVEDATE", ascending=False).reset_index(drop=True)
        assert_frame_equal(aim, result)

    def test_one_id_start_date_before_all(self):
        start_time = datetime.strptime("2010/01/01 01:00:00", "%Y/%m/%d %H:%M:%S")
        result = query_wrappers.most_recent_records_before_start_time(self.data, start_time, "dummy")
        result = result.sort_values("EFFECTIVEDATE", ascending=False).reset_index(drop=True)
        aim = self.data.sort_values("EFFECTIVEDATE", ascending=False).reset_index(drop=True)
        assert_frame_equal(aim, result)

    def test_repeated_effective_date_start_date_after_all(self):
        result = query_wrappers.most_recent_records_before_start_time(
            self.repeated,
            datetime.strptime("2019/06/01 00:00:00", "%Y/%m/%d %H:%M:%S"),
            "dummy",
        ).reset_index(drop=True)
        aim = pd.DataFrame(
            {
                "EFFECTIVEDATE": ["2017/01/04 00:15:00", "2017/01/04 00:15:00"],
                "VERSIONNO": ["1", "2"],
                "GENCONID": ["ID1", "ID1"],
            }
        )
        aim["EFFECTIVEDATE"] = pd.to_datetime(aim["EFFECTIVEDATE"], format="%Y/%m/%d %H:%M:%S")
        assert_frame_equal(aim, result)

    def test_two_ids_repeated_effective_date_start_date_after_all(self):
        result = query_wrappers.most_recent_records_before_start_time(
            self.two_ids,
            datetime.strptime("2019/06/01 00:00:00", "%Y/%m/%d %H:%M:%S"),
            "dummy",
        ).reset_index(drop=True)
        self.assertEqual(4, len(result))
        self.assertEqual(["ID1", "ID1", "ID2", "ID2"], result["GENCONID"].tolist())
