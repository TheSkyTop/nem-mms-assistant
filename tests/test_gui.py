from __future__ import annotations

import importlib
import unittest


class TestGuiModule(unittest.TestCase):
    def test_gui_module_imports(self):
        module = importlib.import_module("nem_dispatch_prices.gui")
        self.assertTrue(hasattr(module, "App"))
        self.assertTrue(hasattr(module, "main"))

    def test_web_module_imports(self):
        module = importlib.import_module("nem_dispatch_prices.web")
        self.assertTrue(hasattr(module, "Handler"))
        self.assertTrue(hasattr(module, "main"))


if __name__ == "__main__":
    unittest.main()
