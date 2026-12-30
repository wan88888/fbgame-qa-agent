"""交付后复盘本轮记录。人工独立定稿后用 --feedback 更新同一份复盘。"""
from __future__ import annotations

import argparse
import os
import re
import sqlite3
import tempfile
from collections import Counter, defaultdict
from contextlib import nullcontext
from pathlib import Path

from scripts.memory import review_memory as memory
from scripts.memory import review_strategy as strategy
from scripts.testing import review_state as state
from scripts.testing.records import STATES as OUTCOMES, check, compare, fields, load_run, need, read
from scripts.maintenance.check_team_checks import verify
from scripts.reporting.review_evaluation import evaluation_context
from scripts.reporting.review_feedback import evaluate
from scripts.paths import ROOT, TEMPLATES
from scripts.testing.cases import STATES, case_rows, feature_gaps, fixed_case_gaps, team_rows

START, END = "<!-- auto-review:start -->", "<!-- auto-review:end -->"
ACTIONS = {
    "入口遗漏": "从首页、结算和回流逐条反查可见入口，解锁后回访并验证一次实际效果。",
    "场景遗漏": "以正常路径为对照，只改变一个临界条件，核对结算与下一步。",
    "操作失败": "核实焦点、落点与输入反馈，区分未触发和已触发无效。",
    "判定遗漏": "先核对规则和初值，再比较反馈、最终状态与下一次可用结果。",
    "取证不足": "补齐触发前、异常时及正常对照的证据，无法补取时保留缺口。",
    "时间不足": "优先保留首局机会，记录等待起点、预计解锁条件和回访安排。",
}


def counts(statuses, order):
    totals = Counter(statuses)
    return " · ".join(f"{name} {totals[name]}" for name in order)


def protect():
    template = read(TEMPLATES, "ReviewChecklist.md")
    errors = verify(read(ROOT / "references", "GameTestingChecklist.md"), template)
    check(not errors, "；".join(errors))


def coverage(info, cases, entries):
    groups = defaultdict(list)
    lines = ["TC · " + counts((row[7] for row in cases.values()), STATES)]
    for tc, row in cases.items():
        if row[7] in ("BLOCKED", "NOT TESTED"):
            groups[row[7] + "，核对停点和补验条件"].append(tc)
        elif row[7] in ("PASS", "FAIL") and any(
            v in ("", "-", "—", "待补", "待取证") or "{{" in v for v in (row[6], row[8])
        ):
            groups["补实际结果或证据"].append(tc)

    if info.mode == "完整提审":
        checklist = read(info.root, "ReviewChecklist.md")
        for text, title in ((read(info.root, "FeatureList.md"), "功能清单"), (checklist, "提审审核检查表")):
            check(text.startswith(f"# {info.game} · {title}\n\n运行编号 {info.number} · "),
                  f"{title}与本轮游戏或编号不符")
        team = team_rows(checklist, info.mode)
        for code, row in team.items():
            if row[2] in ("BLOCKED", "NOT TESTED", "FAIL"):
                groups["必检 " + row[2]].append(code)
            if (row[2] in ("PASS", "FAIL", "BLOCKED") and not row[3]) or (
                    row[2] in ("BLOCKED", "NOT TESTED", "N/A") and not row[4]):
                groups["必检记录缺依据"].append(code)
        lines.append("T · " + counts((row[2] for row in team.values()), STATES))
        history = {h for row in cases.values() for h in re.findall(r"(?<![A-Za-z0-9])H\d+\b", row[2])}
        groups["未引用，仅核实适用性"].extend(f"H{i:02}" for i in range(1, 14) if f"H{i:02}" not in history)
        signals = feature_gaps(info.root, cases, groups)
        snapshot = state.reconstruct(info.root, info.task, cases, read(info.root, "TestCases.md"),
                                     read(info.root, "FeatureList.md"))
        lines.append(state.overview(snapshot))
        state.apply(snapshot, signals, groups)
        candidates = [s for s in signals if s[2] > 0]
        for item in memory.ranked(entries, candidates, 3):
            lines.append(f"可补对照 {item['context']} · {item['id']}（未计实测）"
                         f" · {memory.plain(item['action'])} → {memory.plain(item['expected'])}")
    lines.extend(f"{label} · {'、'.join(ids)}" for label, ids in groups.items() if ids)
    return lines


