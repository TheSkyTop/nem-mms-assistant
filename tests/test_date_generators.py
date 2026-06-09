from __future__ import annotations

import unittest
from datetime import datetime

from nem_dispatch_prices import date_generators


def dt(value: str) -> datetime:
    return datetime.strptime(value, "%Y/%m/%d %H:%M:%S")


class TestYearAndMonthGen(unittest.TestCase):
    def test_two_times_not_at_edge_of_month_return_one_month(self):
        times = list(date_generators.year_and_month_gen(dt("2017/01/02 00:00:00"), dt("2017/01/03 00:00:00")))
        self.assertEqual(times, [("2017", "01", None, None)])

    def test_two_times_first_at_edge_of_month_return_month_before_and_month_of_times(self):
        times = list(date_generators.year_and_month_gen(dt("2017/02/01 00:00:00"), dt("2017/02/03 00:00:00")))
        self.assertEqual(times[:2], [("2017", "01", None, None), ("2017", "02", None, None)])

    def test_two_times_first_at_edge_of_year_return_month_before_and_month_of_times(self):
        times = list(date_generators.year_and_month_gen(dt("2017/01/01 00:00:00"), dt("2017/01/03 00:00:00")))
        self.assertEqual(times[:2], [("2016", "12", None, None), ("2017", "01", None, None)])

    def test_two_times_second_at_edge_of_month_returns_one_month(self):
        times = list(date_generators.year_and_month_gen(dt("2017/01/05 00:00:00"), dt("2017/01/31 00:00:00")))
        self.assertEqual(times, [("2017", "01", None, None)])

    def test_two_times_second_at_edge_of_year_returns_one_month(self):
        times = list(date_generators.year_and_month_gen(dt("2017/12/02 00:00:00"), dt("2017/12/31 00:00:00")))
        self.assertEqual(times, [("2017", "12", None, None)])

    def test_two_times_in_middle_of_jan_and_march_return_3_months(self):
        times = list(date_generators.year_and_month_gen(dt("2017/01/05 00:00:00"), dt("2017/03/24 00:00:00")))
        self.assertEqual(times, [("2017", "01", None, None), ("2017", "02", None, None), ("2017", "03", None, None)])


class TestBidTableGen(unittest.TestCase):
    def test_legacy_monthly_cases_match_year_month_gen(self):
        cases = [
            ("2017/01/02 00:00:00", "2017/01/03 00:00:00", [("2017", "01", None, None)]),
            ("2017/02/01 00:00:00", "2017/02/03 00:00:00", [("2017", "01", None, None), ("2017", "02", None, None)]),
            ("2017/01/01 00:00:00", "2017/01/03 00:00:00", [("2016", "12", None, None), ("2017", "01", None, None)]),
            ("2017/01/05 00:00:00", "2017/01/31 00:00:00", [("2017", "01", None, None)]),
            ("2017/12/02 00:00:00", "2017/12/31 00:00:00", [("2017", "12", None, None)]),
            (
                "2017/01/05 00:00:00",
                "2017/03/24 00:00:00",
                [("2017", "01", None, None), ("2017", "02", None, None), ("2017", "03", None, None)],
            ),
        ]
        for start_time, end_time, expected in cases:
            with self.subTest(start_time=start_time, end_time=end_time):
                self.assertEqual(list(date_generators.bid_table_gen(dt(start_time), dt(end_time))), expected)

    def test_change_from_months_to_days(self):
        times = list(date_generators.bid_table_gen(dt("2021/02/01 00:00:00"), dt("2021/04/03 00:00:00")))
        self.assertEqual(
            times,
            [
                ("2021", "01", None, None),
                ("2021", "02", None, None),
                ("2021", "03", None, None),
                ("2021", "04", "01", None),
                ("2021", "04", "02", None),
                ("2021", "04", "03", None),
            ],
        )

    def test_include_previous_day_if_1st_market_day_of_month(self):
        times = list(date_generators.bid_table_gen(dt("2021/05/01 05:00:00"), dt("2021/05/03 05:00:00")))
        self.assertEqual(
            times,
            [
                ("2021", "04", "30", None),
                ("2021", "05", "01", None),
                ("2021", "05", "02", None),
                ("2021", "05", "03", None),
            ],
        )

    def test_include_previous_day_if_not_1st_market_day_of_month(self):
        times = list(date_generators.bid_table_gen(dt("2021/05/02 05:00:00"), dt("2021/05/03 05:00:00")))
        self.assertEqual(
            times,
            [("2021", "05", "01", None), ("2021", "05", "02", None), ("2021", "05", "03", None)],
        )


