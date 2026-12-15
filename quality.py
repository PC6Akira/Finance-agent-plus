"""Point-in-time peer scoring and forward-return experiments."""
import csv
import io
import math
from collections import defaultdict
from datetime import date
from statistics import mean

FACTORS = {
    "cost": False,
    "tracking_error": False,
    "drawdown": False,
    "scale": True,
    "scale_growth": True,
}
BASE = ("cost", "tracking_error", "drawdown", "scale")


def read_panel(data):
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
    required = {"date", "available_on", "code", "peer", *BASE, "previous_scale"}
    if not required.issubset(reader.fieldnames or ()):
        raise ValueError("缺少字段 " + ", ".join(sorted(required - set(reader.fieldnames or ()))))
    rows, seen = [], set()
    for line, raw in enumerate(reader, 2):
        try:
            day = date.fromisoformat(raw["date"])
            available = date.fromisoformat(raw["available_on"])
            code, peer = raw["code"].strip(), raw["peer"].strip()
            if not code or not peer or available > day or (day, code) in seen:
                raise ValueError("代码或同类组为空、数据尚未披露，或日期与代码重复")
            row = dict(date=day, code=code, peer=peer)
            for key in (*BASE, "previous_scale"):
                value = float(raw[key])
                if not math.isfinite(value) or value < 0:
                    raise ValueError(f"{key} 必须是有限非负数")
                row[key] = value
            if row["scale"] <= 0 or row["previous_scale"] <= 0:
                raise ValueError("规模必须为正数")
            row["scale_growth"] = row["scale"] / row["previous_scale"] - 1
            if not math.isfinite(row["scale_growth"]):
                raise ValueError("规模增速超出计算范围")
            end = raw.get("outcome_end")
            ret = raw.get("forward_return")
            if end or ret:
                row["outcome_end"] = date.fromisoformat(end)
                row["forward_return"] = float(ret)
                if row["outcome_end"] <= day or not math.isfinite(row["forward_return"]) or row["forward_return"] < -1:
                    raise ValueError("未来收益或结束日期无效")
            seen.add((day, code))
            rows.append(row)
        except (ValueError, TypeError, AttributeError) as error:
            raise ValueError(f"CSV 第 {line} 行：{error}") from error
    if not rows:
        raise ValueError("CSV 没有数据")
    return rows


def percentiles(values, higher_is_better):
    ordered = sorted(values, key=values.get, reverse=higher_is_better)
    count = len(ordered)
    if count < 2:
        return dict.fromkeys(ordered)
    scores = {}
    start = 0
    while start < count:
        end = start + 1
        while end < count and values[ordered[end]] == values[ordered[start]]:
            end += 1
        score = 100 * (count - 1 - (start + end - 1) / 2) / (count - 1)
        scores.update(dict.fromkeys(ordered[start:end], score))
        start = end
    return scores


def score_group(rows, weights, limits):
    if not weights or any(key not in FACTORS or not math.isfinite(weight) or weight < 0
                          for key, weight in weights.items()) or not sum(weights.values()):
        raise ValueError("权重必须是非负数，且至少一个权重大于零")
    if len({(row["date"], row["peer"]) for row in rows}) > 1:
        raise ValueError("评分只接受同一天、同一可比组")
    components = {key: percentiles({row["code"]: row[key] for row in rows}, FACTORS[key])
                  for key in weights}
    result = []
    for row in rows:
        code = row["code"]
        failed = [key for key, maximum in limits.items() if row[key] > maximum]
        scores = {key: entries[code] for key, entries in components.items()}
        total = None
        if not failed and len(rows) >= 2:
            total = sum(scores[key] * weight / sum(weights.values())
                        for key, weight in weights.items())
        result.append(dict(code=code, peer_count=len(rows), eligible=not failed,
                           failed_limits=failed, raw={key: row[key] for key in FACTORS},
                           scores=scores, total=total))
    return sorted(result, key=lambda row: (row["total"] is None, -(row["total"] or 0), row["code"]))


def compare_factors(rows, holdout_start, weights, limits):
    """Compare predeclared variants, using paired outcome coverage."""
    groups = defaultdict(list)
    for row in rows:
        groups[row["date"], row["peer"]].append(row)

    variants = {
        "保留规模": weights,
        "替换为规模增速": {("scale_growth" if key == "scale" else key): value
                          for key, value in weights.items()},
        "移除规模": {key: value for key, value in weights.items() if key != "scale"},
    }
    results = {"开发期": [], "留出期": []}
    skipped = 0
    for (day, peer), group in sorted(groups.items()):
        outcomes = {row["code"]: row for row in group}
        picks = {name: score_group(group, variant, limits)[0] for name, variant in variants.items()}
        if any(pick["total"] is None for pick in picks.values()):
            skipped += 1
            continue
        selected = {name: outcomes[pick["code"]] for name, pick in picks.items()}
        ends = {row.get("outcome_end") for row in selected.values()}
        if None in ends or len(ends) != 1:
            skipped += 1
            continue
        end = next(iter(ends))
        if day < holdout_start <= end:
            skipped += 1
            continue
        period = "开发期" if day < holdout_start else "留出期"
        results[period].append(dict(date=day.isoformat(), peer=peer, end=end.isoformat(),
                                    picks={name: row["code"] for name, row in selected.items()},
                                    returns={name: row["forward_return"] for name, row in selected.items()}))
    if not all(results.values()):
        raise ValueError("开发期和留出期都需要可评分分组及完整、同结束日的未来收益")
    return dict(skipped_groups=skipped, periods={
        period: dict(groups=len(records),
                     mean_forward_return={name: mean(item["returns"][name] for item in records)
                                          for name in variants},
                     records=records)
        for period, records in results.items()})
