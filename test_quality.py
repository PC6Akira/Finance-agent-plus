import unittest
from datetime import date

from fund_agent.quality import BASE, compare_factors, percentiles, read_panel, score_group


class QualityTests(unittest.TestCase):
    def test_ranks_and_ties(self):
        self.assertEqual(percentiles({"a": 1, "b": 1, "c": 2}, False),
                         {"a": 75, "b": 75, "c": 0})
        self.assertEqual(percentiles({"a": 1}, False), {"a": None})

    def test_point_in_time_and_experiment(self):
        header = "date,available_on,code,peer,cost,tracking_error,drawdown,scale,previous_scale,outcome_end,forward_return"
        lines = [header]
        for month in ("01", "02", "03"):
            end = "2025-03-05" if month == "02" else f"2025-{month}-20"
            lines.extend([f"2025-{month}-10,2025-{month}-09,a,P,.005,.01,.12,10,8,{end},.01",
                          f"2025-{month}-10,2025-{month}-09,b,P,.008,.012,.15,15,16,{end},.02"])
        data = "\n".join(lines)
        rows = read_panel(data.encode())
        weights = dict.fromkeys(BASE, 25)
        scored = score_group(rows[:2], weights, {"drawdown": .13})
        self.assertEqual(scored[0]["code"], "a")
        self.assertIsNone(scored[1]["total"])
        result = compare_factors(rows, date(2025, 3, 1), weights, {})
        self.assertEqual(result["skipped_groups"], 1)
        self.assertEqual(result["periods"]["留出期"]["groups"], 1)
        with self.assertRaisesRegex(ValueError, "尚未披露"):
            read_panel(data.replace("2025-01-09", "2025-01-12").encode())
