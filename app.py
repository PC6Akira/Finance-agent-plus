"""FastAPI entry point for the local Fund Agent workbench."""
import os
import random
from datetime import date, timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from fund_agent.core import AKShare, Ollama
from fund_agent.learning import LearningStore, Strategy, parse_csv
from fund_agent.quality import BASE, compare_factors, read_panel, score_group
from fund_agent.workbench import Workbench, RunConfig, backtest_evidence, run_backtest

ROOT = Path(__file__).parent
app = FastAPI(title="Fund Agent", version="0.6")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
store = Workbench(os.getenv("FUND_DB", ROOT / "data/agent.sqlite3"))
llm = Ollama()


@app.exception_handler(ValueError)
async def invalid(_, error):
    return JSONResponse({"detail": str(error)}, status_code=400)


def external(call, message):
    try:
        return call()
    except Exception as error:
        raise HTTPException(502, message) from error


def samples():
    names = ["宽基成长指数", "科技创新指数", "红利低波指数", "消费精选指数", "医药健康指数"]
    for i, name in enumerate(names):
        rng = random.Random([18, 82, 321, 10, 214][i])
        value = 1.05 + i * .14
        rows = []
        for offset in range(550):
            day = date(2026, 12, 15) - timedelta(days=549-offset)
            if day.weekday() < 5:
                value *= 1 + rng.gauss(.00075, .009)
                rows.append((day.isoformat(), round(value, 4)))
        yield name, rows


@app.get("/api/funds")
def funds():
    return [{"id": key, **item} for key, item in store.snapshots().items()]


@app.post("/api/examples")
def examples():
    return [store.add_snapshot(f"99000{i}", "单位净值",
                               "模拟 · " + name, rows) for i, (name, rows) in enumerate(samples())]


class ImportData(BaseModel):
    code: str = Field(pattern=r"^[0-9]{6}$")
    basis: str = "单位净值"
    csv: str | None = None
    filename: str = "data.csv"


@app.post("/api/import")
def ingest(data: ImportData):
    if data.csv is None:
        rows = external(lambda: AKShare().fetch_rows(data.code), "获取失败，请检查基金代码、网络和 AKShare")
        return store.add_snapshot(data.code, "单位净值", "东方财富", rows)
    try:
        rows = parse_csv(data.csv.encode())
    except TypeError as error:
        raise ValueError("请检查 CSV 是否缺少日期或净值") from error
    return store.add_snapshot(data.code, data.basis, "CSV · " + data.filename, rows)


def snapshot(key):
    item = store.snapshots().get(key)
    if not item:
        raise HTTPException(404, "找不到数据版本")
    return item


@app.post("/api/reports/{key}")
def save(key: str):
    return store.evidence(key, snapshot(key))[0]


@app.post("/api/retry/{job}")
def retry(job: int):
    for number, _, evidence, _ in store.reports():
        if number == job:
            return external(lambda: store.explain(job, evidence, llm), "指标已保存，请启动 Ollama 并安装 qwen3:4b 后重试")
    raise HTTPException(404, "报告不存在")


class Simulation(BaseModel):
    key: str
    start: date
    end: date
    capital: float = Field(gt=0)
    buy_fee_pct: float
    sell_fee_pct: float
    window: int = 20
    threshold: float = 0
    holdout: date | None = None


@app.post("/api/simulate")
def simulate(data: Simulation):
    item = snapshot(data.key)
    config = RunConfig(str(data.start), str(data.end), data.buy_fee_pct, data.sell_fee_pct, data.capital)
    if data.holdout:
        return store.evaluate(data.key, item, config, str(data.holdout))
    result = run_backtest(item["rows"], config, Strategy(data.window, data.threshold / 100))
    store.save_run(data.key, result)
    return result


@app.get("/api/history")
def history(code: str = ""):
    return dict(runs=store.runs(), validation=store.evaluations(), reports=store.reports(),
                legacy=store.history(), learning=LearningStore(store.path).history(code) if code else [])


@app.post("/api/replay/{number}")
def replay(number: int):
    for run, _, key, result in store.runs():
        if run == number:
            return run_backtest(snapshot(key)["rows"], RunConfig(**result["config"]),
                                Strategy(**result["strategy"])) == result
    raise HTTPException(404, "回测不存在")


class Panel(BaseModel):
    csv: str
    weights: dict[str, float]
    limits: dict[str, float]
    group: int = Field(default=0, ge=0)
    boundary: date | None = None


@app.post("/api/quality")
def quality(data: Panel):
    rows = read_panel(data.csv.encode())
    if set(data.weights) != set(BASE) or set(data.limits) != {"cost", "drawdown"}:
        raise ValueError("请检查评分参数")
    groups = sorted({(r["date"], r["peer"]) for r in rows}, reverse=True)
    if data.group >= len(groups):
        raise ValueError("同类组不存在")
    selected = [r for r in rows if (r["date"], r["peer"]) == groups[data.group]]
    return dict(groups=groups, scores=score_group(selected, data.weights, data.limits),
                experiment=compare_factors(rows, data.boundary, data.weights, data.limits)
                if data.boundary else None)


@app.get("/api/status")
def status():
    try:
        return {"model": llm.status()}
    except Exception:
        return {"model": False}


class Question(BaseModel):
    question: str = Field(min_length=1)
    evidence: dict | None = None


@app.post("/api/chat")
def chat(data: Question):
    evidence = data.evidence
    if evidence and "trend" in evidence and "buy_hold" in evidence:
        evidence = backtest_evidence(evidence)
    return external(lambda: store.ask_for_explanation(
        {"问题": data.question, "依据": evidence}, llm) if evidence else
        llm.chat([{"role": "user", "content": data.question}]), "无法连接本地 Qwen，请检查 Ollama 和模型安装状态")


dist = ROOT / "frontend/dist"
if dist.exists():
    app.mount("/", StaticFiles(directory=dist, html=True))
