import unittest,tempfile
from datetime import date,timedelta
from pathlib import Path
from fund_agent.learning import *
class Mock:
    def chat(self,messages): return '{"window": 10, "threshold": 0.01}'
class Tests(unittest.TestCase):
    def rows(self): return [((date(2020,1,1)+timedelta(days=i)).isoformat(),1+i*.001) for i in range(400)]
    def test_loop(self):
        with tempfile.TemporaryDirectory() as d:
            s=LearningStore(Path(d)/'test.db'); r=learn(self.rows(),'test',Mock(),s)
            self.assertIn(r['status'],['rejected','candidate_for_paper']); self.assertEqual(len(s.history('test')),1)
            with self.assertRaises(ValueError): learn(self.rows(),'test',Mock(),s)
    def test_invalid(self):
        with self.assertRaises(ValueError): Strategy(0,0)
        with self.assertRaises(ValueError): parse_csv(b'date,nav\n2020-01-01,nan')
    def test_no_data(self):
        with self.assertRaises(ValueError): learn([], 'test',None,None)
    def test_no_future_trade(self):
        rows=self.rows(); r=backtest(rows,Strategy(5,0),60,62,0)
        self.assertEqual(r['return'],0); self.assertEqual(r['trades'],1)
