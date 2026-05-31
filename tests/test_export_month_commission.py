import importlib.util
import sys
import types
import unittest
from pathlib import Path


def load_export_month():
    sys.modules.setdefault("pandas", types.SimpleNamespace())
    module_path = Path(__file__).resolve().parents[1] / "export_month.py"
    spec = importlib.util.spec_from_file_location("export_month_for_test", module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ExportMonthCommissionTests(unittest.TestCase):
    def test_ladder_commission_rate_uses_single_threshold(self):
        export_month = load_export_month()

        self.assertEqual(export_month._ladder_commission_rate(9999.99), 0.03)
        self.assertEqual(export_month._ladder_commission_rate(10000), 0.05)

    def test_ladder_commission_uses_teacher_total_for_rate(self):
        export_month = load_export_month()

        self.assertEqual(export_month._ladder_commission(2000, 9000), 60)
        self.assertEqual(export_month._ladder_commission(2000, 10000), 100)


if __name__ == "__main__":
    unittest.main()
