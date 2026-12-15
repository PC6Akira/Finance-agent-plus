from datetime import date

import streamlit as st

from fund_agent.core import AKShare, Ollama, metrics
from fund_agent.learning import LearningStore, Strategy, parse_csv
from fund_agent.workbench import ASSUMPTION, DEFAULT_FEE_PCT, RunConfig, Workbench, run_backtest, backtest_evidence


st.set_page_config(page_title="Fund Agent", layout="wide")
st.title("Fund Agent · v0.5")
store = Workbench("data/agent.sqlite3")
llm = Ollama()
page = st.sidebar.radio("功能", ["基金研究", "同类评分", "回测", "策略验证", "历史记录", "模型对话", "系统状态"])


def choose_snapshot():
    snapshots = store.snapshots()
    if not snapshots:
        st.info("请先在「基金研究」导入净值。")
        st.stop()

    def label(key):
        item = snapshots[key]
        return f"{item['code']} · {item['basis']} · {item['source']} · {key[:10]}"

    key = st.selectbox("数据版本", list(snapshots), format_func=label)
    return key, snapshots[key]


def configuration(snapshot, validation):
    first, last = (date.fromisoformat(snapshot["rows"][i][0]) for i in (0, -1))
    start = st.date_input("开始日期", first, min_value=first, max_value=last)
    end = st.date_input("结束日期", last, min_value=first, max_value=last)
    buy = st.number_input("申购费率（%）", 0.0, 99.99, DEFAULT_FEE_PCT, 0.01)
    sell = st.number_input("赎回费率（%）", 0.0, 99.99, DEFAULT_FEE_PCT, 0.01)
    capital = st.number_input("初始资金", min_value=0.01, value=10000.0)
    if validation:
        rows = snapshot["rows"]
        default = date.fromisoformat(rows[max(0, len(rows) - max(20, len(rows) // 5))][0])
        extra = st.date_input("最终评估开始日期", default, min_value=first, max_value=last)
    else:
        window = st.number_input("趋势窗口（条净值）", 5, 60, 20)
        threshold = st.number_input("趋势阈值（%）", -10.0, 10.0, 0.0, 0.1)
        extra = (window, threshold)
    return lambda: RunConfig(start.isoformat(), end.isoformat(), buy, sell, capital), extra


def display_run(result):
    st.caption(f"实际区间 {' 至 '.join(result['period'])} · {result['assumptions']}")
    for key, label in (("trend", "趋势策略"), ("buy_hold", "买入持有")):
        st.subheader(label)
        st.dataframe([result[key]["summary"]], hide_index=True)
        st.line_chart(result[key]["curve"], x="date", y="equity")
        st.dataframe(result[key]["trades"], hide_index=True)


if page == "基金研究":
    code = st.text_input("六位基金代码", max_chars=6).strip()
    upload = st.file_uploader("导入 UTF-8 CSV（date,nav）", type=["csv"])
    basis = st.radio("CSV 净值口径", ["单位净值", "复权净值"], horizontal=True)
    st.caption("CSV 的基金代码与净值口径由导入者确认。")
    import_csv = st.button("保存 CSV")
    fetch = st.button("联网获取单位净值")
    if import_csv or fetch:
        try:
            if import_csv:
                if upload is None:
                    raise ValueError("请选择 CSV")
                key = store.add_snapshot(code, basis, f"CSV / {upload.name}", parse_csv(upload.getvalue()))
            else:
                key = store.add_snapshot(code, "单位净值", "AKShare / 东方财富", AKShare().fetch_rows(code))
            st.success(f"已保存数据版本 {key[:10]}")
        except Exception as error:
            st.error(str(error))

    key, snapshot = choose_snapshot()
    st.json(metrics(snapshot["rows"]))
    if snapshot["basis"] == "单位净值":
        st.caption("单位净值变化可能受分红影响。")
    if st.button("保存研究指标"):
        store.evidence(key, snapshot)
        st.success("研究指标已保存")
    if st.button("保存指标并生成 Qwen 解读"):
        job, evidence = store.evidence(key, snapshot)
        try:
            st.markdown(store.explain(job, evidence, llm))
        except Exception as error:
            st.error(f"解读失败，已保存研究指标。{error}")

elif page == "同类评分":
    from fund_agent.quality import BASE, compare_factors, read_panel, score_group

    upload = st.file_uploader("导入同类基金截面 CSV", type=["csv"])
    if upload is not None:
        try:
            rows = read_panel(upload.getvalue())
            weights = {key: st.number_input(f"{label}权重", 0.0, 100.0, 25.0)
                       for key, label in zip(BASE, ("成本", "跟踪误差", "最大回撤", "规模"))}
            limits = {"drawdown": st.number_input("最大回撤上限（%）", 0.0, 100.0, 25.0) / 100,
                      "cost": st.number_input("持有成本上限（%）", 0.0, 100.0, 3.0) / 100}
            groups = sorted({(row["date"], row["peer"]) for row in rows}, reverse=True)
            selected = st.selectbox("选择评分快照", groups, format_func=lambda item: f"{item[0]} · {item[1]}")
            scores = score_group([row for row in rows if (row["date"], row["peer"]) == selected],
                                 weights, limits)
            st.json(scores)
            if st.button("让 Qwen 解读评分并提出可检验假设"):
                try:
                    st.markdown(store.ask_for_explanation(
                        {"任务": "解释给定评分，再提出一项可检验的因子假设及所需数据",
                         "评分": scores[:10], "权重": weights, "风险上限": limits}, llm))
                except Exception as error:
                    st.error(str(error))
            dates = sorted({row["date"] for row in rows})
            boundary = st.date_input("留出期开始日期", dates[len(dates) // 2])
            st.caption("使用同一组权重与风险上限，对比保留规模、改用规模增速和移除规模。")
            if st.button("运行因子对照实验"):
                st.json(compare_factors(rows, boundary, weights, limits))
        except (ValueError, UnicodeError) as error:
            st.error(str(error))

elif page in ("回测", "策略验证"):
    key, snapshot = choose_snapshot()
    validation = page == "策略验证"
    st.caption(ASSUMPTION)
    if snapshot["basis"] == "单位净值":
        st.warning("单位净值可能受分红影响。模拟结果采用所选净值口径。")
    if validation:
        st.caption("每个训练窗口由 Python 搜索固定参数网格，按收益率减最大回撤选择，再在后续窗口评估。")
    with st.form(f"configuration-{page}-{key}"):
        make_config, extra = configuration(snapshot, validation)
        submitted = st.form_submit_button("运行策略验证" if validation else "运行回测")
    if submitted:
        try:
            config = make_config()
            if validation:
                st.json(store.evaluate(key, snapshot, config, extra.isoformat()))
            else:
                window, threshold = extra
                result = run_backtest(snapshot["rows"], config, Strategy(window, threshold / 100))
                run_id = store.save_run(key, result)
                st.success(f"已保存回测 #{run_id}")
                display_run(result)
        except (ValueError, ArithmeticError) as error:
            st.error(str(error))

elif page == "历史记录":
    tab = st.radio("记录类型", ["回测", "策略验证", "研究", "v0.2 策略学习"], horizontal=True)
    if tab == "回测":
        runs = {item[0]: item for item in store.runs()}
        if runs:
            run = st.selectbox("回测编号", list(runs))
            _, created, key, result = runs[run]
            st.write(f"{created} · 数据版本 {key}")
            st.json({"config": result["config"], "strategy": result["strategy"], "engine": result["engine"]})
            display_run(result)
            evidence = backtest_evidence(result)
            question = st.text_input("针对这次回测提问", "为什么与买入持有的收益不同？", key=f"question-{run}")
            if st.button("分析这次回测") and question.strip():
                try:
                    st.markdown(store.ask_for_explanation(
                        {"回测编号": run, "数据版本": key, "用户问题": question, "回测证据": evidence}, llm))
                except Exception as error:
                    st.error(str(error))
            with st.expander("查看分析依据"):
                st.json(evidence)
            if st.button("按原始设置复跑"):
                snapshot = store.snapshots()[key]
                replay = run_backtest(snapshot["rows"], RunConfig(**result["config"]), Strategy(**result["strategy"]))
                if replay == result:
                    st.success("复跑结果与原记录一致")
                else:
                    st.warning("复跑结果与原记录存在差异")
                    display_run(replay)
        else:
            st.info("暂无回测记录")
    elif tab == "策略验证":
        for run, key, result in store.evaluations():
            with st.expander(f"验证 #{run} · {key[:10]}"):
                st.json(result)
                if st.button("解读验证结果", key=f"explain-validation-{run}"):
                    try:
                        st.markdown(store.ask_for_explanation(result, llm))
                    except Exception as error:
                        st.error(str(error))
    elif tab == "研究":
        for job, created, evidence, report in store.reports():
            with st.expander(f"#{job} · {evidence['code']} · {created}"):
                st.json(evidence)
                if report:
                    st.markdown(report)
                if st.button("生成解读", key=f"retry-{job}"):
                    try:
                        st.markdown(store.explain(job, evidence, llm))
                    except Exception as error:
                        st.error(str(error))
        for created, code, evidence, report in store.history():
            with st.expander(f"旧版记录 · {created} · {code}"):
                st.code(evidence, language="json")
                st.markdown(report)
    else:
        code = st.text_input("旧版基金标识").strip()
        if code:
            for result in LearningStore(store.path).history(code):
                with st.expander(result["created"]):
                    st.json(result)
elif page == "系统状态":
    if st.button("检测 Ollama"):
        try:
            st.write("模型已安装" if llm.status() else "未找到 qwen3:4b")
        except Exception as error:
            st.error(str(error))
else:
    question = st.text_area("问题")
    if st.button("发送") and question.strip():
        try:
            st.markdown(llm.chat([{"role": "user", "content": question}]))
        except Exception as error:
            st.error(str(error))
