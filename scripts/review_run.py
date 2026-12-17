"""新轮次登记与只读计数。复用修复包的 Markdown 解析规则。"""
from __future__ import annotations

import argparse
import math
import os
import platform
import re
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from build_repair_pack import MIME, check, fields, load_run, need, read, rows, slug

ROOT = Path(__file__).resolve().parents[1]
STATES = ("PASS", "FAIL", "BLOCKED", "NOT TESTED", "N/A")
SOURCES = ("常规", "专项", "现场", "回归")


def deadlines(epoch, minutes):
    check(math.isfinite(minutes) and minutes > 0, "时限必须为正数")
    start = datetime.fromtimestamp(epoch, timezone.utc)
    end = start + timedelta(minutes=minutes)
    stop = end - timedelta(minutes=min(5, minutes / 3))
    return [d.astimezone() for d in (start, stop, end)]


def sample_of(task):
    raw = fields(task).get("样本编号与范围", "")
    return re.split(r"\s*/\s*|[，,。]", raw)[0].strip()


def create(args):
    prompt = read(ROOT / "prompts", "ReviewPrompt.md")
    match = re.search(r"Prompt 版本 (V[\w.-]+)", prompt)
    check(match, "主规范缺少 Prompt 版本")
    version = match[1]
    game, build = args.game.strip(), args.build.strip()
    first = load_run(args.baseline.resolve()) if args.baseline else None
    mode = "专项回归" if first else "完整提审"
    minutes = args.minutes if args.minutes is not None else (15 if first else 30)
    start, stop, end = deadlines(args.start, minutes)
    timing = f"{minutes:g} 分钟（{'用户指定' if args.minutes is not None else '默认'}）"
    for label, moment in zip(("开始", "停止实测", "交付截止"), (start, stop, end)):
        timing += f" · {label} {moment.isoformat(timespec='seconds')}"
    archive = ROOT / "validation"
    if first:
        check(first.mode == "完整提审" and game == first.game, "须指定同名游戏的完整首轮")
        sample = need(sample_of(read(first.root, "TestTask.md")), "首轮样本编号")
        check(not args.sample or args.sample == sample, "回归样本编号与首轮不符")
    else:
        # Only inspect registration metadata. Never open prior bug lists during a blind run.
        known = {sample_of(read(p.parent, p.name)).casefold()
                 for p in archive.glob("*/*/*/TestTask.md") if not p.is_symlink()}
        sample = args.sample or str(uuid.uuid4())
        while not args.sample and sample.casefold() in known:
            sample = str(uuid.uuid4())
        check(sample.casefold() not in known, "已有同编号样本，请核对登记")
    for value in (game, build, sample):
        check(value and not re.search(r"[\r\n|{}]| / ", value), "元数据含表格分隔符、空值或换行")
    check(not re.search(r"[/，,。]", sample), "样本编号含分隔符")
    machine = slug(platform.node().split(".")[0] or "unknown")
    number = start.strftime("%Y%m%d-%H%M%S")
    run = archive / version / slug(game) / f"{number}-{machine}"
    check(run.resolve().is_relative_to(archive.resolve()), "登记目录超出 validation")
    values = {
        "游戏名": game, "Prompt版本": version, "匿名编号": sample, "运行编号": number,
        "机器标识": machine, "规范文件": "prompts/ReviewPrompt.md", "YYYY-MM-DD": str(start.date()),
        "完整提审 或 专项回归": mode, "完整探索、专项回归或盲测": mode,
        "开始时间、总时限及来源、最晚停止实测时刻、交付截止时刻": timing,
        "版本或构建号及来源": build + "（用户提供）", "版本或未知": build, "构建版本或未知": build,
        "仅回归填写已定位的首轮运行目录": os.path.relpath(first.root, run) if first else "不适用",
        "与首轮报告相同的运行编号": first.number if first else "不适用",
        "与首轮报告相同的构建号": first.build if first else "不适用",
    }
    files = {}
    for path in (ROOT / "templates").glob("*.md"):
        content = read(path.parent, path.name)
        if path.name == "TestReport.md":
            content = content.replace("validation/{{Prompt版本}}/{{游戏名}}/{{运行编号}}-{{机器标识}}/",
                                      run.relative_to(ROOT).as_posix() + "/")
            if not first:
                content = re.sub(r"(?ms)^专项回归保留下表.*?(?=^## 覆盖与缺陷统计)", "", content)
        if path.name == "BugList.md" and not first:
            content = content.partition("## 历史缺陷回归")[0].rstrip() + "\n"
        content = re.sub(r"\{\{(.*?)\}\}", lambda m: values.get(m[1].split("，")[0], m[0]), content)
        files[path.name] = content.replace("](../prompts/", "](../../../../prompts/")
    check(len(files) == 7, "请核对七份模板")
    run.mkdir(parents=True, exist_ok=False)
    (run / "Evidence").mkdir()
    for name, content in files.items():
        (run / name).write_text(content, encoding="utf-8")
    print(run.relative_to(ROOT), mode, sample, timing, sep="\n")


