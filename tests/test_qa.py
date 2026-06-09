from __future__ import annotations

import unittest

from nem_dispatch_prices.qa import answer_question
from nem_dispatch_prices.schema import connect, init_db


class TestQuestionAnswering(unittest.TestCase):
    def setUp(self):
        self.conn = connect(":memory:")
        init_db(self.conn)
        self.conn.executemany(
            """
            INSERT INTO dispatch_price (
                settlementdate, intervention, regionid, runno, dispatchinterval, rrp
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                ("2024/01/01 00:05:00", 0, "NSW1", 1, 1, 80.0),
                ("2024/01/01 00:10:00", 0, "NSW1", 1, 2, 100.0),
                ("2024/01/01 00:05:00", 0, "VIC1", 1, 1, 50.0),
            ],
        )
        self.conn.executemany(
            """
            INSERT INTO unit_watchlist (duid, unit_name, unit_group, technology, regionid)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                ("BAT1", "Battery", "battery", "Battery", "NSW1"),
                ("GEN1", "Generator", "traditional", "Coal", "NSW1"),
            ],
        )
        self.conn.executemany(
            """
            INSERT INTO bid_day_offer (
                settlementdate, duid, bidtype, direction, priceband1, priceband2
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                ("2024/01/01 00:00:00", "BAT1", "ENERGY", "GEN", -10.0, 100.0),
                ("2024/01/01 00:00:00", "GEN1", "ENERGY", "GEN", 50.0, 90.0),
            ],
        )
        self.conn.executemany(
            """
            INSERT INTO bid_per_offer (
                settlementdate, duid, bidtype, direction, interval_datetime, maxavail, bandavail1, bandavail2
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("2024/01/01 00:00:00", "BAT1", "ENERGY", "GEN", "2024/01/01 00:05:00", 100.0, 20.0, 30.0),
                ("2024/01/01 00:00:00", "GEN1", "ENERGY", "GEN", "2024/01/01 00:05:00", 200.0, 100.0, 50.0),
            ],
        )
        self.conn.executemany(
            """
            INSERT INTO generator_closure (duid, regionid, site_name, expected_closure_year, commitment_status)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                ("BAT1", "NSW1", "Battery Site", 2045, "In Service"),
                ("GEN1", "NSW1", "Generator Site", 2035, "In Service"),
            ],
        )
        self.conn.executemany(
            """
            INSERT INTO dudetail (
                effectivedate, duid, versionno, regionid, connectionpointid,
                transmissionlossfactor, distributionlossfactor, maxcapacity
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("2023/01/01 00:00:00", "BAT1", 1, "NSW1", "BAT_CP", 0.98, 1.01, 100.0),
                ("2023/01/01 00:00:00", "GEN1", 1, "NSW1", "GEN_CP", 0.95, 1.00, 500.0),
            ],
        )
        self.conn.executemany(
            """
            INSERT INTO generator_metadata (
                plant_key, plant_name, generation_type, fuel_type, operator, state,
                regionid, capacity_mw, dispatch_type
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("batterysite", "Battery Site", "Battery", "Battery", "BatteryCo", "NSW", "NSW1", 100.0, "Scheduled"),
                ("generatorsite", "Generator Site", "Steam", "Coal", "GenCo", "NSW", "NSW1", 500.0, "Scheduled"),
            ],
        )
        self.conn.executemany(
            """
            INSERT INTO dispatch_load (
                settlementdate, duid, intervention, dispatchinterval, totalcleared, initialmw, availability
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("2024/01/01 00:05:00", "BAT1", 0, "1", 45.0, 40.0, 90.0),
                ("2024/01/01 00:05:00", "GEN1", 0, "1", 160.0, 155.0, 220.0),
            ],
        )
        self.conn.executemany(
            """
            INSERT INTO dispatch_unit_scada (settlementdate, duid, scadavalue)
            VALUES (?, ?, ?)
            """,
            [
                ("2024/01/01 00:05:00", "BAT1", 43.0),
                ("2024/01/01 00:05:00", "GEN1", 158.0),
            ],
        )
        self.conn.execute(
            """
            INSERT INTO dispatchregionsum (
                settlementdate, regionid, intervention, totaldemand, availablegeneration, availableload
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("2024/01/01 00:05:00", "NSW1", 0, 7000.0, 9000.0, 300.0),
        )
        self.conn.commit()

    def tearDown(self):
        self.conn.close()

    def test_average_price_question(self):
        answer = answer_question(
            self.conn,
            "What was the average price in NSW1 from 2024/01/01 00:00:00 to 2024/01/01 00:10:00?",
        )
        self.assertEqual("regional_price_summary", answer.intent)
        self.assertEqual(("NSW1", 2, 90.0, 80.0, 100.0, "2024/01/01 00:05:00", "2024/01/01 00:10:00"), answer.rows[0])

    def test_latest_price_question(self):
        answer = answer_question(self.conn, "latest 1 price for NSW1")
        self.assertEqual("latest_prices", answer.intent)
        self.assertEqual(1, len(answer.rows))
        self.assertEqual("2024/01/01 00:10:00", answer.rows[0][0])

    def test_monthly_bid_stats_question(self):
        answer = answer_question(
            self.conn,
            "compare battery and traditional energy bids from 2024/01/01 to 2024/01/02",
        )
        self.assertEqual("monthly_bid_stats", answer.intent)
        self.assertEqual(2, len(answer.rows))
        self.assertEqual({"battery", "traditional"}, {row[1] for row in answer.rows})

    def test_glossary_question(self):
        answer = answer_question(self.conn, "what is DUID?")
        self.assertEqual("glossary", answer.intent)
        self.assertEqual("DUID", answer.rows[0][0])

    def test_catalog_question(self):
        answer = answer_question(self.conn, "what tables are available?")
        self.assertEqual("catalog", answer.intent)
        self.assertTrue(any(row[0] == "DISPATCHPRICE" for row in answer.rows))

    def test_relative_bid_question(self):
        answer = answer_question(self.conn, "last 7 days bids")
        self.assertEqual("monthly_bid_stats", answer.intent)
        self.assertEqual(0, len(answer.rows))

    def test_generator_info_question(self):
        answer = answer_question(self.conn, "all generators information in NSW1")
        self.assertEqual("generator_info", answer.intent)
        self.assertTrue(any(row[0] == "BAT1" for row in answer.rows))
        bat_row = next(row for row in answer.rows if row[0] == "BAT1")
        self.assertEqual("Battery", bat_row[3])
        self.assertEqual(100.0, bat_row[7])

    def test_daily_bid_monitor_question(self):
        answer = answer_question(
            self.conn,
            "daily bids for BAT1 from 2024/01/01 00:00:00 to 2024/01/02",
        )
        self.assertEqual("daily_bid_monitor", answer.intent)
        self.assertEqual(1, len(answer.rows))
        row = dict(zip(answer.columns, answer.rows[0]))
        self.assertEqual("BAT1", row["duid"])
        self.assertEqual(45.0, row["avg_dispatch_target_mw"])
        self.assertEqual(80.0, row["avg_region_rrp"])
        self.assertEqual("Battery", row["fuel_type"])

    def test_generator_snapshot_question(self):
        answer = answer_question(
            self.conn,
            "generator snapshot for BAT1 from 2024/01/01 00:00:00 to 2024/01/02",
        )
        self.assertEqual("generator_snapshot", answer.intent)
        self.assertEqual(1, len(answer.rows))
        self.assertEqual("BAT1", answer.rows[0][1])
        self.assertEqual(50.0, answer.rows[0][7])
        self.assertEqual(56.0, answer.rows[0][8])
        self.assertEqual(45.0, answer.rows[0][9])
        self.assertEqual(80.0, answer.rows[0][12])


if __name__ == "__main__":
    unittest.main()
