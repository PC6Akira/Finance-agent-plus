import React, { useState, useEffect } from "react";
import { createRoot } from "react-dom/client";
import {
  ComposedChart,
  Area,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  CartesianGrid,
  Line,
} from "recharts";
import {
  ChartNoAxesCombined,
  PanelsTopLeft,
  Scale,
  FlaskConical,
  History,
  MessagesSquare,
  Settings2,
  Plus,
  X,
  Download,
  Sparkles,
  Menu,
  ArrowRight,
  BookMarked,
  Layers3,
  Activity,
} from "lucide-react";
import "./style.css";
const nav = [
  "基金研究",
  "同类评分",
  "策略回测",
  "策略验证",
  "历史记录",
  "模型对话",
  "系统状态",
];
const icons = [
  PanelsTopLeft,
  Scale,
  ChartNoAxesCombined,
  FlaskConical,
  History,
  MessagesSquare,
  Settings2,
];
const money = (n) => n.toLocaleString("zh-CN", { maximumFractionDigits: 2 });
const pct = (n) => (n > 0 ? "+" : "") + n.toFixed(2) + "%";
const change = (rows) => 100 * (rows.at(-1)[1] / rows[0][1] - 1);
const color = (n) => (n >= 0 ? "up" : "down");
const name = (f) =>
  f.source.startsWith("模拟")
    ? f.source.slice(5)
    : f.source.startsWith("CSV")
      ? f.source.slice(6)
      : "基金 " + f.code;
