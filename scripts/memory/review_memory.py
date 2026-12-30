"""Versioned player scenarios and a local, post-review usage ledger. No browser access."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import unicodedata
from collections import defaultdict
from contextlib import closing, contextmanager
from pathlib import Path

from scripts.testing.records import check, clean, load_run, need, read, rows

from scripts.paths import REFERENCES, ROOT
DB = ROOT / "validation/.experience/usage.sqlite3"
CODE = re.compile(r"EXP-[0-9]{3,}")
TAG = re.compile(r"(?<![a-zA-Z0-9-])EXP-[0-9]{3,}(?![a-zA-Z0-9-])")
BUG = re.compile(r"(?<![a-zA-Z0-9-])BUG-[0-9]+(?![a-zA-Z0-9-])")
STATES = ("启用", "候选", "停用")


def normalized(text):
    return unicodedata.normalize("NFKC", text).casefold().strip()


def catalog():
    """Join only curated index entries to exact rows. Never crawl past game reports."""
    entries = json.loads(read(REFERENCES, "experience_index.json"))
    check(isinstance(entries, list) and entries, "经验索引应为非空列表")
    directory = REFERENCES / "exploration"
    check(directory.is_dir() and not directory.is_symlink(), "请核对通用场景目录")
    methods = {}
    for file in sorted(directory.glob("*.md")):
        if file.name == "README.md":
            continue
        text = read(directory, file.name)
        category = text.splitlines()[0].removeprefix("# ").strip() if text else ""
        table = list(rows(text))
        check(category and len(table) >= 3, "通用场景文件缺标题或方法")
        for row in table[2:]:
            check(len(row) == 3 and all(row), f"{file.name} 场景须为三列")
            trigger, action, expected = row
            key = (file.stem, trigger)
            check(key not in methods, f"{file.name} 触发条件重复")
            for field in (category, trigger, action, expected):
                check(clean(plain(field)) == plain(field) and not re.search(r"https?://|file:|/Users/|/home/", field, re.I),
                      f"{file.name} 场景含地址或敏感内容，请先脱敏")
            methods[key] = dict(category=category, action=action, expected=expected,
                                source=f"references/exploration/{file.name}")
    result = {}
    for item in entries:
        check(isinstance(item, dict) and set(item) == {"id", "guide", "trigger", "signals", "status"},
              "经验索引字段不完整")
        check(all(isinstance(item[k], str) for k in ("id", "guide", "trigger", "status")), "经验字段类型错误")
        code = item["id"]
        check(CODE.fullmatch(code) and len(code) <= 12 and code not in result
              and code == f"EXP-{int(code[4:]):03d}" and code != "EXP-000", "经验编号无效或重复")
        check(item["status"] in STATES, f"{code} 状态错误")
        signals = item["signals"]
        check(isinstance(signals, list) and signals and
              all(isinstance(s, str) and re.fullmatch(r"[\w%\- ]{2,32}", s) and s == s.strip()
                  for s in signals) and len({normalized(s) for s in signals}) == len(signals),
              f"{code} 检索词无效或重复")
        method = methods.pop((item["guide"], item["trigger"]), None)
        check(method, f"{code} 来源重复或已变更，请核对原表首列")
        result[code] = {**item, **method}
    check(not methods, f"有 {len(methods)} 条通用场景未登记经验编号")
    return result


def matches(term, text):
    # Match SDK/check IDs as tokens, not substrings such as T14 in T140.
    if term.isascii():
        return bool(re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", text))
    return term in text


def ranked(entries, sources, limit, preferred=None):
    """Use one best matching context per method. Never echo the input text."""
    best = {}
    for label, text, priority, used in sources:
        text = normalized(text)
        for code, item in entries.items():
            if item["status"] != "启用" or code in used:
                continue
            hits = [s for s in item["signals"] if matches(normalized(s), text)]
            if matches(normalized(code), text):
                hits.append(code)
            if not hits:
                continue
            score = (priority, code in hits, code == preferred, max(len(s) for s in hits), len(hits))
            if code not in best or score > best[code][0]:
                best[code] = score, dict(item, matched=hits, context=label)
    ordered = sorted(best, key=lambda k: (tuple(-n for n in best[k][0]), int(k[4:])))
    return [best[k][1] for k in ordered[:limit]]


def plain(text):
    return re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)


def display(items):
    if not items:
        print("未匹配到启用的通用经验，继续按实测信号和必检清单探索")
        return
    print("通用经验提示 · 不代表缺陷或已覆盖。账号保护、授权、原范围和必检判据优先")
    for item in items:
        print(" ".join(filter(None, (item["id"], item["context"], item["category"]))), "·", item["trigger"],
              "· 命中", "、".join(item["matched"]))
        print("  对照", plain(item["action"]))
        print("  核验", plain(item["expected"]), "·", item["source"])


def suggest(sources):
    if not sources:
        return
    try:
        display(ranked(catalog(), sources, 5))
    except (ValueError, OSError):
        print("通用经验索引不可用，请核对 review_memory.py check 并按原场景手工查漏")


def round_key(info, case_text, validation):
    from scripts.testing.registration import sample_of

    run = info.root
    sample = need(sample_of(read(run, "TestTask.md")), "匿名样本编号")
    check(case_text.startswith(f"# {info.game} · 探索式测试用例\n") and
          f"\n运行编号 {info.number} · " in case_text.partition("\n|")[0],
          "用例与本轮游戏或运行编号不符")
    check(validation.startswith(f"# {info.game} · ReviewPrompt ") and
          f"游戏构建 {info.build} · 运行编号 {info.number} · " in validation.partition("\n## ")[0] and
          f"\n## 样本 {sample} · " in validation, "复核材料与本轮游戏、构建、运行或样本不符")
    return hashlib.sha256(json.dumps([sample.casefold(), info.number]).encode()).hexdigest()


def observations(run, entries):
    from scripts.testing.cases import case_rows
    from scripts.reporting.review_feedback import assess

    info = load_run(run)
    check(info.mode == "完整提审", "专项回归不纳入首轮经验统计")
    case_text = read(run, "TestCases.md")
    key = round_key(info, case_text, read(run, "PromptValidation.md"))
    _, findings = assess(run)
    return key, usage_records(key, info, entries, case_rows(case_text), findings)


def usage_records(key, info, entries, current, findings):
    reviewed = {bug for group, verdict in findings if verdict != "待核" for bug in group}
    cases, linked = defaultdict(set), defaultdict(set)
    check(current, "用例表为空，不能覆盖已登记的经验")
    for tc, row in current.items():
        refs, state = row[2], row[7]
        ids = set(TAG.findall(refs))
        check("EXP-" not in TAG.sub("", refs) and ids <= entries.keys(), f"{tc} 经验编号无效")
        if not ids or state not in ("PASS", "FAIL"):
            continue
        for cell in (row[6], row[8]):
            check(need(cell, tc) not in ("-", "—", "待补", "待取证"), f"{tc} 缺实测或证据")
        bugs = set(BUG.findall(refs + " " + row[8])) if state == "FAIL" else set()
        check(bugs <= info.issues.keys(), f"{tc} 引用了未登记的 BUG")
        for code in ids:
            cases[code].add(tc)
            linked[code].update(bugs)
    records = []
    for code, uses in cases.items():
        # One adjudicated issue can include several AI IDs and several reproductions.
        verdicts = [verdict for ids, verdict in findings if linked[code].intersection(ids)]
        records.append((key, code, info.date, len(uses), verdicts.count("有效"), verdicts.count("误报"),
                        len(linked[code] - reviewed)))
    return records


@contextmanager
def replace_usage(key, records):
    """Roll back the ledger if the caller cannot publish its review."""
    check(not any(p.is_symlink() for p in (DB.parent.parent, DB.parent, DB)), "经验库不可为符号链接")
    DB.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with closing(sqlite3.connect(DB)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS usage (
          sample TEXT, experience TEXT, day TEXT, cases INTEGER, confirmed INTEGER, false_positives INTEGER,
          pending INTEGER,
          PRIMARY KEY (sample, experience))""")
        db.execute("DELETE FROM usage WHERE sample=?", (key,))
        db.executemany("INSERT INTO usage VALUES (?,?,?,?,?,?,?)", records)
        yield


