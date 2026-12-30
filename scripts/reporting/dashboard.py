"""Manual, local multi-game snapshot. Never open games, evidence, feedback or issue details."""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict
from datetime import datetime
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.parse import quote

from scripts.paths import REPORTS, ROOT
from scripts.scheduling.plans import schedule
from scripts.testing import review_tasks as tasks
from scripts.testing.records import LEVELS, STATES, check, clean, rows, slug

TEMPLATE = "dashboard.html"
OLD_MARKER = "<!-- fbgame-qa:dashboard-v1 -->"
MARKER = "<!-- fbgame-qa:dashboard-v2 -->"
DATA = "<!-- dashboard-data -->"
CASES = ("PASS", "FAIL", "BLOCKED", "NOT TESTED", "N/A")


def table(lines, headings):
    """One complete Markdown table with reconcilable integer counts or no metric."""
    data = [next(rows(line), []) for line in lines]
    indices = [i for i, row in enumerate(data) if tuple(row[:-1]) == headings]
    if len(indices) != 1:
        return None
    i = indices[0]
    if i + 2 >= len(data) or (i + 3 < len(data) and data[i + 3]):
        return None
    sep, values = data[i+1:i+3]
    if not (len(values) == len(sep) == len(headings) + 1
            and all(re.fullmatch(r":?-+:?", cell) for cell in sep)
            and all(re.fullmatch(r"[0-9]{1,8}", cell) for cell in values)):
        return None
    *counts, total = map(int, values)
    return dict(zip(headings, counts)) if sum(counts) == total else None


def metrics(run, task):
    info = tasks.header(run, "TestTask.md", {"本轮重点与限制"})
    limit = tasks.restriction(info)
    result = dict(limit=limit[0] if limit else None, verdict=None, duration=None,
                  cases=None, issues=None, regression=None)
    if task.mode == "专项回归":
        original = tasks.header(run, "TestTask.md", {"首轮运行编号", "原构建"})
        number, build = original.get("首轮运行编号", ""), original.get("原构建", "")
        if (re.fullmatch(r"[\w.-]+", number) and build and clean(build) == build
                and build.isprintable() and "{{" not in build):
            result["baseline"] = dict(number=number, build=build)
    if task.phase not in ("完成", "阶段性"):
        return result
    # Read only the report prefix. Stop before narrative results and human review.
    sections = {"": [], "研发修复包": [], "提审建议": [], "覆盖与缺陷统计": []}
    section = ""
    with (run / "TestReport.md").open(encoding="utf-8-sig") as stream:
        for line in stream:
            if line.startswith("## "):
                section = line[3:].strip()
                if section not in sections:
                    break
            else:
                sections[section].append(line)
    verdicts = [m[1] for line in sections["提审建议"]
                if (m := re.fullmatch(r"\*\*整包结论[：:]\s*(PASS|FAIL|INCONCLUSIVE)\*\*", line.strip()))]
    durations = re.findall(r"总用时\s*([0-9][0-9天小时分钟秒.：: ]{0,30})(?=\s*·|$)",
                           "".join(sections[""]), re.MULTILINE)
    result.update(verdict=verdicts[0] if len(verdicts) == 1 else None,
                  duration=durations[0].strip() if len(durations) == 1 else None,
                  cases=table(sections["覆盖与缺陷统计"], CASES),
                  issues=table(sections["覆盖与缺陷统计"], LEVELS))
    if task.mode == "专项回归":
        result["regression"] = table(sections["提审建议"], STATES)
    return result


def artifacts(archive, run, task):
    """Only link known ordinary files of this round, never arbitrary report URLs."""
    names = {"报告": "TestReport.md", "总览": "TestOverview.html"}
    if all(re.search(r"\w", value) for value in (task.game, task.build)):
        suffix = "_Regression" if task.mode == "专项回归" else ""
        stem = f"{slug(task.game)}{suffix}_Build-{slug(task.build)}_{task.day.replace('-', '')}"
        names.update({"修复包": stem + ".zip", "预览": stem + "/index.html"})
    links = {}
    for label, name in names.items():
        path = run / name
        if path.resolve() != path or not path.is_file() or not path.stat().st_size:
            continue
        rel = path.relative_to(archive).as_posix()
        if clean(rel) == rel and rel.isprintable() and "\\" not in rel:
            links[label] = "../" + quote(rel, safe="/")
    return links


def snapshot(root):
    root = Path(root).resolve()
    items, skipped, _ = tasks.scan(root, include_legacy=True)
    # A copied folder must not inflate the counts or win by directory enumeration order.
    keys = Counter((t.game, t.build, t.mode, t.number, t.version) for t, _ in items)
    records = []
    for task, run in items:
        if keys[task.game, task.build, task.mode, task.number, task.version] != 1:
            skipped += 1
            continue
        try:
            check(re.fullmatch(r"[\w.-]+", task.number), "运行编号异常")
            data = metrics(run, task)
            links = artifacts(root / "validation", run, task)
            check(tasks.registration(run) == task, "登记发生变化")
        except (OSError, ValueError, RuntimeError):
            skipped += 1
            continue
        records.append(dict(**asdict(task), **data, links=links))
    now = datetime.now().astimezone()
    return dict(generated=now.isoformat(timespec="seconds"), version="2.0",
                plan=schedule(root, records, now.date()),
                skipped=skipped, games=len({r["game"] for r in records}), rounds=records)


def publish(root, data):
    template = root / REPORTS.relative_to(ROOT) / TEMPLATE
    check(not template.is_symlink(), "看板模板不可为链接")
    source = template.read_text(encoding="utf-8")
    check(source.count(DATA) == 1 and MARKER in source[:128], "看板模板不完整")
    payload = json.dumps(data, ensure_ascii=False).replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    target = root / "validation/dashboard/index.html"
    folder = target.parent
    check(folder.resolve() == folder and not target.is_symlink(), "看板输出路径不能经过链接")
    folder.mkdir(parents=True, exist_ok=True)
    if target.exists():
        check(target.is_file(), "请核对看板输出位置")
        with target.open("rb") as f:
            prefix = f.read(128)
            check(any(mark.encode() in prefix for mark in (OLD_MARKER, MARKER)), "保留同名手工文件，请核对看板位置")
    with NamedTemporaryFile(dir=folder, delete=False) as tmp:
        path = Path(tmp.name)
    try:
        path.write_text(source.replace(DATA, payload), encoding="utf-8")
        os.replace(path, target)
    finally:
        path.unlink(missing_ok=True)
    return target


def dashboard(root, *, json_only=False):
    data = snapshot(root)
    if json_only:
        for record in data["rounds"]:
            record["files"] = list(record.pop("links"))
        print(json.dumps(data, ensure_ascii=False))
        return
    output = publish(root.resolve(), data)
    print(f"已纳入 {data['games']} 款游戏、{len(data['rounds'])} 轮，另有 {data['skipped']} 个目录待核对")
    print(f"任务排期 {len(data['plan']['items'])} 项，延期风险 "
          f"{sum('risk' in p['views'] for p in data['plan']['items'])} 项")
    print(output)