async function api(path, body) {
  const r = await fetch(
    "/api/" + path,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
  );
  if (!r.ok) {
    const err = await r.json().catch(() => ({}));
    throw Error(
      typeof err.detail === "string"
        ? err.detail
        : err.detail?.[0]?.msg || "请求失败，请检查输入和服务状态",
    );
  }
  return r.json();
}
function Table({ headers, rows }) {
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            {headers.map((h) => (
              <th key={h}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              {r.map((v, j) => (
                <td key={j}>{v ?? "—"}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {!rows.length && <p>暂无记录</p>}
    </div>
  );
}
function Spark({ rows }) {
  const values = rows.slice(-35).map((r) => r[1]),
    low = Math.min(...values),
    span = Math.max(...values) - low || 1;
  return (
    <svg
      className={color(values.at(-1) - values.at(-2))}
      width="64"
      height="28"
      viewBox="0 0 64 28"
    >
      <polyline
        points={values
          .map((v, i) =>
            [(i * 62) / (values.length - 1) + 1, 25 - ((v - low) / span) * 22].join(","),
          )
          .join(" ")}
        stroke="currentColor"
        fill="none"
        strokeWidth="1.6"
        strokeLinejoin="round"
      />
    </svg>
  );
}
function Plot({ data, compare = false }) {
  return (
    <div className="plot">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart
          data={data}
          margin={{ top: 10, right: 16, left: 0, bottom: 0 }}
        >
          <defs>
            <linearGradient id="shade" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#36aa84" stopOpacity=".24" />
              <stop offset="100%" stopColor="#36aa84" stopOpacity=".015" />
            </linearGradient>
          </defs>
          <CartesianGrid
            vertical={false}
            stroke="#e4eae8"
            strokeDasharray="4 4"
          />
          <XAxis
            dataKey="date"
            tickFormatter={(d) => d.slice(2).replaceAll("-", "/")}
            minTickGap={36}
            tickMargin={11}
            axisLine={false}
            tickLine={false}
            height={35}
          />
          <YAxis
            domain={["auto", "auto"]}
            tickFormatter={(v) => (compare ? money(v) : v.toFixed(4))}
            axisLine={false}
            tickLine={false}
            width={64}
            tickMargin={10}
          />
          <Tooltip
            formatter={(v) => (compare ? money(v) : v.toFixed(4))}
            contentStyle={{ borderRadius: 10, border: "1px solid #dde4e2" }}
          />
          <Area
            dataKey="value"
            name={compare ? "趋势策略" : "净值"}
            stroke="#098264"
            fill="url(#shade)"
            strokeWidth={2.5}
            isAnimationActive={false}
          />
          {compare && (
            <Line
              dataKey="hold"
              name="买入持有"
              dot={false}
              stroke="#b09054"
              isAnimationActive={false}
            />
          )}
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}
function Details({ data, title = "查看完整记录" }) {
  return (
    <details>
      <summary>{title}</summary>
      <pre>{JSON.stringify(data, null, 2)}</pre>
    </details>
  );
}
function Ask({ evidence, initial = "", run }) {
  const [q, setQ] = useState(initial),
    [answer, setAnswer] = useState("");
  return (
    <div className="ask">
      <textarea
        placeholder="输入你的问题…"
        value={q}
        onChange={(e) => setQ(e.target.value)}
      />
      <button
        disabled={!q.trim()}
        onClick={() =>
          run(async () =>
            setAnswer(await api("chat", { question: q, evidence })),
          )
        }
      >
        <Sparkles />
        发送给 Qwen
      </button>
      {answer && <p className="response">{answer}</p>}
    </div>
  );
}
function Research({ f, funds, choose, go, run }) {
  const [range, setRange] = useState(2),
    [report, setReport] = useState("");
  const all = f.rows,
    last = all.at(-1),
    cut = new Date(last[0]);
  cut.setUTCMonth(cut.getUTCMonth() - [1, 3, 6, 12, 0][range]);
  const rows =
    range === 4
      ? all
      : all.filter((r) => r[0] >= cut.toISOString().slice(0, 10));
  let peak = 0,
    dd = 0;
  for (const [, v] of rows) {
    peak = Math.max(v, peak);
    dd = Math.max(dd, 1 - v / peak);
  }
  const delta = change(rows),
    day = change(all.slice(-2));
  const periods = ["1个月", "3个月", "6个月", "1年", "全部"];
  const save = (explain) =>
    run(async () => {
      const id = await api("reports/" + f.id, {});
      setReport("研究指标已保存至历史记录");
      if (explain) setReport(await api("retry/" + id, {}));
    });
  return (
    <>
      <div className="fundline">
        <div>
          <h2>
            {name(f)} <small>{f.code}</small>
          </h2>
          <span>
            {f.basis}　·　截至 {last[0]}　
            {f.source.startsWith("模拟") ? " · 模拟数据" : ""}
          </span>
        </div>
        <div className="actions">
          <button className="secondary" onClick={() => save(false)}>
            <BookMarked />
            保存研究
          </button>
          <button onClick={() => save(true)}>
            <Sparkles />
            AI 解读
          </button>
        </div>
      </div>
      {report && <article className="response">{report}</article>}
      <div className="layout">
        <article className="chart">
          <div className="stats">
            {[
              ["最新净值", last[1].toFixed(4), ""],
              ["日涨跌幅", pct(day), color(day)],
              ["区间涨跌幅", pct(delta), color(delta)],
              ["区间最大回撤", (dd * 100).toFixed(2) + "%", ""],
            ].map(([label, val, cls]) => (
              <div key={label}>
                <span>{label}</span>
                <strong className={cls}>{val}</strong>
              </div>
            ))}
          </div>
          <div className="bar">
            <h3>净值走势</h3>
            <div className="seg">
              {periods.map((p, i) => (
                <button
                  key={p}
                  className={i === range ? "on" : ""}
                  onClick={() => setRange(i)}
                >
                  {p}
                </button>
              ))}
            </div>
          </div>
          {rows.length > 1 ? (
            <Plot data={rows.map(([date, value]) => ({ date, value }))} />
          ) : (
            <p>该区间只有一条净值，请扩大时间范围</p>
          )}
          <div className="foot">
            <span>
              {rows[0][0]} 至 {last[0]} · {rows.length} 条净值
            </span>
            <button className="link" onClick={() => go(2)}>
              策略回测 <ArrowRight />
            </button>
          </div>
        </article>
        <article className="watch">
          <h3>
            基金列表 <small>{funds.length}</small>
          </h3>
          {funds.map((item) => {
            const n = change(item.rows.slice(-2));
            return (
              <button
                key={item.id}
                className={item.id === f.id ? "active" : ""}
                onClick={() => choose(item.id)}
              >
                <div>
                  <b>{name(item)}</b>
                  <span>
                    {item.code} ·{" "}
                    {item.source.startsWith("模拟")
                      ? "模拟"
                      : item.id.slice(0, 6)}
                  </span>
                </div>
                <Spark rows={item.rows} />
                <b className={color(n)}>{pct(n)}</b>
              </button>
            );
          })}
        </article>
      </div>
      <article>
        <div className="bar">
          <h3>近期净值</h3>
          <a
            download={f.code + ".csv"}
            href={
              "data:text/csv;charset=utf-8," +
              encodeURIComponent(
                "date,nav\n" + all.map((r) => r.join(",")).join("\n"),
              )
            }
          >
            <Download />
            导出 CSV
          </a>
        </div>
        <Table
          headers={["净值日期", f.basis, "日涨跌额", "日涨跌幅"]}
          rows={all
            .slice(-10)
            .reverse()
            .map(([d, v], i) => {
              const prev = all.at(-i - 2)?.[1],
                n = prev ? 100 * (v / prev - 1) : 0;
              return [
                d,
                v.toFixed(4),
                prev ? (v - prev).toFixed(4) : null,
                prev ? <b className={color(n)}>{pct(n)}</b> : null,
              ];
            })}
        />
        <p>
          {f.source} · 版本 {f.id.slice(0, 10)}{" "}
          {f.basis === "单位净值" && " · 单位净值变化可能受分红影响"}
        </p>
      </article>
    </>
  );
}
function Field({ label, id, value, type = "number", ...opts }) {
  return (
    <label>
      {label}
      <input
        name={id}
        type={type}
        defaultValue={value}
        required
        step="any"
        {...opts}
      />
    </label>
  );
}
function Result({ result: r, run }) {
  if (r.final)
    return (
      <>
        <h3>最终评估 · {r.holdout.join(" 至 ")}</h3>
        <Table
          headers={["策略", "涨跌幅", "最大回撤", "成交次数", "费用"]}
          rows={Object.entries(r.final.metrics).map(([k, v]) => [
            k,
            pct(v.return_pct),
            pct(v.drawdown_pct),
            v.trade_count,
            money(v.fees),
          ])}
        />
        <Details data={r} title="滚动窗口与参数" />
        <Ask run={run} evidence={r} initial="解释各窗口的表现差异" />
      </>
    );
  return (
    <>
      <h3>趋势策略与买入持有</h3>
      <Plot
        compare
        data={r.trend.curve.map((p, i) => ({
          date: p.date,
          value: p.equity,
          hold: r.buy_hold.curve[i].equity,
        }))}
      />
      {["trend", "buy_hold"].map((k, i) => {
        const s = r[k].summary;
        return (
          <details key={k} open={!i}>
            <summary>
              {i ? "买入持有" : "趋势策略"}　{pct(s.return_pct)}　最大回撤{" "}
              {s.drawdown_pct.toFixed(2)}%　费用 {money(s.fees)}　
              {r[k].trades.length} 笔
            </summary>
            <Table
              headers={[
                "信号日",
                "成交日",
                "操作",
                "净值",
                "金额",
                "费用",
                "现金",
                "剩余份额",
              ]}
              rows={r[k].trades.map((t) => [
                t.signal_date,
                t.trade_date,
                t.side,
                t.nav,
                ...[t.gross, t.fee, t.cash, t.units].map(money),
              ])}
            />
          </details>
        );
      })}
      <p>{r.assumptions}</p>
      <Details data={{ ...r.config, ...r.strategy }} title="回测设置" />
      <Ask evidence={r} run={run} initial="为什么与买入持有的收益不同？" />
    </>
  );
}
function Simulation({ f, validation, run }) {
  const [result, set] = useState(null),
    rows = f.rows;
  function submit(e) {
    e.preventDefault();
    const body = Object.fromEntries(new FormData(e.target));
    set(null);
    run(async () => set(await api("simulate", { ...body, key: f.id })));
  }
  return (
    <>
      <article>
        <h3>
          {name(f)} · {f.basis}
        </h3>
        <form onSubmit={submit}>
          <div className="fields">
            <Field label="开始日期" type="date" id="start" value={rows[0][0]} />
            <Field
              label="结束日期"
              type="date"
              id="end"
              value={rows.at(-1)[0]}
            />
            <Field label="初始资金" id="capital" min=".01" value={10000} />
            <Field
              label="申购费率 (%)"
              id="buy_fee_pct"
              min="0"
              max="99.99"
              value=".5"
            />
            <Field
              label="赎回费率 (%)"
              id="sell_fee_pct"
              min="0"
              max="99.99"
              value=".5"
            />
            {validation ? (
              <Field
                label="最终评估开始日期"
                type="date"
                id="holdout"
                value={
                  rows[
                    Math.min(
                      rows.length - 1,
                      Math.max(180, Math.floor(rows.length * 0.8)),
                    )
                  ][0]
                }
              />
            ) : (
              <>
                <Field
                  label="趋势窗口"
                  id="window"
                  min="5"
                  max="60"
                  step="1"
                  value={20}
                />
                <Field
                  label="趋势阈值 (%)"
                  id="threshold"
                  min="-10"
                  max="10"
                  value={0}
                />
              </>
            )}
          </div>
          <p>
            {validation
              ? "正式评估会记录留出期，同一基金后续评估需向前推进。"
              : "采用下一条记录的净值模拟成交，赎回资金当日可用。"}
          </p>
          <button>
            运行{validation ? "验证" : "回测"} <ArrowRight />
          </button>
        </form>
      </article>
      {result && (
        <article>
          <Result result={result} run={run} />
        </article>
      )}
    </>
  );
}
function Quality({ run }) {
  const [panel, set] = useState(null),
    [group, select] = useState(0),
    [csv, load] = useState(""),
    [boundary, date] = useState("");
  const labels = {
    cost: "持有成本",
    tracking_error: "跟踪误差",
    drawdown: "最大回撤",
    scale: "基金规模",
  };
  const [weights, edit] = useState({
    cost: 25,
    tracking_error: 25,
    drawdown: 25,
    scale: 25,
  });
  const [limits, limit] = useState({ drawdown: 25, cost: 3 });
  const params = {
    weights,
    limits: { drawdown: limits.drawdown / 100, cost: limits.cost / 100 },
    csv,
    group,
  };
  function calc(data) {
    run(async () => {
      const result = await api("quality", data);
      set(result);
      select(data.group);
      if (!boundary) date(result.groups[0][0]);
    });
  }
  function open(text) {
    load(text);
    select(0);
    set(null);
    date("");
    calc({ ...params, csv: text, group: 0 });
  }
  return (
    <>
      <article>
        <div className="bar">
          <h3>同类基金截面</h3>
          <a href="/peers.csv" download>
            下载 CSV 模板
          </a>
        </div>
        <div className="actions">
          <input
            type="file"
            accept=".csv"
            onChange={async (e) => {
              const file = e.target.files[0];
              if (file) open(await file.text());
            }}
          />
          <button
            className="secondary"
            onClick={() =>
              run(async () => open(await (await fetch("/peers.csv")).text()))
            }
          >
            试用模拟数据
          </button>
        </div>
        <div className="fields">
          {[weights, limits].map((obj, i) =>
            Object.entries(obj).map(([k, v]) => (
              <label key={k + i}>
                {labels[k]}
                {i ? "上限 (%)" : "权重"}
                <input
                  type="number"
                  min="0"
                  max="100"
                  value={v}
                  onChange={(e) => {
                    (i ? limit : edit)({ ...obj, [k]: Number(e.target.value) });
                    set(null);
                  }}
                />
              </label>
            )),
          )}
        </div>
        <button disabled={!csv} onClick={() => calc(params)}>
          计算评分
        </button>
      </article>
      {panel && (
        <article>
          <select
            value={group}
            onChange={(e) => calc({ ...params, group: +e.target.value })}
          >
            {panel.groups.map((g, i) => (
              <option key={i} value={i}>
                {g.join(" · ")}
              </option>
            ))}
          </select>
          <p>同组 {panel.scores.length} 只 · 各项显示原值 / 百分位</p>
          <Table
            headers={["代码", "综合分", ...Object.values(labels), "风险检查"]}
            rows={panel.scores.map((r) => [
              r.code,
              r.total?.toFixed(2) ?? (r.eligible ? "样本不足" : "排除"),
              ...Object.keys(labels).map(
                (k) =>
                  (k === "scale"
                    ? r.raw[k]
                    : (r.raw[k] * 100).toFixed(3) + "%") +
                  " / " +
                  (r.scores[k]?.toFixed(1) ?? "—"),
              ),
              r.eligible
                ? "通过"
                : r.failed_limits.map((k) => labels[k]).join("、"),
            ])}
          />
          <div className="actions">
            <label>
              留出期开始日期
              <input
                type="date"
                value={boundary}
                onChange={(e) => date(e.target.value)}
              />
            </label>
            <button
              disabled={!boundary}
              onClick={() => calc({ ...params, boundary })}
            >
              运行因子实验
            </button>
          </div>
          {panel.experiment && (
            <>
              <Table
                headers={["区间", "分组数", "保留规模", "改用增速", "移除规模"]}
                rows={Object.entries(panel.experiment.periods).map(([k, v]) => [
                  k,
                  v.groups,
                  ...Object.values(v.mean_forward_return).map((n) =>
                    pct(100 * n),
                  ),
                ])}
              />
              <Details data={panel.experiment} />
            </>
          )}
          <Ask
            run={run}
            evidence={{ scores: panel.scores.slice(0, 10), weights, limits }}
            initial="解释评分，提出可检验的因子假设"
          />
        </article>
      )}
    </>
  );
}
function Records({ run }) {
  const [data, set] = useState(null),
    [tab, t] = useState(0),
    [code, c] = useState(""),
    [msg, m] = useState("");
  const reload = () =>
    run(async () => set(await api("history?code=" + encodeURIComponent(code))));
  useEffect(() => {
    reload();
  }, []);
  const list =
    data?.[["runs", "validation", "reports", "legacy", "learning"][tab]] || [];
  return (
    <article>
      <div className="seg">
        {["回测", "验证", "研究", "旧版研究", "旧版学习"].map((s, i) => (
          <button
            key={s}
            className={tab === i ? "on" : ""}
            onClick={() => {
              t(i);
              m("");
            }}
          >
            {s}
          </button>
        ))}
      </div>
      {tab === 4 && (
        <div className="actions">
          <input
            placeholder="基金标识"
            value={code}
            onChange={(e) => c(e.target.value)}
          />
          <button onClick={reload}>查询</button>
        </div>
      )}
      <p>{msg}</p>
      {!list.length && <p>暂无记录</p>}
      {list.map((item, i) => (
        <Record
          key={tab + "-" + i + "-" + item[0]}
          {...{ item, tab, run, reload, m }}
        />
      ))}
    </article>
  );
}
function Record({ item, tab, run, reload, m }) {
  const [open, toggle] = useState(false);
  const id = item[0],
    r = tab === 1 ? item[2] : item[3];
  return (
    <details
      onToggle={(e) => {
        if (e.target === e.currentTarget) toggle(e.currentTarget.open);
      }}
    >
      <summary>
        {tab === 4
          ? item.created
          : tab === 3
            ? id + " · " + item[1]
            : "#" +
              id +
              "　" +
              (tab === 0
                ? r.period.join(" 至 ")
                : tab === 1
                  ? r.holdout.join(" 至 ")
                  : item[2].code + " · " + item[1].slice(0, 10))}
      </summary>
      {open &&
        (tab <= 1 ? (
          <>
            {tab === 0 && (
              <button
                onClick={() =>
                  run(async () =>
                    m(
                      (await api("replay/" + id, {}))
                        ? "复跑结果一致"
                        : "复跑结果有差异",
                    ),
                  )
                }
              >
                按原设置复跑
              </button>
            )}
            <Result result={r} run={run} />
          </>
        ) : tab === 2 ? (
          <>
            <Details data={item[2]} />
            <p>{r}</p>
            <button
              onClick={() =>
                run(async () => {
                  await api("retry/" + id, {});
                  reload();
                })
              }
            >
              生成解读
            </button>
          </>
        ) : (
          <pre>{JSON.stringify(item, null, 2)}</pre>
        ))}
    </details>
  );
}
function App() {
  const [page, go] = useState(0),
    [funds, set] = useState([]),
    [key, choose] = useState(""),
    [modal, show] = useState(false),
    [menu, expand] = useState(false),
    [online, mode] = useState(false),
    [status, mark] = useState(null),
    [busy, wait] = useState(false),
    [error, warn] = useState("");
  const run = async (fn) => {
    warn("");
    wait(true);
    try {
      await fn();
    } catch (e) {
      warn(e.message);
    } finally {
      wait(false);
    }
  };
  async function refresh(selected) {
    let list = await api("funds");
    if (!list.length) {
      selected = (await api("examples", {}))[0];
      list = await api("funds");
    }
    list.sort(
      (a, b) =>
        Number(a.source.startsWith("模拟")) -
          Number(b.source.startsWith("模拟")) ||
        (a.source.startsWith("模拟") ? a.code.localeCompare(b.code) : 0),
    );
    set(list);
    choose(selected || list[0]?.id);
  }
  const check = () =>
    api("status")
      .then((s) => mark(s.model))
      .catch(() => mark(false));
  useEffect(() => {
    run(() => refresh());
    check();
  }, []);
  const f = funds.find((item) => item.id === key);
  function submit(e) {
    e.preventDefault();
    const form = new FormData(e.target);
    run(async () => {
      const file = form.get("file");
      const id = await api("import", {
        code: form.get("code"),
        ...(online
          ? {}
          : {
              basis: form.get("basis"),
              filename: file.name,
              csv: await file.text(),
            }),
      });
      await refresh(id);
      show(false);
      go(0);
    });
  }
  return (
    <>
      <aside className={menu ? "visible" : ""}>
        <div className="brand">
          <i>
            <Layers3 />
          </i>
          Fund Agent
        </div>
        <nav>
          {nav.map((label, i) => {
            const Icon = icons[i];
            return (
              <React.Fragment key={i}>
                {[0, 2, 4].includes(i) && (
                  <small>
                    {{ 0: "研究空间", 2: "策略实验", 4: "工作台" }[i]}
                  </small>
                )}
                <button
                  className={page === i ? "selected" : ""}
                  onClick={() => {
                    go(i);
                    warn("");
                    expand(false);
                  }}
                >
                  <Icon />
                  {label}
                </button>
              </React.Fragment>
            );
          })}
        </nav>
        <div className="local">
          <Activity />
          本地运行 <small>v0.6</small>
        </div>
      </aside>
      <main>
        <header>
          <div className="actions">
            <button className="mobile" onClick={() => expand(!menu)}>
              <Menu />
            </button>
            <h1>{nav[page]}</h1>
          </div>
          <div className="actions">
            {[2, 3].includes(page) && (
              <select value={key} onChange={(e) => choose(e.target.value)}>
                {funds.map((item) => (
                  <option key={item.id} value={item.id}>
                    {name(item)} · {item.id.slice(0, 6)}
                  </option>
                ))}
              </select>
            )}
            <button
              onClick={() => {
                show(true);
                warn("");
              }}
            >
              <Plus />
              导入数据
            </button>
          </div>
        </header>
        {busy && <div className="loading">正在处理…</div>}
        {error && (
          <div className="error" onClick={() => warn("")}>
            {error} ×
          </div>
        )}
        {page === 0 && f && (
          <Research key={key} {...{ f, funds, choose, go, run }} />
        )}
        {page === 1 && <Quality run={run} />}
        {[2, 3].includes(page) && f && (
          <Simulation
            key={key + page}
            f={f}
            validation={page === 3}
            run={run}
          />
        )}
        {page === 4 && <Records run={run} />}
        {page === 5 && (
          <article>
            <h3>本地 Qwen · qwen3:4b</h3>
            <Ask run={run} />
          </article>
        )}
        {page === 6 && (
          <article>
            <h3>服务状态</h3>
            <p>FastAPI · SQLite · {funds.length} 个数据版本</p>
            <p>
              Qwen 3 4B ·{" "}
              {status === null
                ? "检测中"
                : status
                  ? "已安装"
                  : "离线或尚未安装"}
            </p>
            <button onClick={() => run(check)}>重新检测</button>
          </article>
        )}
      </main>
      {modal && (
        <div className="overlay">
          <article role="dialog">
            <div className="bar">
              <h3>导入基金净值</h3>
              <button
                className="link"
                aria-label="关闭"
                onClick={() => {
                  show(false);
                  warn("");
                }}
              >
                <X />
              </button>
            </div>
            <div className="seg">
              {["本地 CSV", "联网获取"].map((x, i) => (
                <button
                  key={x}
                  className={online === !!i ? "on" : ""}
                  onClick={() => mode(!!i)}
                >
                  {x}
                </button>
              ))}
            </div>
            <form onSubmit={submit}>
              <Field
                label="六位基金代码"
                id="code"
                type="text"
                pattern="[0-9]{6}"
                placeholder="例如 000001"
              />
              {!online && (
                <>
                  <label>
                    净值口径
                    <select name="basis">
                      <option>单位净值</option>
                      <option>复权净值</option>
                    </select>
                  </label>
                  <label>
                    UTF-8 文件 · 两列 date,nav
                    <input name="file" type="file" accept=".csv" required />
                  </label>
                </>
              )}
              <button disabled={busy}>确认导入</button>
            </form>
          </article>
        </div>
      )}
    </>
  );
}
createRoot(document.getElementById("root")).render(<App />);