def sync(run, entries):
    key, records = observations(run, entries)
    with replace_usage(key, records):
        totals = [sum(r[i] for r in records) for i in range(3, 7)]
    print(f"本轮同步 {len(records)} 条经验，实测关联 {totals[0]} 次，"
          f"人工确认命中 {totals[1]}，误报 {totals[2]}，"
          f"待核编号 {totals[3]}。同一问题可关联多条经验")


def statistics(entries):
    if not DB.exists():
        return []
    check(not any(p.is_symlink() for p in (DB.parent.parent, DB.parent, DB)), "经验库不可为符号链接")
    with closing(sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)) as db:
        data = db.execute("""SELECT experience,count(*),sum(cases),sum(confirmed),
                          sum(false_positives),sum(pending),max(day) FROM usage GROUP BY experience ORDER BY experience""")
        result = []
        for code, runs, count, hits, false, pending, last in data:
            check(code in entries, "历史经验编号缺失，请恢复原编号并标为停用")
            result.append(dict(id=code, trigger=entries[code]["trigger"], status=entries[code]["status"],
                               runs=runs, cases=count, confirmed=hits, false_positives=false, pending=pending, last=last))
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("check", help="核对编号、状态、检索词和场景来源")
    search = commands.add_parser("search", help="只查通用方法，输入脱敏的玩法信号")
    search.add_argument("signal")
    search.add_argument("--limit", type=int, default=5)
    search.add_argument("--json", action="store_true")
    commands.add_parser("sync", help="复盘时幂等同步指定的首轮记录").add_argument("run", type=Path)
    commands.add_parser("stats", help="复盘时查本地经验统计").add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        entries = catalog()
        if args.action == "check":
            print(f"通用经验 {len(entries)} 条，{len({x['guide'] for x in entries.values()})} 类",
                  " · ".join(f"{s} {sum(x['status']==s for x in entries.values())}" for s in STATES))
        elif args.action == "sync":
            sync(args.run.resolve(), entries)
        elif args.action == "search":
            check(1 <= args.limit <= 100 and args.signal.strip(), "请输入信号，条数限 1–100")
            items = ranked(entries, [("", args.signal, 0, set())], args.limit)
            if args.json:
                print(json.dumps(items, ensure_ascii=False, indent=2))
            else:
                display(items)
        else:
            data = statistics(entries)
            if args.json:
                print(json.dumps(data, ensure_ascii=False, indent=2))
            elif not data:
                print("暂无已同步的实测经验")
            else:
                print("每条经验独立计数，不能相加作为缺陷总数。未获人工对照不计命中或误报")
                for r in data:
                    print(r["id"], r["status"], r["trigger"], f"实测 {r['runs']} 轮 {r['cases']} TC",
                          f"确认命中 {r['confirmed']} · 误报 {r['false_positives']} · 待核编号 {r['pending']}",
                          f"· 最近实测轮次 {r['last']}")
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
