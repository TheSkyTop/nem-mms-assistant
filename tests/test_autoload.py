from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nem_dispatch_prices.autoload import auto_load_for_question
from nem_dispatch_prices.schema import connect, init_db


class TestAutoLoad(unittest.TestCase):
    def test_generator_info_does_not_force_dudetail_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn = connect(":memory:")
            try:
                init_db(conn)
                with patch("nem_dispatch_prices.autoload.download_table_month_chunks") as download:
                    rows = auto_load_for_question(conn, "all generators information in NSW1", Path(tmp))
                self.assertEqual(0, rows)
                download.assert_not_called()
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
