"""按人工对照重算首轮质量。只读本地记录，不读历史统计或输出原始证据。"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from scripts.memory import review_memory as memory
from scripts.memory import review_strategy as strategy
from scripts.testing.records import check, fields, load_run, read
from scripts.reporting.review_feedback import REASONS, Assessment, evaluate, ratio
from scripts.paths import ROOT
from scripts.testing.cases import case_rows

VERSION = r"V[0-9]+\.[0-9]+\.[0-9]+(?:-rc\.[0-9]+)?"


def evaluation_context(info, result, entries):
    """Only allow controlled comparison labels, never free-form environment descriptions."""
    version = fields(info.report).get("Prompt、运行编号及日期", "").split(" / ")[0]
    check(re.fullmatch(VERSION, version) and
          f"\n本轮规范 {version} · " in read(info.root, "TestTask.md") and
          read(info.root, "PromptValidation.md").startswith(f"# {info.game} · ReviewPrompt {version} "),
          "请核对登记、报告和复盘的 Prompt 版本")
    group = result.meta.get("评估分组", "-")
    pair = result.meta.get("版本配对", "-")
    check(group == "-" or re.fullmatch(r"(桌面真实|移动真实|桌面模拟|移动模拟)-[0-9]{2,4}", group),
          "请核对评估分组")
    check(pair == "-" or (group != "-" and re.fullmatch(r"PAIR-[0-9]{3,6}", pair)),
          "版本配对须有评估分组和 PAIR-编号")
    check(all(item.code in entries for item in result.classes), "同类标记引用了未知经验编号")
    return version, group, pair


@dataclass
class Round:
    version: str
    group: str
    pair: str
    day: str
    game: str
    build: str
    limit: str
    result: Assessment
    usage: list
    blocked: int
    strategy: str
    priority_hits: Counter


def local_paths():
    base = ROOT / "validation"
    return sorted(p.parent for p in base.glob("V*/*/*/TestTask.md")
                  if not any(d.is_symlink() for d in (base, p.parent, p.parent.parent, p.parent.parent.parent)))


def strategy_gaps(label, rounds):
    token = strategy.parse(label)[2]
    registered = 0
    for path in local_paths():
        task = fields(read(path, "TestTask.md"))
        mark = task.get("探索策略", "")
        if token in mark and not mark.startswith("采用 "):
            registered += 1
    reviewed = sum(token in r.strategy and not r.strategy.startswith("采用 ") for r in rounds)
    if reviewed != registered:
        print(f"试用与对照共登记 {registered} 轮，完整对照 {reviewed} 轮，需核实其余记录")
    return reviewed != registered


def collect(paths, entries, automatic):
    skipped = Counter()
    rounds, seen = {}, set()
    for index, path in enumerate(paths, 1):
        try:
            task = fields(read(path, "TestTask.md"))
            if task.get("测试类型") == "专项回归":
                skipped["专项回归"] += 1
                continue
            check(task.get("测试类型") == "完整提审", "缺少首轮登记")
            scope = fields(read(path, "TestReport.md")).get("报告进度", "")
            check(re.match(r"^(完成|阶段性)(?:$|[，。；：、（\s·])", scope), "未知报告进度")
            if scope.startswith("阶段性"):
                skipped["未完成"] += 1
                continue
            info = load_run(path)
            text = read(path, "TestCases.md")
            key = memory.round_key(info, text, read(path, "PromptValidation.md"))
            if key in seen:
                if not automatic:
                    raise ValueError("样本与运行编号重复，请仅保留原轮目录")
                if key in rounds:
                    del rounds[key]
                    skipped["重复目录"] += 1
                skipped["重复目录"] += 1
                continue
            seen.add(key)
            result = evaluate(path)
            version, group, pair = evaluation_context(info, result, entries)
            progress = result.meta["对照进度"]
            if progress != "完整":
                skipped[progress] += 1
                continue
            cases = case_rows(text)
            records = memory.usage_records(key, info, entries, cases, result.findings)
            limit = task.get("测试计时", "").partition(" · ")[0]
            policy = task.get("探索策略", strategy.DEFAULT)
            strategy.parse(policy)
            rounds[key] = Round(version, group, pair, info.date, info.game, info.build, limit, result,
                                records, sum(row[7] == "BLOCKED" for row in cases.values()),
                                policy, strategy.priority_hits(result, cases))
        except (OSError, ValueError) as exc:
            if not automatic:
                raise ValueError(f"第 {index} 个输入未通过校验，{exc}") from exc
            skipped["旧格式或校验失败"] += 1
    return list(rounds.values()), skipped


def rate(n, d):
    return dict(n=n, d=d, value=n/d if d else None)


def summarize(items, history):
    totals, methods = Counter(), defaultdict(Counter)
    times = defaultdict(list)
    recurring = defaultdict(Counter)
    for item in items:
        result = item.result
        totals.update(result.tally)
        totals["受阻"] += item.blocked
        seconds = result.meta["首轮总秒数"]
        if seconds != "-":
            times[item.game].append(int(seconds))
            totals["秒"] += int(seconds)
            totals["计时"] += 1
        features = result.meta["同条件功能"]
        if features != "-":
            tested, total = map(int, features.split("/"))
            totals["覆盖"] += tested
            totals["功能"] += total
            totals["清单"] += 1
        for tag in result.classes:
            code, missed = tag.code, tag.missed
            totals["已分类"] += 1
            if (item.group, code) in history and history[item.group, code] < item.day:
                totals["再次出现"] += 1
                totals["重复漏测"] += missed
                recurring[code].update(total=1, missed=int(missed))
        for _, code, _, used, hits, false, _ in item.usage:
            methods[code].update(runs=1, cases=used, hits=hits, false=false, successes=int(hits > 0))
    found, count = totals["AI有效"], totals["有效"]
    rates = {
        "检出率": rate(found, count),
        "缺陷漏测率": rate(totals["仅QA"], count),
        "误报率": rate(totals["AI误报"], found + totals["AI误报"]),
        "P0/P1 检出率": rate(totals["命中严重"], totals["严重"]),
        "功能覆盖率": rate(totals["覆盖"], totals["功能"]),
        "功能漏测率": rate(totals["功能"] - totals["覆盖"], totals["功能"]),
        "研发复现率": rate(totals["研发是"], totals["研发是"] + totals["研发否"]),
        "同类重复漏测率": rate(totals["重复漏测"], totals["再次出现"]),
    }
    return dict(
        runs=len(items), games=len({r.game for r in items}), rates=rates,
        severe_misses=totals["严重"] - totals["命中严重"], ai_only=totals["仅AI"],
        blocked_cases=totals["受阻"], classified=totals["已分类"], feature_runs=totals["清单"],
        reasons={k: totals[k] for k in REASONS}, timed_runs=totals["计时"],
        mean_seconds=totals["秒"]/totals["计时"] if times else None,
        timed_games=len(times),
        mean_game_seconds=sum(sum(t)/len(t) for t in times.values())/len(times) if times else None,
        recurring={code: rate(m["missed"], m["total"]) for code, m in sorted(recurring.items())},
        strategies={code: dict(cases=m["cases"], hits=m["hits"], false_positives=m["false"],
                               hit_rate=rate(m["successes"], m["runs"])) for code, m in sorted(methods.items())},
    )


def comparable(a, b):
    return (a.game == b.game and a.build == b.build and a.build not in ("未知", "-") and
            a.limit == b.limit and re.fullmatch(r"默认不限时|[0-9]+(?:\.[0-9]+)? 分钟（用户指定）", a.limit) and
            all(a.result.tally[k] == b.result.tally[k] for k in ("有效", "严重")))


def comparisons(items, versions, history):
    candidates, matched, excluded = defaultdict(dict), defaultdict(list), Counter()
    for item in items:
        if item.version not in versions:
            continue
        if item.strategy != strategy.DEFAULT:
            excluded["另有策略登记"] += 1
            continue
        if item.pair == "-":
            excluded["未登记配对"] += 1
            continue
        pair = candidates[item.group, item.pair]
        check(item.version not in pair, "同一分组和配对编号下同一版本出现多轮，请核对")
        pair[item.version] = item
    for (group, _), pair in candidates.items():
        if len(pair) != 2:
            excluded["缺少另一版本"] += 1
            continue
        a, b = (pair[v] for v in versions)
        if not comparable(a, b):
            excluded["条件或问题基数不符"] += 2
            continue
        matched[group].append((a, b))
    groups = []
    for group, pairs in sorted(matched.items()):
        old, new = (summarize(side, history) for side in zip(*pairs))
        # The same eligible pairs must contribute to both sides of each comparison.
        deltas = {}
        for label in ("检出率", "缺陷漏测率", "误报率", "P0/P1 检出率"):
            x, y = (s["rates"][label]["value"] for s in (old, new))
            deltas[label] = None if x is None or y is None else round((y-x)*100, 2)
        times = [(int(a.result.meta["首轮总秒数"]), int(b.result.meta["首轮总秒数"])) for a, b in pairs
                 if "-" not in (a.result.meta["首轮总秒数"], b.result.meta["首轮总秒数"])]
        groups.append(dict(group=group, pairs=len(pairs), baseline=old, current=new, delta_pp=deltas,
                           timed_pairs=len(times),
                           mean_delta_seconds=sum(y-x for x, y in times)/len(times) if times else None))
    return dict(versions=versions, excluded_runs=excluded, groups=groups)


def report(items, skipped, versions):
    history, groups = {}, defaultdict(list)
    for i, item in enumerate(items, 1):
        # Unclassified rounds stay separate, even if they use the same Prompt.
        label = item.group if item.group != "-" else f"未分组 #{i}"
        groups[item.version, label, item.strategy].append(item)
        for tag in item.result.classes:
            code, missed = tag.code, tag.missed
            if missed and item.group != "-":
                key = item.group, code
                history[key] = min(item.day, history.get(key, item.day))
    output = dict(complete=len(items), excluded_runs=skipped, groups=[
        dict(version=v, group=g, strategy=s, **summarize(batch, history))
        for (v, g, s), batch in sorted(groups.items())])
    if versions:
        output["comparison"] = comparisons(items, versions, history)
    return output


def display(data):
    def counts(values):
        return " · ".join(f"{key} {v}" for key, v in values.items() if v) or "无"

    print(f"完整对照 {data['complete']} 轮 · 未计入", counts(data["excluded_runs"]))
    if not data["complete"]:
        print("暂无完整对照，无法评估")
    for row in data["groups"]:
        print(f"\n{row['version']} · {row['group']} · {row['strategy']} · {row['games']} 款 {row['runs']} 轮")
        for name, value in row["rates"].items():
            print(name, ratio(value["n"], value["d"]))
        print("严重漏报", row["severe_misses"], "· 仅 AI", row["ai_only"], "· 受阻 TC", row["blocked_cases"])
        print("漏报主因", counts(row["reasons"]))
        duration = "未知" if not row["timed_runs"] else f"{row['mean_seconds']:.1f} 秒"
        game_duration = "未知" if not row["timed_games"] else f"{row['mean_game_seconds']:.1f} 秒"
        print(f"每款游戏平均用时 {game_duration}（{row['timed_games']} 款）")
        print(f"每轮平均用时 {duration}（{row['timed_runs']} 轮） · 功能清单 {row['feature_runs']} 轮"
              f" · 已标同类 {row['classified']} 项")
        for code, value in row["recurring"].items():
            print(code, "同类重复漏测率", ratio(value["n"], value["d"]))
        for code, method in row["strategies"].items():
            r = method["hit_rate"]
            print(code, "命中轮次占比", ratio(r["n"], r["d"]), f"· 实测 {method['cases']} TC"
                  f" · 关联有效 {method['hits']} · 误报 {method['false_positives']}")
    if "comparison" in data:
        comp = data["comparison"]
        print("\n配对观察", " → ".join(comp["versions"]), "· 未配对轮次", counts(comp["excluded_runs"]))
        if not comp["groups"]:
            print("没有合格配对，无法比较")
        for row in comp["groups"]:
            print(row["group"], row["pairs"], "对")
            if row["timed_pairs"]:
                print(f"配对平均用时变化 {row['mean_delta_seconds']:+.1f} 秒（{row['timed_pairs']} 对）")
            else:
                print("无双方计时完整的配对")
            for name, delta in row["delta_pp"].items():
                a, b = (s["rates"][name] for s in (row["baseline"], row["current"]))
                diff = "不适用" if delta is None else f"{delta:+.2f} 个百分点"
                print(name, ratio(a["n"], a["d"]), "→", ratio(b["n"], b["d"]), diff)
    print("仅反映所选样本。策略命中不可相加，数据不自动调整测试规则或放行结论。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="*", type=Path, help="已独立定稿的首轮目录")
    parser.add_argument("--all", action="store_true", help="检查本机 validation 下的各版本运行")
    parser.add_argument("--compare", nargs=2, metavar=("旧版", "新版"), help="仅对已确认的同条件配对计算差值")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        check(bool(args.runs) != args.all, "请指定运行目录或单独使用 --all")
        check(not args.compare or (len(set(args.compare)) == 2 and
              all(re.fullmatch(VERSION, v) for v in args.compare)), "请提供两个不同的规范版本号")
        if args.all:
            paths = local_paths()
        else:
            paths = list(dict.fromkeys(p.resolve() for p in args.runs))
        items, skipped = collect(paths, memory.catalog(), args.all)
        data = report(items, skipped, args.compare)
        if args.json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
        else:
            display(data)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
