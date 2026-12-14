import json, sqlite3, urllib.request, re
from datetime import datetime, timezone
from pathlib import Path

MODEL = 'qwen3:4b'
BASE = 'http://127.0.0.1:11434'

def now():
    return datetime.now(timezone.utc).isoformat()

class Ollama:
    def status(self):
        with urllib.request.urlopen(BASE+'/api/tags', timeout=5) as r:
            return MODEL in [m['name'] for m in json.load(r)['models']]
    def chat(self, messages):
        body=json.dumps({'model':MODEL,'messages':messages,'stream':False,'think':False,'options':{'num_ctx':4096}}).encode()
        req=urllib.request.Request(BASE+'/api/chat',data=body,headers={'Content-Type':'application/json'})
        with urllib.request.urlopen(req,timeout=180) as r:
            return json.load(r)['message']['content']

class Store:
    def __init__(self,path):
        self.path=Path(path); self.path.parent.mkdir(parents=True,exist_ok=True)
        with sqlite3.connect(self.path) as db:
            db.execute('CREATE TABLE IF NOT EXISTS research (id INTEGER PRIMARY KEY, created TEXT, code TEXT, evidence TEXT, report TEXT)')
    def save(self,code,evidence,report):
        with sqlite3.connect(self.path) as db:
            db.execute('INSERT INTO research(created,code,evidence,report) VALUES(?,?,?,?)',(now(),code,json.dumps(evidence,ensure_ascii=False),report))
    def history(self):
        with sqlite3.connect(self.path) as db:
            return db.execute('SELECT created,code,evidence,report FROM research ORDER BY id DESC LIMIT 50').fetchall()

def metrics(rows):
    # 只计算单位净值变化，不将其误称为含分红总收益。
    clean=sorted({str(d):float(v) for d,v in rows if float(v)>0}.items())
    if len(clean)<2: raise ValueError('有效净值不足')
    peak=clean[0][1]; dd=0
    for _,v in clean:
        peak=max(peak,v); dd=max(dd,1-v/peak)
    return {'start':clean[0][0],'end':clean[-1][0],'observations':len(clean),'nav_change_pct':round((clean[-1][1]/clean[0][1]-1)*100,3),'nav_drawdown_pct':round(dd*100,3),'latest_nav':clean[-1][1]}

class AKShare:
    def fetch_rows(self,code):
        if not re.fullmatch(r'\d{6}',code): raise ValueError('请输入六位基金代码')
        import akshare as ak
        df=ak.fund_open_fund_info_em(symbol=code,indicator='单位净值走势')
        return [(str(d)[:10], v) for d, v in zip(df['净值日期'], df['单位净值'])]

    def fetch(self,code):
        rows = self.fetch_rows(code)
        return {'source':'AKShare / 东方财富','fetched_at':now(),'code':code,'metrics':metrics(rows),'limitations':'单位净值未复权，分红可能影响指标；不代表实时行情或可成交价格。'}

class Agent:
    def __init__(self,llm,provider,store):
        self.llm,self.provider,self.store=llm,provider,store
    def research(self,code):
        # 工具由程序显式调度，模型不能执行任意代码或交易。
        evidence=self.provider.fetch(code)
        report=self.llm.chat([{'role':'system','content':'你是基金研究助手。仅依据提供的数据，用中文解释净值变化、风险和数据局限。不得编造持仓、新闻或收益预测，不给出买卖指令。明确区分事实和推断。'},{'role':'user','content':json.dumps(evidence,ensure_ascii=False)}])
        self.store.save(code,evidence,report)
        return evidence,report