class TestCurrentTableGen(unittest.TestCase):
    def test_include_previous_day_if_1st_market_day_of_year(self):
        times = list(date_generators.current_gen(dt("2021/01/01 05:00:00"), dt("2021/01/03 05:00:00")))
        self.assertEqual(
            times,
            [
                ("2020", "12", "31", None),
                ("2021", "01", "01", None),
                ("2021", "01", "02", None),
                ("2021", "01", "03", None),
            ],
        )

    def test_include_previous_day_if_1st_market_day_of_month(self):
        times = list(date_generators.current_gen(dt("2021/05/01 05:00:00"), dt("2021/05/03 05:00:00")))
        self.assertEqual(
            times,
            [
                ("2021", "04", "30", None),
                ("2021", "05", "01", None),
                ("2021", "05", "02", None),
                ("2021", "05", "03", None),
            ],
        )

    def test_include_previous_day_if_not_1st_market_day_of_month(self):
        times = list(date_generators.current_gen(dt("2021/05/02 05:00:00"), dt("2021/05/03 05:00:00")))
        self.assertEqual(
            times,
            [("2021", "05", "01", None), ("2021", "05", "02", None), ("2021", "05", "03", None)],
        )

    def test_include_previous_day_if_before_4am(self):
        times = list(date_generators.current_gen(dt("2022/11/01 00:00:00"), dt("2022/11/01 05:15:00")))
        self.assertEqual(times, [("2022", "10", "31", None), ("2022", "11", "01", None)])


class TestYearMonthDayIndexGen(unittest.TestCase):
    def test_two_times_in_middle_of_adjacent_hours(self):
        times = list(date_generators.year_month_day_index_gen(dt("2013/01/05 12:20:00"), dt("2013/01/05 13:45:00")))
        self.assertEqual(times[0], ("2013", "01", "05", "1355"))
        self.assertEqual(times[-1], ("2013", "01", "05", "1200"))
        self.assertEqual(len(times), 24)

    def test_two_times_one_at_start_of_year_should_not_over_flow_to_previous_year(self):
        times = list(date_generators.year_month_day_index_gen(dt("2013/01/01 00:00:00"), dt("2013/01/01 01:00:00")))
        self.assertEqual(times[0], ("2013", "01", "01", "0155"))
        self.assertEqual(times[-1], ("2013", "01", "01", "0000"))
        self.assertEqual(len(times), 24)

    def test_two_times_one_at_start_of_month_should_not_over_flow_to_previous_month(self):
        times = list(date_generators.year_month_day_index_gen(dt("2013/02/01 00:00:00"), dt("2013/02/01 01:00:00")))
        self.assertEqual(times[0], ("2013", "02", "01", "0155"))
        self.assertEqual(times[-1], ("2013", "02", "01", "0000"))
        self.assertEqual(len(times), 24)

    def test_no_missing_values_in_a_week(self):
        times = list(date_generators.year_month_day_index_gen(dt("2013/02/01 00:00:00"), dt("2013/02/07 00:00:00")))
        self.assertEqual(times[0], ("2013", "02", "01", "2355"))
        self.assertEqual(times[-1], ("2013", "02", "07", "0000"))
        self.assertEqual(len(times), 1740)
