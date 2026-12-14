"""Versioned NAV snapshots and deterministic, offline simulations."""
import hashlib
import json
import math
import re
import sqlite3
from bisect import bisect_left, bisect_right
from dataclasses import asdict, dataclass
from datetime import date
from itertools import product

from .core import Store, metrics, now
from .learning import Strategy

ENGINE = "0.3"
ASSUMPTION = (
    "按下一条净值记录模拟成交，赎回资金当日可用。费用按交易金额固定比例计算。"
    "未模拟实际披露时间、申赎限制、分红现金流或到账延迟。"
)
DEFAULT_FEE_PCT = 0.5


class Workbench(Store):
    def __init__(self, path):
        super().__init__(path)
        with sqlite3.connect(self.path) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS nav_snapshots (
                    id TEXT PRIMARY KEY, code TEXT NOT NULL, created TEXT NOT NULL,
                    payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS simulations (
                    id INTEGER PRIMARY KEY, created TEXT NOT NULL,
                    snapshot_id TEXT NOT NULL, result TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS report_jobs (
                    id INTEGER PRIMARY KEY, snapshot_id TEXT NOT NULL,
                    created TEXT NOT NULL, evidence TEXT NOT NULL, report TEXT
                );
                CREATE TABLE IF NOT EXISTS strategy_evaluations (
                    id INTEGER PRIMARY KEY, code TEXT NOT NULL, snapshot_id TEXT NOT NULL,
                    holdout_start TEXT NOT NULL, holdout_end TEXT NOT NULL,
                    result TEXT NOT NULL
                );
            """)

    def add_snapshot(self, code, basis, source, rows):
        if not re.fullmatch(r"[0-9]{6}", code):
            raise ValueError("请输入六位基金代码")
        if basis not in ("单位净值", "复权净值"):
            raise ValueError("请选择净值口径")
        normalized = sorted((date.fromisoformat(d).isoformat(), float(v)) for d, v in rows)
        if len(normalized) < 2 or any(not math.isfinite(v) or v <= 0 for _, v in normalized):
            raise ValueError("至少需要两条有限正数净值")
        if len({d for d, _ in normalized}) != len(normalized):
            raise ValueError("净值日期重复")
        payload = dict(code=code, basis=basis, source=source, rows=normalized)
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT OR IGNORE INTO nav_snapshots VALUES (?, ?, ?, ?)",
                       (digest, code, now(), json.dumps(payload, ensure_ascii=False)))
        return digest

    def snapshots(self):
        with sqlite3.connect(self.path) as db:
            return {key: json.loads(payload) | {"created": created}
                    for key, created, payload in db.execute(
                        "SELECT id, created, payload FROM nav_snapshots ORDER BY created DESC")}

    def evidence(self, snapshot_id, snapshot):
        evidence = {key: snapshot[key] for key in ("code", "source", "basis", "created")}
        evidence.update(snapshot_id=snapshot_id, metrics=metrics(snapshot["rows"]))
        with sqlite3.connect(self.path) as db:
            cursor = db.execute(
                "INSERT INTO report_jobs(snapshot_id, created, evidence) VALUES (?, ?, ?)",
                (snapshot_id, now(), json.dumps(evidence, ensure_ascii=False)))
            return cursor.lastrowid, evidence

    def reports(self):
        with sqlite3.connect(self.path) as db:
            return [(key, created, json.loads(evidence), report)
                    for key, created, evidence, report in db.execute(
                        "SELECT id, created, evidence, report FROM report_jobs ORDER BY id DESC")]

    def ask_for_explanation(self, evidence, llm):
        return llm.chat([
            {"role": "system", "content": "用中文解释给定指标和口径。只使用提供的数据，不提供买卖指令。"},
            {"role": "user", "content": json.dumps(evidence, ensure_ascii=False)},
        ])
    def explain(self, key, evidence, llm):
        report = self.ask_for_explanation(evidence, llm)
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE report_jobs SET report=? WHERE id=?", (report, key))
        return report

    def save_run(self, snapshot_id, result):
        with sqlite3.connect(self.path) as db:
            return db.execute(
                "INSERT INTO simulations(created,snapshot_id,result) VALUES(?,?,?)",
                (now(), snapshot_id, json.dumps(result, ensure_ascii=False))).lastrowid

    def runs(self):
        with sqlite3.connect(self.path) as db:
            return [(key, created, snapshot_id, json.loads(result))
                    for key, created, snapshot_id, result in db.execute(
                        "SELECT id,created,snapshot_id,result FROM simulations ORDER BY id DESC")]

    def evaluate(self, snapshot_id, snapshot, config, holdout_start):
        rows = snapshot["rows"]
        left, right = bounds(rows, config.start, config.end)
        split = bisect_left([row[0] for row in rows], holdout_start)
        if not left + 120 <= split <= right - 20:
            raise ValueError("最终评估前至少需要 120 条区间记录，最终评估至少需要 20 条")
        first, last = rows[split][0], rows[right - 1][0]
        with sqlite3.connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute(
                """SELECT snapshot_id,result FROM strategy_evaluations
                   WHERE code=? AND holdout_start<=? AND holdout_end>=?""",
                (snapshot["code"], last, first)).fetchall()
            for old_snapshot, raw in previous:
                result = json.loads(raw)
                if old_snapshot == snapshot_id and result["config"] == asdict(config) and result["holdout"] == [first, last]:
                    return result
            if previous:
                raise ValueError("最终评估区间与该基金已使用的区间重叠，请选择新的评估期")
            latest = db.execute(
                "SELECT MAX(holdout_end) FROM strategy_evaluations WHERE code=?",
                (snapshot["code"],)).fetchone()[0]
            if latest and first <= latest:
                raise ValueError(f"最终评估必须向前推进，请选择 {latest} 之后的日期")
            result = rolling_evaluation(rows, left, split, right, config)
            db.execute(
                """INSERT INTO strategy_evaluations
                   (code,snapshot_id,holdout_start,holdout_end,result) VALUES (?,?,?,?,?)""",
                (snapshot["code"], snapshot_id, first, last, json.dumps(result, ensure_ascii=False)))
            return result

    def evaluations(self):
        with sqlite3.connect(self.path) as db:
            return [(key, snapshot, json.loads(result)) for key, snapshot, result in db.execute(
                "SELECT id,snapshot_id,result FROM strategy_evaluations ORDER BY id DESC")]


@dataclass(frozen=True)
class RunConfig:
    start: str
    end: str
    buy_fee_pct: float = DEFAULT_FEE_PCT
    sell_fee_pct: float = DEFAULT_FEE_PCT
    capital: float = 10000.0

    def __post_init__(self):
        if date.fromisoformat(self.start) > date.fromisoformat(self.end):
            raise ValueError("开始日期晚于结束日期")
        for fee in (self.buy_fee_pct, self.sell_fee_pct):
            if not math.isfinite(fee) or not 0 <= fee < 100:
                raise ValueError("费率必须在 0%（含）到 100%（不含）之间")
        if not math.isfinite(self.capital) or self.capital <= 0:
            raise ValueError("初始资金必须为有限正数")


def bounds(rows, start, end):
    dates = [row[0] for row in rows]
    left, right = bisect_left(dates, start), bisect_right(dates, end)
    if right - left < 2:
        raise ValueError("区间内至少需要两条净值")
    return left, right


def simulate(rows, left, right, config, strategy=None, *, details=True):
    """strategy=None is buy-and-hold, with the same next-record entry convention."""
    cash, units = config.capital, 0.0
    buy_rate, sell_rate = config.buy_fee_pct / 100, config.sell_fee_pct / 100
    peak, drawdown, total_fees, count = cash, 0.0, 0.0, 0
    trades, curve = [], []
    previous_target = False

    for index in range(left, right):
        day, nav = rows[index]
        if previous_target != bool(units):
            buying = previous_target
            gross = cash if buying else units * nav
            fee = gross * (buy_rate if buying else sell_rate)
            cash, units = (0.0, (gross - fee) / nav) if buying else (gross - fee, 0.0)
            total_fees += fee
            count += 1
            if details:
                trades.append(dict(signal_date=rows[index - 1][0], trade_date=day,
                                   side="申购" if buying else "赎回", nav=nav,
                                   gross=gross, fee=fee, cash=cash, units=units))
        equity = cash + units * nav
        peak = max(peak, equity)
        drawdown = max(drawdown, 1 - equity / peak)
        if details:
            curve.append(dict(date=day, equity=equity, cash=cash))
        if strategy is None:
            previous_target = True
        else:
            window = strategy.window
            previous_target = index >= window and nav / rows[index - window][1] - 1 > strategy.threshold

    summary = dict(return_pct=100 * (equity / config.capital - 1),
                   drawdown_pct=100 * drawdown, trade_count=count, fees=total_fees,
                   closing_cash=cash, closing_units=units, closing_equity=equity)
    return dict(summary=summary, trades=trades, curve=curve)


def run_backtest(rows, config, strategy):
    left, right = bounds(rows, config.start, config.end)
    return dict(engine=ENGINE, config=asdict(config), strategy=asdict(strategy),
                period=[rows[left][0], rows[right - 1][0]], assumptions=ASSUMPTION,
                trend=simulate(rows, left, right, config, strategy),
                buy_hold=simulate(rows, left, right, config))


GRID = tuple(Strategy(window, threshold)
             for window, threshold in product((5, 10, 20, 40, 60), (-0.02, 0, 0.02)))


def rolling_evaluation(rows, left, split, right, config):
    def summary(start, end, strategy):
        return simulate(rows, start, end, config, strategy, details=False)["summary"]

    def score(result):
        return result["return_pct"] - result["drawdown_pct"]

    def select(start, end):
        return max(GRID, key=lambda candidate: score(summary(start, end, candidate)))

    def compare(start, end, candidate):
        return dict(period=[rows[start][0], rows[end - 1][0]], candidate=asdict(candidate),
                    metrics={name: summary(start, end, strategy) for name, strategy in
                             (("默认趋势", Strategy()), ("候选趋势", candidate), ("买入持有", None))})

    # Reserve history before the shared scoring start for the longest candidate.
    left = max(left, max(candidate.window for candidate in GRID))
    if split - left < 120:
        raise ValueError("最长窗口需要 60 条预热记录，预热后还需至少 120 条训练和验证记录")
    step = (split - left) // 6
    folds = []
    for fold in range(3):
        begin = left + fold * step
        validation = begin + 3 * step
        candidate = select(begin, validation)
        result = compare(validation, validation + step, candidate)
        result["可成交信号观察数"] = step - 1
        result["training"] = [rows[begin][0], rows[validation - 1][0]]
        folds.append(result)
    final_strategy = select(left, split)
    return dict(engine="0.4", config=asdict(config), assumptions=ASSUMPTION,
                cash_benchmark_return_pct=0,
                selection_rule="训练区间按收益率减最大回撤排序",
                holdout=[rows[split][0], rows[right - 1][0]], folds=folds,
                final_training=[rows[left][0], rows[split - 1][0]],
                final=compare(split, right, final_strategy))

def backtest_evidence(result):
    trend = result["trend"]["summary"]
    hold = result["buy_hold"]["summary"]
    periods = []
    in_cash = False
    for row in result["trend"]["curve"]:
        if row["cash"] > 0:
            if not in_cash:
                periods.append([row["date"], row["date"]])
            periods[-1][1] = row["date"]
        in_cash = row["cash"] > 0
    return dict(period=result["period"], parameters=result["strategy"], config=result["config"],
                assumptions=result["assumptions"], trend=trend, buy_hold=hold,
                return_gap_percentage_points=trend["return_pct"] - hold["return_pct"],
                fee_difference=trend["fees"] - hold["fees"],
                cash_period_count=len(periods), latest_cash_periods=periods[-8:],
                latest_trades=result["trend"]["trades"][-5:])
