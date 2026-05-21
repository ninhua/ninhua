import importlib.util
from io import StringIO
from pathlib import Path
import unittest
from unittest.mock import patch


MODULE_PATH = Path(__file__).resolve().parents[1] / "add_or_renew.py"
spec = importlib.util.spec_from_file_location("add_or_renew", MODULE_PATH)
add_or_renew = importlib.util.module_from_spec(spec)
spec.loader.exec_module(add_or_renew)


class AddOrRenewTests(unittest.TestCase):
    def test_extract_charge_name_from_memo(self):
        self.assertEqual(
            add_or_renew._extract_charge_name_from_memo("缴费类型：按课时缴费 缴费名称：Ai一对一费用 有效期至：2026/11/17"),
            "Ai一对一费用",
        )

    def test_resolve_change_title_prefers_matching_memo_name(self):
        log = {"memo": "缴费类型：按课时缴费 缴费名称：Ai一对一费用 有效期至：2026/11/17"}
        self.assertEqual(
            add_or_renew._resolve_change_title("Ai", "情景剧ABC", log, "cid-1"),
            "Ai一对一费用",
        )
        self.assertEqual(
            add_or_renew._resolve_change_title("英语", "情景剧ABC", log, "cid-1"),
            "情景剧ABC",
        )

    def test_charge_name_match_allows_table_name_inside_system_name(self):
        self.assertTrue(add_or_renew._charge_name_matches("书法", "书法续"))
        self.assertTrue(add_or_renew._charge_name_matches("书法", "硬笔书法费用续"))

    def test_successful_submit_without_charge_id_marks_row_entered(self):
        calls = []
        add_or_renew.update_dbt = lambda **kwargs: calls.append(kwargs)
        self.addCleanup(lambda: delattr(add_or_renew, "update_dbt"))

        add_or_renew._mark_entered_after_submit(
            {"_rid": "row-1"},
            {"obj": {"code": 200, "result": [{"response": {}}]}, "chargeId": None},
            "书法费用",
        )

        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["data"]["_rid"], "row-1")
        self.assertEqual(calls[0]["data"]["是否录入系统"], 1)
        self.assertIn("书法费用", calls[0]["data"]["系统变动"])

    def test_wps_read_summary_prints_before_student_rows(self):
        condition = {
            "mode": "AND",
            "criteria": [
                {"field": "是否录入系统", "op": "Equals", "values": ["0"]},
                {"field": "姓名", "op": "NotEmpty", "values": []},
            ],
        }
        records = [
            {"姓名": "张三", "科目": "书法", "课次": 16},
            {"姓名": "李四", "科目": "美术", "课次": 24},
        ]
        out = StringIO()

        with patch("sys.stdout", out):
            add_or_renew._print_wps_read_summary(
                records,
                sheet_name="2026.5月招生表",
                fields=["姓名", "是否录入系统"],
                condition=condition,
                target_id=None,
                target_name=None,
            )
            print("[调试] 表格数据: 张三")

        text = out.getvalue()
        self.assertLess(text.index("共2个学生"), text.index("[调试] 表格数据"))
        self.assertIn("[学生列表]", text)
        self.assertIn("1. 张三 | 科目: 书法 | 课次: 16", text)
        self.assertIn("2. 李四 | 科目: 美术 | 课次: 24", text)
        self.assertIn("读取目录", text)
        self.assertIn("读取数据表: 2026.5月招生表", text)
        self.assertIn("是否录入系统 Equals(等于) ['0']", text)
        self.assertIn("姓名 NotEmpty(不为空) []", text)


if __name__ == "__main__":
    unittest.main()
