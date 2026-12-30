"""独立定稿后对照 FB-Prebuild 和 QA 测试。只生成本地复核单与汇总。"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from scripts.paths import REPORTS, VALIDATION, ROOT
from scripts.prebuild import quality_reports as engineering
from scripts.reporting.quality_review import PENDING, assess, match, regressions, safe_label
from scripts.testing import review_tasks
from scripts.testing.records import check

FOLDER = VALIDATION / "quality"
DATA = "<!-- quality-data -->"
ERRORS = (ValueError, OSError, TypeError, KeyError, AttributeError, IndexError, RuntimeError)


def ratio(n, d):
    return {"n": n, "d": d, "value": n/d if d else None}


def summarize(pairs):
    first = [p for p in pairs if p["first"] == "是"]
    passed = sum(p["verdict"] == "PASS" and not any(f["level"] in ("P0", "P1") for f in p["findings"])
                 for p in first)
    findings = [f for p in pairs for f in p["findings"]]
    fixes = Counter(v for p in pairs for v in p["fixes"].values())
    topics = defaultdict(list)
    by_type = Counter(f["category"] for f in findings)
    for p in pairs:
        for f in p["findings"]:
            if f["category"] in (PENDING, "条件不同"):
                continue
            key = f["code"] or f["topic"]
            if key:
                topics[key].append((p["game"], f))
    ranking = []
    for key, items in topics.items():
        games = sorted({game for game, _ in items})
        misses = sum(f["category"] == "自检漏检" for _, f in items)
        topic, action = engineering.weekly.TOPICS.get(key, (key, items[0][1]["action"]))
        ranking.append(dict(key=key, topic=topic, action=action, count=len(items), games=games, missed=misses))
    ranking.sort(key=lambda t: (-len(t["games"]), -t["count"], t["key"]))
    return dict(pairs=len(pairs), games=len({p["game"] for p in pairs}),
                firstPass=ratio(passed, len(first)), pendingFirst=sum(p["first"] == PENDING for p in pairs),
                unlinked=sum(b["review"] == "待查玩家路径" for p in pairs for b in p["engineering"]),
                inconclusive=sum(p["verdict"] == "INCONCLUSIVE" for p in first),
                fixRate=ratio(fixes["有效"], fixes["有效"] + fixes["复现"]), pendingFixes=fixes[PENDING],
                regressions=ratio(sum(p["retests"] for p in pairs), len(pairs)),
                incompleteRetests=sum(p["incomplete"] for p in pairs),
                issues=len(findings), categories=dict(by_type),
                severeMisses=sum(f["category"] == "自检漏检" and f["level"] in ("P0", "P1") for f in findings),
                devNew=sum(p["devNew"] for p in pairs), ranking=ranking)


def select(entries, requested, monday):
    check(not any(p.is_symlink() for p in requested), "首轮目录不可为链接")
    targets = {p.resolve() for p in requested}
    pool = [(t, p) for t, p in entries if t.mode == "完整提审" and (not targets or p in targets)]
    check(not targets - {p for _, p in pool}, "请指定本机可核实的完整提审目录，不接受专项或链接")
    if monday:
        pool = [(t, p) for t, p in pool if monday <= date.fromisoformat(t.day) < monday + timedelta(days=7)]
    return pool


def build(paths, requested, monday):
    entries, skipped, _ = review_tasks.scan(ROOT, include_legacy=True)
    pool = select(entries, requested, monday)
    identities = Counter((t.game, t.build, t.number) for t, _ in entries if t.mode == "完整提审")
    gaps, eligible = Counter(), []
    if skipped:
        gaps["全库登记不全或不兼容"] = skipped
    for task, run in pool:
        if task.phase != "完成":
            gaps["首轮未完成"] += 1
            continue
        if (identities[task.game, task.build, task.number] != 1
                or not re.fullmatch(r"[\w.-]{1,64}", task.number)
                or not all(safe_label(x) and x not in ("未知", "-", "待定", "未取得") for x in (task.game, task.build))):
            gaps["身份重复或未核实"] += 1
            continue
        try:
            eligible.append(assess(task, run))
        except ERRORS as exc:
            reason = "人工对照未完整" if str(exc) == "人工对照未完整" else "定稿资料不符或不适用"
            gaps[reason] += 1
    allowed = {(info.game, info.build) for info, _, _ in eligible}
    reports, stats = engineering.collect(paths, allowed)
    folder = FOLDER / "reviews"
    check(folder.resolve() == folder, "复核单目录不能经过链接")
    if reports:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    rows = []
    for item in eligible:
        info = item[0]
        row = dict(game=info.game, build=info.build, number=info.number, day=info.date,
                   verdict=info.result, valid=len(item[1]))
        try:
            result = match(item, reports, folder)
            if result["status"] == "已配对":
                row["retests"], row["incomplete"] = regressions(info, entries)
            row.update(result)
        except ERRORS:
            row.update(status="复核单冲突或依据不完整", choices=[])
        rows.append(row)
    # Never reuse the same upload as two independent first packages.
    used = Counter(r["reportKey"] for r in rows if r["status"] == "已配对")
    same = Counter((r["game"], r["build"]) for r in rows if r["status"] == "已配对")
    pairs = []
    for row in rows:
        if row["status"] == "已配对":
            if used[row["reportKey"]] > 1 or same[row["game"], row["build"]] > 1:
                row["status"] = "同构建重复配对"
            else:
                pairs.append(row)
        if row["status"] != "已配对":
            gaps[row["status"]] += 1
    return dict(version=1, generated=datetime.now().astimezone().isoformat(timespec="seconds"),
                scope=monday.strftime("%G-W%V") if monday else "全部日期",
                selected=len(pool), eligible=len(eligible), reports=len(reports),
                inputs=dict(stats), gaps=dict(gaps), rows=rows, summary=summarize(pairs))


def publish(data):
    template = REPORTS / "quality.html"
    check(template.resolve() == template, "请核对模板路径")
    source = template.read_text("utf-8")
    check(source.count(DATA) == 1, "质量报告模板异常")
    raw = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    safe = raw.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    target = FOLDER / "reports"
    check(target.resolve() == target, "输出目录不可经过链接")
    target.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Each invocation is a complete pair; never fall back to or overwrite an older report.
    with TemporaryDirectory(dir=target) as tmp:
        stage = Path(tmp) / "quality"
        stage.mkdir()
        (stage / "index.html").write_text(source.replace(DATA, safe), encoding="utf-8")
        (stage / "Quality.json").write_text(raw + "\n", encoding="utf-8")
        output = target / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        stage.rename(output)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", type=Path, nargs="+", help="获授权的研发报告、目录或报告 ZIP")
    parser.add_argument("--run", type=Path, action="append", default=[], help="指定首轮目录，可多次传入")
    parser.add_argument("--week", help="按 QA 首轮登记周，YYYY-Www 或周内日期")
    args = parser.parse_args()
    try:
        monday = engineering.weekly.week_start(args.week) if args.week else None
        inbox = FOLDER / "inbox"
        paths = args.reports or ([inbox] if inbox.exists() else [])
        data = build(paths, args.run, monday)
        out = publish(data)
    except (ValueError, OSError, OverflowError, RuntimeError) as exc:
        parser.error(str(exc))
    s = data["summary"]
    print(f"首轮 {data['selected']} · 完整对照 {data['eligible']} · 同构建自检报告 {data['reports']} · 已配对 {s['pairs']}")
    if not s["pairs"]:
        print("没有已确认同包的样本，仅展示材料缺口和待复核任务，不能评估质量。")
    for counts in (data["gaps"], data["inputs"]):
        for reason, n in counts.items():
            print(reason, n)
    print("HTML", out / "index.html")
    print("JSON", out / "Quality.json")
    return 0
