import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from fund_agent.learning import Strategy
from fund_agent.workbench import RunConfig, Workbench, run_backtest, backtest_evidence


class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "agent.sqlite3"
        self.store = Workbench(self.path)

    def test_trade_ledger_and_restart_replay(self):
        navs = [10, 10, 10, 10, 10, 12, 8, 14]
        rows = [(f"2025-01-{index + 1:02}", nav) for index, nav in enumerate(navs)]
        key = self.store.add_snapshot("000001", "复权净值", "测试", rows)
        self.assertEqual(key, self.store.add_snapshot("000001", "复权净值", "测试", reversed(rows)))
        config = RunConfig(rows[0][0], rows[-1][0], 1, 2, 100)
        strategy = Strategy(5)
        result = run_backtest(rows, config, strategy)
        evidence = backtest_evidence(result)
        self.assertEqual(evidence["cash_period_count"], 2)
        self.assertEqual(evidence["latest_cash_periods"][0], [rows[0][0], rows[5][0]])
        buy, sell = result["trend"]["trades"]
        self.assertEqual((buy["signal_date"], buy["trade_date"]), ("2025-01-06", "2025-01-07"))
        self.assertEqual((buy["fee"], buy["units"]), (1, 12.375))
        self.assertAlmostEqual(sell["cash"], 169.785)
        self.assertGreater(result["trend"]["summary"]["fees"], 1)
        self.store.save_run(key, result)
        reopened = Workbench(self.path)
        saved = reopened.runs()[0][3]
        self.assertEqual(saved, run_backtest(reopened.snapshots()[key]["rows"],
                                            RunConfig(**saved["config"]), Strategy(**saved["strategy"])))

    def test_model_failure_preserves_evidence(self):
        class Offline:
            def chat(self, messages):
                raise ConnectionError("offline")

        rows = [("2025-01-01", 1), ("2025-01-02", 1.1)]
        key = self.store.add_snapshot("000001", "单位净值", "测试", rows)
        job, evidence = self.store.evidence(key, self.store.snapshots()[key])
        with self.assertRaises(ConnectionError):
            self.store.explain(job, evidence, Offline())
        self.assertEqual(Workbench(self.path).reports()[0][2:], (evidence, None))

    def test_chronology_and_holdout_reuse(self):
        rows = [((date(2025, 1, 1) + timedelta(days=i)).isoformat(), 1 + (i % 23) / 100)
                for i in range(260)]
        key = self.store.add_snapshot("000001", "复权净值", "测试", rows)
        snapshot = self.store.snapshots()[key]
        config = RunConfig(rows[0][0], rows[-1][0])
        result = self.store.evaluate(key, snapshot, config, rows[220][0])
        self.assertEqual(result, self.store.evaluate(key, snapshot, config, rows[220][0]))
        for fold in result["folds"]:
            self.assertLess(fold["training"][1], fold["period"][0])
            self.assertLess(fold["period"][1], result["holdout"][0])
        self.assertEqual(set(result["final"]["metrics"]), {"默认趋势", "候选趋势", "买入持有"})
        with self.assertRaisesRegex(ValueError, "重叠"):
            self.store.evaluate(key, snapshot, RunConfig(config.start, config.end, 0), rows[220][0])
        self.assertGreaterEqual(result["folds"][0]["training"][0], rows[60][0])
        earlier = RunConfig(rows[0][0], rows[215][0])
        with self.assertRaisesRegex(ValueError, "向前推进"):
            self.store.evaluate(key, snapshot, earlier, rows[190][0])