def table_rows(text, header, width):
    """A broken Markdown row must not silently reduce the denominator."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    indexes = [i for i, line in enumerate(lines)
               if re.match(r"^\|\s*" + re.escape(header) + r"\s*\|", line)]
    check(len(indexes) == 1, f"请核对 {header} 表头")
    start = indexes[0]
    check(start + 1 < len(lines), f"{header} 缺少分隔行")
    for i, line in enumerate(lines[start:], start):
        if i > start + 1 and "|" not in line:
            continue
        row = next(rows(line), [])
        check(len(row) == width, f"{header} 表须为 {width} 列，请核对首尾竖线和转义")
        if i == start + 1:
            check(all(re.fullmatch(":?-+:?", item) for item in row), f"{header} 表缺少分隔行")
        elif i > start + 1:
            yield row


def counts(label, statuses):
    totals = Counter(statuses.values())
    print(label, " · ".join(f"{key} {totals[key]}" for key in STATES), "合计", len(statuses))
    for key in ("FAIL", "BLOCKED", "NOT TESTED"):
        codes = [code for code, status in statuses.items() if status == key]
        if codes:
            print(label, key, "、".join(codes))


def summary(run):
    mode = fields(read(run, "TestTask.md")).get("测试类型")
    check(mode in ("完整提审", "专项回归"), "请核对测试类型")
    cases, team, history = {}, {}, set()
    origins, executed = Counter(), Counter()
    text = read(run, "TestCases.md")
    for row in table_rows(text, "TC 编号", 9):
        code = row[0]
        check(re.fullmatch(r"TC-\d+", code), f"请核对用例编号 {code}")
        check(code not in cases, f"重复用例 {code}")
        check(row[1] in SOURCES and row[7] in STATES, f"{code} 来源或状态错误")
        for value in row[2:]:
            need(value, code)
        cases[code] = row[7]
        origins[row[1]] += 1
        if row[7] in ("PASS", "FAIL"):
            executed[row[1]] += 1
        history.update(re.findall(r"(?<![A-Za-z0-9])H\d+", row[2]))
    check(cases, "请登记实际用例或入口受阻情况")
    expected = {r[0]: r[1] for r in rows(read(ROOT / "templates", "ReviewChecklist.md"))
                if re.fullmatch(r"T\d+", r[0])}
    for row in rows(read(run, "ReviewChecklist.md")):
        code = row[0]
        if not re.match(r"T\d", code):
            continue
        check(len(row) == 5 and expected.get(code) == row[1] and code not in team, f"核实必检行 {code}")
        status = row[2]
        check(status in STATES, f"{code} 状态错误")
        if status in ("PASS", "FAIL", "BLOCKED"):
            need(row[3], code + " 实测结果及证据或停点")
        if status in ("BLOCKED", "NOT TESTED", "N/A"):
            need(row[4], code + " 缺口或不适用依据")
        team[code] = status
    if mode == "完整提审":
        check(len(expected) == 15, "请核对必检模板")
        check(team.keys() == expected.keys(), f"缺必检行 {sorted(expected.keys() - team.keys())}")
    valid_h = {f"H{i:02}" for i in range(1, 14)}
    check(history <= valid_h, f"未知历史编号 {sorted(history - valid_h)}")
    counts("TC", cases)
    done = sum(s in ("PASS", "FAIL") for s in cases.values())
    total = sum(s != "N/A" for s in cases.values())
    print("执行率", f"{done}/{total}（{done/total:.2%}）" if total else "不适用")
    print("来源（有判定/登记）", " · ".join(f"{key} {executed[key]}/{origins[key]}" for key in SOURCES))
    if mode == "完整提审" and not executed["现场"]:
        print("现场探索无可判定结果，请核实风险组合或说明未验原因")
    counts("T", team)
    print("未引用 H，按本轮范围确认适用性，引用不代表通过", sorted(valid_h - history))
    evidence = run / "Evidence"
    check(evidence.is_dir(), "缺少 Evidence 目录")
    print("归档截图", sum(p.is_file() and not p.is_symlink() and p.suffix.lower() in MIME
                      for p in evidence.rglob("*")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    new = commands.add_parser("start", help="登记新轮次")
    new.add_argument("--start", type=int, required=True, help="三项齐备时读取的 Unix 秒")
    new.add_argument("--game", required=True)
    new.add_argument("--build", required=True)
    new.add_argument("--minutes", type=float)
    new.add_argument("--baseline", type=Path, help="仅专项回归，填写已确定的首轮目录")
    new.add_argument("--sample")
    commands.add_parser("summary", help="只读计数").add_argument("run", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "start":
            create(args)
        else:
            summary(args.run)
    except (OSError, ValueError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
