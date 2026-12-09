import unittest,tempfile
from pathlib import Path
from fund_agent.core import Agent,Store,metrics,AKShare
class MockLLM:
    def chat(self,messages): return '测试报告（非真实模型输出）'
class MockProvider:
    def fetch(self,code): return {'code':code,'source':'synthetic test fixture'}
class Tests(unittest.TestCase):
    def test_metrics(self):
        m=metrics([('2020-01-01',1),('2020-01-02',2),('2020-01-03',1.5)])
        self.assertEqual(m['nav_change_pct'],50); self.assertEqual(m['nav_drawdown_pct'],25)
    def test_persistence(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'db.sqlite'; Agent(MockLLM(),MockProvider(),Store(p)).research('000001')
            self.assertEqual(Store(p).history()[0][1],'000001')
    def test_invalid_code(self):
        with self.assertRaises(ValueError): AKShare().fetch('abc')
    def test_insufficient(self):
        with self.assertRaises(ValueError): metrics([('2020-01-01',1)])
    def test_failure_not_saved(self):
        class Broken:
            def chat(self,m): raise RuntimeError('offline')
        with tempfile.TemporaryDirectory() as d:
            s=Store(Path(d)/'db.sqlite')
            with self.assertRaises(RuntimeError): Agent(Broken(),MockProvider(),s).research('000001')
            self.assertEqual(s.history(),[])