def lessons(info, cases, findings, entries):
    # Use only explicit joins. Never infer a confirmed finding from a failing TC.
    verdicts = {bug: verdict for group, verdict in findings for bug in group}
    linked = defaultdict(list)
    lines = []
    for tc, row in cases.items():
        if row[7] != "FAIL":
            continue
        bugs = set(memory.BUG.findall(row[2] + " " + row[8]))
        if not bugs or bugs - info.issues.keys():
            lines.append(f"{tc} 核对异常归因和 BUG 关联，证据不足时保留待核。")
        for bug in bugs & info.issues.keys():
            linked[bug].append(tc)
    for bug, issue in info.issues.items():
        refs = linked[bug]
        if not refs:
            lines.append(f"{bug} 未关联失败 TC，核对实测依据。")
            continue
        tags = sorted({t for tc in refs for t in memory.TAG.findall(cases[tc][2])})
        verdict = verdicts.get(bug, "待核")
        action = {
            "误报": "核对正常规则及反例，记录误判边界。",
            "有效": "保留触发条件与正常对照，复验相邻路径。",
            "条件不同": "对齐构建、环境与进度后再比较。",
            "忽略": "保留排除依据。",
        }.get(verdict, "核实触发条件、正常对照和最终状态。")
        methods = "、".join(tags) or "未标记经验"
        if not tags and verdict in ("待核", "有效"):
            # Context is used for matching only. A recommendation never counts as usage.
            signal = " ".join([issue["title"], issue["data"].get("功能模块与关联项", "")])
            matches = memory.ranked(entries, [(bug, signal, 0, set())], 1)
            if matches:
                item = matches[0]
                action += f"可对照 {item['id']}（未计实测） · {memory.plain(item['expected'])}"
            elif verdict == "有效":
                action += "候选新场景，先核对相同机制是否已有覆盖。"
        lines.append(f"{issue['level']} {bug} · {'、'.join(refs)} · {methods} · {verdict}。{action}")
    return lines


def regression(info, baseline, cases):
    first = baseline or info.root / need(info.task.get("首轮目录"), "首轮目录")
    original = compare(info, load_run(first.resolve()))
    lines = ["原缺陷 · " + counts((s for s, _ in original.values()), OUTCOMES)]
    for code, (state, row) in original.items():
        if state == "已验证修复":
            label, gaps = fixed_case_gaps(row, cases)
            if label:
                lines.append(f"{code} {label} {'、'.join(gaps)}".rstrip())
        else:
            action = {"仍复现": "保留原触发与相邻路径对照", "本轮未复现": "按原条件补样本",
                      "阻塞": "补足前置并核实停点"}[state]
            lines.append(f"{code} {state}，{action}。")
    return lines


def publish(path, original, updated):
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=".review-") as tmp:
        draft = Path(tmp) / path.name
        draft.write_bytes(updated)
        draft.chmod(path.stat().st_mode & 0o777)
        check(not path.is_symlink() and path.read_bytes() == original, "验证记录已变化，请核对后重试")
        if updated != original:
            os.replace(draft, path)


