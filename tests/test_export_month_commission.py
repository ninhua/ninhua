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

    def test_number_parsers_handle_blank_and_wrapped_values(self):
        export_month = load_export_month()

        self.assertEqual(export_month._to_float("1,234.5"), 1234.5)
        self.assertEqual(export_month._to_float(""), 0.0)
        self.assertEqual(export_month._to_int_safe("4.0"), 4)
        self.assertIsNone(export_month._to_int_safe(""))

    def test_special_rule_matching_and_share_calculation_are_shared(self):
        export_month = load_export_month()

        fixed_rule = export_month._find_special_rule(100, 4)
        zero_rule = export_month._find_special_rule(29.9, 1)

        self.assertEqual(fixed_rule["title"], "100元4次特殊提成")
        self.assertEqual(export_month._special_share(fixed_rule, 100), 20)
        self.assertEqual(export_month._special_share(zero_rule, 29.9), 0)
        self.assertIsNone(export_month._find_special_rule(100, 5))

    def test_summary_helpers_parse_common_row_fields(self):
        export_month = load_export_month()

        self.assertTrue(export_month._has_ratio_note("周老师 3%"))
        self.assertFalse(export_month._has_ratio_note("无比例"))
        self.assertEqual(export_month._share_amt_from_row({"成交金额": "1,200"}), 1200)
        self.assertEqual(export_month._share_amt_from_row({"成交金额": "", "提成金额": "45"}), 45)

    def test_add_rounded_total_and_detail_sort_key(self):
        export_month = load_export_month()
        totals = {}

        export_month._add_rounded_total(totals, "金溪", 10.12)
        export_month._add_rounded_total(totals, "金溪", 0.13)

        self.assertEqual(totals["金溪"], 10.25)
        self.assertLess(
            export_month._detail_date_sort_key({"日期": "2026/03/01"}),
            export_month._detail_date_sort_key({"日期": "2026/03/02"}),
        )


if __name__ == "__main__":
    unittest.main()
