"""受约束的策略学习：模型提出参数，Python 验证；不执行模型生成的代码。"""
import csv, io, json, math, sqlite3, hashlib
from datetime import date
from dataclasses import dataclass, asdict
from .core import now

@dataclass(frozen=True)
class Strategy:
    window: int = 20
    threshold: float = 0.0
    def __post_init__(self):
        if type(self.window) is not int or not 5 <= self.window <= 60:
            raise ValueError('window 必须为 5–60 的整数')
        if type(self.threshold) not in (int,float) or not math.isfinite(self.threshold) or not -.1 <= self.threshold <= .1:
            raise ValueError('threshold 必须在 -0.1 至 0.1 之间')

def parse_csv(raw):
    rows=[]
    reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
    if not {'date','nav'}.issubset(reader.fieldnames or []):
        raise ValueError('CSV 必须包含 date,nav 两列')
    for r in reader:
        d=date.fromisoformat(r['date']); v=float(r['nav'])
        if not math.isfinite(v) or v<=0: raise ValueError('净值必须为有限正数')
        rows.append((d.isoformat(),v))
    rows.sort()
    if len({d for d,v in rows})!=len(rows): raise ValueError('日期重复')
    return rows

def backtest(rows, strategy, start, end, fee=.005):
    # t 日净值确认后产生信号，t+1 日净值成交；之后才承担涨跌。
    cash=1.; units=0.; pending=False; peak=1.; dd=0.; trades=0; costs=0.; curve=[]
    for i in range(start,end):
        nav=rows[i][1]
        if pending and not units:
            cost=cash*fee; costs+=cost; units=(cash-cost)/nav; cash=0.; trades+=1
        elif not pending and units:
            proceeds=units*nav; cost=proceeds*fee; costs+=cost; cash=proceeds-cost; units=0.; trades+=1
        equity=cash+units*nav*(1-fee) # 按扣除退出费用的估值
        peak=max(peak,equity); dd=max(dd,1-equity/peak); curve.append(equity)
        w=strategy.window
        pending=i>=w and nav/rows[i-w][1]-1>strategy.threshold
    return {'return':curve[-1]-1,'drawdown':dd,'trades':trades,'fees':costs,'score':curve[-1]-1-dd,'buy_hold':rows[end-1][1]/rows[start][1]*(1-fee)**2-1}

class LearningStore:
    def __init__(self,path):
        self.path=path
        with sqlite3.connect(path) as db:
            db.execute('CREATE TABLE IF NOT EXISTS learning_runs (id INTEGER PRIMARY KEY, created TEXT, code TEXT, fingerprint TEXT, result TEXT, UNIQUE(code,fingerprint))')
    def history(self,code):
        with sqlite3.connect(self.path) as db:
            return [json.loads(r[0]) for r in db.execute('SELECT result FROM learning_runs WHERE code=? ORDER BY id DESC LIMIT 20',(code,))]
    def save(self,code,fingerprint,result):
        with sqlite3.connect(self.path) as db:
            db.execute('INSERT INTO learning_runs(created,code,fingerprint,result) VALUES(?,?,?,?)',(now(),code,fingerprint,json.dumps(result,ensure_ascii=False)))
    def seen(self,code,fingerprint):
        with sqlite3.connect(self.path) as db:
            return bool(db.execute('SELECT 1 FROM learning_runs WHERE code=? AND fingerprint=?',(code,fingerprint)).fetchone())

def learn(rows,code,llm,store):
    if len(rows)<300: raise ValueError('至少需要300条净值记录')
    fingerprint=hashlib.sha256(json.dumps(rows).encode()).hexdigest()
    if store.seen(code,fingerprint): raise ValueError('该数据集已经评估，避免重复调参污染验证集')
    n=len(rows); split=int(n*.7); baseline=Strategy()
    train=backtest(rows,baseline,60,split)
    # 仅向模型提供训练段表现，不提供验证段数据或历史验证结果。
    prompt={'baseline':asdict(baseline),'training_metrics':train,'training_period':[rows[60][0],rows[split-1][0]]}
    raw=llm.chat([{'role':'system','content':'你是策略参数研究助手。根据训练表现提出一个趋势策略参数组合。只输出 JSON 对象，键严格为 window（5至60整数）、threshold（-0.1至0.1数字）。不得生成代码。'},{'role':'user','content':json.dumps(prompt)}])
    try:
        obj=json.loads(raw)
        if not isinstance(obj,dict) or set(obj)!={'window','threshold'}: raise ValueError('字段不合法')
        candidate=Strategy(**obj)
    except (ValueError,TypeError) as e: raise ValueError('模型输出非法策略，已拒绝') from e
    old=backtest(rows,baseline,split,n); new=backtest(rows,candidate,split,n)
    accepted=candidate!=baseline and new['score']>old['score'] and new['drawdown']<=old['drawdown'] and new['trades']>0
    result={'baseline':asdict(baseline),'candidate':asdict(candidate),'training':train,'candidate_training':backtest(rows,candidate,60,split),'validation_baseline':old,'validation_candidate':new,'validation_period':[rows[split][0],rows[-1][0]],'status':'candidate_for_paper' if accepted else 'rejected','fee_per_side':.005,'fingerprint':fingerprint,'created':now(),'limitations':'简化净值模拟；未模拟赎回到账、分红、限购、QDII延迟及实际费率。候选不自动上线。'}
    store.save(code,fingerprint,result)
    return result