def review(run, *, feedback=False, baseline=None):
    protect()
    info = load_run(run.resolve())
    full = info.mode == "完整提审"
    check(re.match(r"^(完成|阶段性)(?:$|[，。；：、（\s·])", info.scope), "报告进度请以完成或阶段性开头")
    done = info.scope.startswith("完成")
    check(not feedback or (done and full), "仅已完成的完整首轮可做人工对照")
    path = info.root / "PromptValidation.md"
    check(path.is_file() and not path.is_symlink(), "缺少普通文件 PromptValidation.md")
    original = path.read_bytes()
    text = original.decode("utf-8-sig")
    check(text.count(START) == text.count(END) == 1 and text.index(START) < text.index(END),
          "自动复盘标记缺失、重复或顺序异常")
    before, _, rest = text.partition(START)
    prior, _, after = rest.partition(END)
    check("\n## " not in prior and "\n|" not in prior, "自动复盘区含手工章节或表格，请核实边界")
    case_text = read(info.root, "TestCases.md")
    key = memory.round_key(info, case_text, text)
    cases = case_rows(case_text)
    check(cases, "请至少记录入口用例和停点")
    findings, followup = [], []
    entries = memory.catalog() if full else {}
    if full:
        progress = fields(text.partition("## 首轮缺陷对照")[2].partition("\n## ")[0]).get("对照进度")
        if feedback:
            check(progress in ("部分", "完整"), "缺少已定稿的人工对照")
            result = evaluate(info.root)
            version, group, pair = evaluation_context(info, result, entries)
            findings, missed = result.findings, result.missed
            followup = ["**人工二次复盘**", *result.report.splitlines()]
            if progress == "完整":
                followup.insert(1, f"**首轮自我评估** · {version} · 分组 {group} · 配对 {pair}"
                                f" · 已标同类 {len(result.classes)} 项")
            followup.extend(f"{reason} {n} 项。{ACTIONS[reason]}" for reason, n in missed.items())
        else:
            check(progress == "待人工对照" and "**人工二次复盘**" not in prior,
                  "已登记对照或进度异常，请核实后以 --feedback 重算，避免覆盖人工结论")
            followup = ["待人工对照，检出率未知。"]

    phase = "完成" if done else "阶段性"
    lines = [f"**{info.mode} · {phase}** · 原结论 {info.result} · 新增缺陷 {len(info.issues)}"]
    lines += coverage(info, cases, entries)
    usage = nullcontext()
    if not full:
        lines += regression(info, baseline, cases)
    if done and full:
        records = memory.usage_records(key, info, entries, cases, findings)
        lines += lessons(info, cases, findings, entries)
        policy = info.task.get("探索策略", strategy.DEFAULT)
        strategy.parse(policy)
        if policy != strategy.DEFAULT:
            lines.append("本轮探索策略 · " + policy + "。仅调整同级建议顺序。")
        if feedback and progress == "完整":
            if policy == strategy.DEFAULT and pair == "-":
                for code in sorted(strategy.proposals(result, records, entries)):
                    lines.append(f"排序候选 {code} · 有同类场景遗漏且首轮未用，先核对可见信号和正常对照。未启用试验。")
            if policy.startswith(("试用 ", "采用 ")):
                code = strategy.parse(policy)[1]
                hits = strategy.priority_hits(result, cases)[code]
                followup.append(f"{code} 提前采用并确认同类命中 {hits} 项，需与独立对照核实。")
        for _, code, _, used, hits, false, pending in sorted(records):
            lines.append(f"{code} · {memory.plain(entries[code]['trigger'])} · 实测 {used} TC"
                         f" · 确认命中 {hits} · 误报 {false} · 待核编号 {pending}")
        if records or memory.DB.exists():
            usage = memory.replace_usage(key, records)
        lines.append(f"已同步本轮 {len(records)} 条实测经验，各条命中不可相加。")
    else:
        lines.append("本次不更新首轮经验统计。")
    lines += followup
    newline = "\r\n" if "\r\n" in text else "\n"
    block = newline + newline.join("- " + line for line in lines) + newline
    updated = (before + START + block + END + after).encode("utf-8")
    if original.startswith(b"\xef\xbb\xbf"):
        updated = b"\xef\xbb\xbf" + updated
    protect()
    published = False
    try:
        with usage:
            publish(path, original, updated)
            published = True
    except sqlite3.Error:
        # A deferred COMMIT failure must not leave a summary claiming success.
        if published and original != updated:
            publish(path, updated, original)
        raise
    print("自动复盘已更新", path, lines[0])
    if followup:
        print(*followup, sep="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--feedback", action="store_true", help="双方定稿且已登记人工对照后重算")
    args = parser.parse_args()
    try:
        review(args.run, feedback=args.feedback)
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
