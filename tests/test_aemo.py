from __future__ import annotations

import unittest

from nem_dispatch_prices.aemo import archive_table_url, archive_table_url_for_chunk


class TestAemoArchiveUrls(unittest.TestCase):
    def test_core_mms_tables_are_supported(self):
        tables = (
            "DISPATCHLOAD",
            "DISPATCHREGIONSUM",
            "DISPATCH_UNIT_SCADA",
            "DUDETAIL",
        )
        for table in tables:
            with self.subTest(table=table):
                url = archive_table_url(table, 2024, 7)
                self.assertIn(f"PUBLIC_DVD_{table}_202407010000.zip", url)

    def test_core_mms_tables_are_supported_in_chunked_archive_format(self):
        url = archive_table_url_for_chunk("DUDETAIL", 2024, 8, 1)
        self.assertIn("PUBLIC_ARCHIVE%23DUDETAIL%23FILE01%23202408010000.zip", url)


if __name__ == "__main__":
    unittest.main()
