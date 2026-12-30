"""本机首轮经验排序试验。只调整一个已启用 EXP 的顺序，不写通用规范或游戏。"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import sys
import uuid
from collections import Counter, defaultdict
from contextlib import closing

from scripts.memory import review_memory as memory
from scripts.testing.records import check

DB = memory.ROOT / "validation/.strategy/policy.sqlite3"
DEFAULT = "默认"
LABEL = re.compile(r"(试用|对照|采用) (EXP-[0-9]{3,8}) ([a-f0-9]{12}) ([a-f0-9]{16})")


def parse(label):
    if label == DEFAULT:
        return DEFAULT, "", "", ""
    check(isinstance(label, str), "探索策略须为文本")
    match = LABEL.fullmatch(label)
    check(match, "探索策略登记格式异常")
    return match.groups()


def fingerprint(entries):
    prompt = memory.read(memory.ROOT / "prompts", "ReviewPrompt.md")
    data = json.dumps([entries, prompt], sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(data).hexdigest()[:16]


def preferred(label, entries):
    mode, code, _, digest = parse(label)
    if mode == DEFAULT:
        return None
    check(entries.get(code, {}).get("status") == "启用" and digest == fingerprint(entries),
          "策略来源已变化或经验已停用")
    return code if mode != "对照" else None


def validate_path():
    check(not any(p.is_symlink() for p in (DB.parent.parent, DB.parent, DB)), "策略库不可为符号链接")


def latest(db):
    row = db.execute("SELECT revision, label FROM policy ORDER BY revision DESC LIMIT 1").fetchone()
    return row or (0, DEFAULT)


def current():
    validate_path()
    if not DB.exists():
        return 0, DEFAULT
    with closing(sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)) as db:
        return latest(db)


def publish(previous, label):
    validate_path()
    DB.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(DB)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS policy(revision INTEGER PRIMARY KEY, label TEXT NOT NULL)")
        check(latest(db) == previous, "策略已变化，请重新核对")
        db.execute("INSERT INTO policy(label) VALUES (?)", (label,))
    print("已更新本机探索策略", label, "· 仅对新登记的完整首轮生效")
    if label.startswith("试用 "):
        print("普通首轮仍按默认排序。经授权的配对分别用 --trial 和 --control 登记")


def snapshot(arm):
    """Read only the approved policy, never the feedback, usage database or proposal sources."""
    try:
        _, label = current()
        if label != DEFAULT:
            preferred(label, memory.catalog())
    except (OSError, ValueError, sqlite3.Error):
        print("策略配置不可用，使用默认排序。请在复盘时核对本机策略库和通用索引", file=sys.stderr)
        label = DEFAULT
    if arm:
        check(label.startswith("试用 "), "仅本机试用期间可登记试用轮或对照轮")
        return label.replace("试用 ", arm + " ", 1)
    return label if label.startswith("采用 ") else DEFAULT


def proposals(result, usage, entries):
    """Do not promote an already used method, a false positive or an unconfirmed finding."""
    if result.meta["对照进度"] != "完整":
        return set()
    used = {row[1] for row in usage}
    return {item.code for item in result.classes if item.reason == "场景遗漏"
            and item.code not in used and entries[item.code]["status"] == "启用"}


def sources(rounds, entries):
    candidates = defaultdict(set)
    for r in rounds:
        if r.strategy == DEFAULT and r.pair == "-":
            for code in proposals(r.result, r.usage, entries):
                candidates[code].add(r.game)
    return candidates


def priority_hits(result, cases):
    """Join an explicit priority use to that same confirmed, classified finding."""
    linked = defaultdict(set)
    for row in cases.values():
        if row[7] != "FAIL":
            continue
        for code in memory.TAG.findall(row[2]):
            marker = f"【提前 {code}】"
            if marker in row[8]:
                evidence = memory.BUG.sub("", row[8].replace(marker, "")).strip(" 、，,。-—")
                check(evidence and evidence not in ("待补", "待取证"), "提前标记不能替代实测证据")
                linked[code].update(memory.BUG.findall(row[2] + " " + row[8]))
    return Counter(item.code for item in result.classes if item.bugs & linked[item.code])


def verify(rounds, label, origin_games):
    from scripts.reporting.review_evaluation import comparable

    _, code, token, digest = parse(label)
    pairs = defaultdict(dict)
    gaps = Counter()
    for r in rounds:
        mode, exp, trial, revision = parse(r.strategy)
        if trial != token:
            continue
        if (exp, revision) != (code, digest):
            gaps["同一试验的策略登记不一致"] += 1
            continue
        if mode == "采用":
            if (any(tag.missed and tag.code == code for tag in r.result.classes)
                    or any(row[1] == code and row[5] for row in r.usage)):
                gaps["采用后仍有同类漏测或关联误报"] += 1
            continue
        if r.pair == "-":
            gaps["未配对轮次"] += 1
            continue
        pair = pairs[r.version, r.group, r.pair]
        check(mode not in pair, "同一组配对有多份同侧记录，请核实编号")
        pair[mode] = r
    wins = defaultdict(set)
    for pair in pairs.values():
        if len(pair) != 2:
            gaps["缺另一侧"] += 1
            continue
        a, b = pair["对照"], pair["试用"]
        if not comparable(a, b) or b.game in origin_games:
            gaps["条件不符或使用了来源游戏"] += 1
            continue
        classes = [[x for x in r.result.classes if x.code == code] for r in (a, b)]
        if not classes[0] or len(classes[0]) != len(classes[1]):
            gaps["同类问题未对齐"] += 1
            continue
        before, after = (sum(x.missed for x in side) for side in classes)
        x, y = a.result.tally, b.result.tally
        seconds = [r.result.meta["首轮总秒数"] for r in (a, b)]
        duration = "计时不全" if "-" in seconds else f"用时变化 {int(seconds[1])-int(seconds[0]):+d} 秒"
        print(f"{a.version} · {a.group} · {a.pair} · {code} 同类漏测 {before} → {after}"
              f" · 提前采用并命中 {b.priority_hits[code]} 项 · 总漏测 {x['仅QA']} → {y['仅QA']}"
              f" · 严重漏报 {x['严重']-x['命中严重']} → {y['严重']-y['命中严重']}"
              f" · 误报 {x['AI误报']} → {y['AI误报']} · 受阻 TC {a.blocked} → {b.blocked} · {duration}")
        if (after > before or y["仅QA"] > x["仅QA"] or y["AI误报"] > x["AI误报"] or
                y["命中严重"] < x["命中严重"] or b.blocked > a.blocked):
            gaps["出现退步"] += 1
        elif after < before and b.priority_hits[code]:
            wins[b.version, b.group].add(b.game)
    for (version, group), games in sorted(wins.items()):
        print(f"{version} · {group} · 有改善的独立游戏 {len(games)} 款")
    if not origin_games:
        gaps["来源已更正或缺失"] += 1
    if not any(len(games) >= 2 for games in wins.values()):
        gaps["改善样本不足两款"] += 1
    if gaps:
        print("待核", " · ".join(f"{k} {v}" for k, v in gaps.items()))
    return not gaps


def execute(args):
    previous = current()
    _, label = previous
    if args.action == "rollback":
        check(label != DEFAULT, "已经使用默认排序")
        publish(previous, DEFAULT)
        return
    mode, code, _, _ = parse(label)
    print("本机探索策略", label)
    if args.action == "status":
        return
    from scripts.reporting.review_evaluation import collect, local_paths, strategy_gaps
    from scripts.reporting.review_retro import protect

    protect()
    entries = memory.catalog()
    rounds, skipped = collect(local_paths(), entries, True)
    print(f"完整对照 {len(rounds)} 轮 · 未计入 {sum(skipped.values())} 轮")
    candidates = sources(rounds, entries)
    if args.action == "candidates":
        if not candidates:
            print("暂无完整对照支持的排序候选")
        for exp, games in sorted(candidates.items(), key=lambda pair: (-len(pair[1]), pair[0])):
            print(exp, memory.plain(entries[exp]["trigger"]), f"· 场景遗漏 {len(games)} 款，待验证")
        return
    if args.action == "trial":
        check(mode == DEFAULT, "已有生效策略，切换前请先核实并回退")
        check(args.code in candidates, "该编号没有可用的场景遗漏依据")
        publish(previous, f"试用 {args.code} {uuid.uuid4().hex[:12]} {fingerprint(entries)}")
        return
    check(mode in ("试用", "采用"), "暂无可验证的策略")
    preferred(label, entries)
    ready = verify(rounds, label, candidates.get(code, set()))
    if strategy_gaps(label, rounds):
        ready = False
    if args.action == "adopt":
        check(mode == "试用" and args.code == code, "请核实当前试用编号")
        check(ready, "不满足采用条件，保留原策略")
        publish(previous, label.replace("试用 ", "采用 ", 1))
    else:
        print("达到试用验证条件，仍需人工复核" if ready else "证据不足或表现退步，请核实并考虑回退")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for command in ("status", "candidates", "verify", "rollback"):
        actions.add_parser(command)
    for command in ("trial", "adopt"):
        actions.add_parser(command).add_argument("code")
    try:
        execute(parser.parse_args())
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
