import importlib.util
from io import StringIO
from pathlib import Path
import unittest
from unittest.mock import patch


MODULE_PATH = Path(__file__).resolve().parents[1] / "query_fees.py"
spec = importlib.util.spec_from_file_location("query_fees", MODULE_PATH)
query_fees = importlib.util.module_from_spec(spec)
spec.loader.exec_module(query_fees)


class QueryFeesTests(unittest.TestCase):
    def test_charge_name_matching_uses_system_name_and_memo_name(self):
        self.assertTrue(query_fees._charge_name_matches("数学", "Ai一对一数学"))
        self.assertTrue(query_fees._charge_name_matches("情景剧", "情景剧ABC"))
        self.assertEqual(
            query_fees._extract_charge_name_from_memo("缴费类型：按课时缴费 缴费名称：Ai一对一费用 有效期至：2026/11/17"),
            "Ai一对一费用",
        )

    def test_fee_candidate_must_match_sheet_fee_name(self):
        item = {"chargeName": "情景剧ABC"}
        matching_logs = [
            {"memo": "缴费类型：按课时缴费 缴费名称：情景剧ABC费用 有效期至：2026/11/17"},
        ]
        mismatching_logs = [
            {"memo": "缴费类型：按课时缴费 缴费名称：Ai一对一费用 有效期至：2026/11/17"},
        ]

        self.assertTrue(query_fees._fee_candidate_matches("情景剧", item, matching_logs))
        self.assertFalse(query_fees._fee_candidate_matches("数学", item, matching_logs))
        self.assertFalse(query_fees._fee_candidate_matches("情景剧", item, mismatching_logs))

    def test_fee_candidate_falls_back_to_charge_name_when_logs_have_no_fee_name(self):
        item = {"chargeName": "情景剧ABC"}
        logs_without_fee_name = [
            {"memo": "系统续费记录", "type": "续费", "times": 24},
        ]

        self.assertTrue(query_fees._fee_candidate_matches("情景剧", item, logs_without_fee_name))

    def test_better_row_update_keeps_recorded_match_over_later_non_match(self):
        recorded = (
            {"_rid": "row-1", "系统变动": "ok", "是否录入系统": 1},
            {"name": "张三", "recorded": True, "reason": "课次与名称匹配"},
        )
        unrecorded = (
            {"_rid": "row-1", "系统变动": "later"},
            {"name": "张三", "recorded": False, "reason": "未命中系统课次或名称不匹配"},
        )

        self.assertIs(query_fees._choose_better_row_update(None, unrecorded), unrecorded)
        self.assertIs(query_fees._choose_better_row_update(recorded, unrecorded), recorded)
        self.assertIs(query_fees._choose_better_row_update(unrecorded, recorded), recorded)

    def test_wps_read_summary_lists_students_before_processing_message(self):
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
            query_fees._print_wps_read_summary(
                records,
                sheet_name="收入管理",
                fields=["姓名", "科目", "课次"],
                condition=condition,
                ctx_args={"name": None},
            )
            print("[12:00:00] 找到 2 条待处理记录...")

        text = out.getvalue()
        self.assertLess(text.index("共2个学生"), text.index("找到 2 条待处理记录"))
        self.assertIn("[学生列表]", text)
        self.assertIn("1. 张三 | 科目: 书法 | 课次: 16", text)
        self.assertIn("2. 李四 | 科目: 美术 | 课次: 24", text)
        self.assertIn("读取目录", text)
        self.assertIn("读取数据表: 收入管理", text)
        self.assertIn("是否录入系统 Equals(等于) ['0']", text)
        self.assertIn("姓名 NotEmpty(不为空) []", text)

    def test_wps_read_summary_omits_middle_when_many_students(self):
        records = [
            {"姓名": f"学生{i}", "科目": "书法", "课次": i}
            for i in range(1, 26)
        ]
        out = StringIO()

        with patch("sys.stdout", out):
            query_fees._print_wps_read_summary(
                records,
                sheet_name="收入管理",
                fields=["姓名", "科目", "课次"],
                condition={"mode": "AND", "criteria": []},
            )

        text = out.getvalue()
        self.assertIn("共25个学生", text)
        self.assertIn("1. 学生1 | 科目: 书法 | 课次: 1", text)
        self.assertIn("10. 学生10 | 科目: 书法 | 课次: 10", text)
        self.assertIn("... 中间省略 5 个学生 ...", text)
        self.assertIn("16. 学生16 | 科目: 书法 | 课次: 16", text)
        self.assertIn("25. 学生25 | 科目: 书法 | 课次: 25", text)
        self.assertNotIn("11. 学生11 | 科目: 书法 | 课次: 11", text)

    def test_update_dbt_row_uses_keyword_dict_for_single_row(self):
        calls = []

        def fake_update_dbt(**kwargs):
            calls.append(kwargs)

        query_fees._update_dbt_row(fake_update_dbt, {"_rid": "row-1", "系统变动": "ok"}, "张三")

        self.assertEqual(calls, [{"data": {"_rid": "row-1", "系统变动": "ok"}, "sheet_name": "收入管理"}])

    def test_update_dbt_row_falls_back_to_each_field_after_failure(self):
        calls = []

        def fake_update_dbt(**kwargs):
            calls.append(kwargs)
            if len(calls) == 1:
                raise RuntimeError("InternalError")

        query_fees._update_dbt_row(
            fake_update_dbt,
            {"_rid": "row-1", "系统变动": "ok", "是否录入系统": 1},
            "张三",
        )

        self.assertEqual(calls[0]["data"], {"_rid": "row-1", "系统变动": "ok", "是否录入系统": 1})
        self.assertEqual(calls[1]["data"], {"_rid": "row-1", "系统变动": "ok"})
        self.assertEqual(calls[2]["data"], {"_rid": "row-1", "是否录入系统": 1})


if __name__ == "__main__":
    unittest.main()
