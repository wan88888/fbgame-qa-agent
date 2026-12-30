"""Validate case, feature and team coverage for live checks and offline reporting."""
from __future__ import annotations

from collections import defaultdict
import re

from scripts.paths import TEMPLATES
from scripts.testing.records import check, read, rows

STATES = ("PASS", "FAIL", "BLOCKED", "NOT TESTED", "N/A")
SOURCES = ("常规", "专项", "现场", "回归")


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


def has_pass_record(row):
    """A recorded result and evidence pointer are necessary, not sufficient, for PASS."""
    return (row is not None and row[7] == "PASS"
            and all(cell not in ("", "-", "—", "待补", "待取证") and "{{" not in cell
                    for cell in (row[6], row[8])))


def fixed_case_gaps(row, cases):
    # Only column two lists current-round cases. Historical steps can cite old IDs.
    refs = set(re.findall(r"TC-\d+", row[1]))
    if not refs:
        return "修复结论缺本轮 TC", []
    gaps = sorted(ref for ref in refs if not has_pass_record(cases.get(ref)))
    return ("修复结论待核对关联用例" if gaps else ""), gaps


def case_rows(text):
    cases = {}
    for row in table_rows(text, "TC 编号", 9):
        code, source, status = row[0], row[1], row[7]
        check(re.fullmatch(r"TC-\d+", code) and code not in cases, "请核对 TC 编号")
        check(source in SOURCES and status in STATES, f"{code} 来源或状态错误")
        cases[code] = row
    return cases


def feature_gaps(run, cases, groups):
    """Share first-round feature checks between live exploration and local review."""
    links = defaultdict(set)
    for tc, row in cases.items():
        for feature in re.findall(r"(?<![A-Za-z0-9])F-\d+(?![A-Za-z0-9])", row[2]):
            links[feature].add(tc)
    features = set()
    from scripts.memory.review_memory import TAG
    signals = []
    for row in rows(read(run, "FeatureList.md")):
        if not row or not re.fullmatch(r"F-\d+", row[0]):
            continue
        code = row[0]
        check(len(row) == 6 and code not in features, f"请核对功能行 {code}")
        features.add(code)
        linked = links[code] | set(re.findall(r"TC-\d+", row[4]))
        if linked - cases.keys():
            groups["关联 TC 缺失"].append(code)
        # Only explicit current tags indicate an opportunity or a blocked path.
        # Do not infer reachability or success from the name of a feature.
        for tag in ("一次性", "待复核", "可回访", "待解锁", "受阻"):
            if f"【{tag}】" in row[5]:
                groups[tag].append(code)
        if code in groups["待解锁"] or code in groups["受阻"]:
            continue
        done = [cases[tc] for tc in sorted(linked & cases.keys()) if cases[tc][7] in ("PASS", "FAIL")]
        unavailable = linked and all(tc in cases and cases[tc][7] == "N/A" for tc in linked)
        blocked = linked and all(tc in cases and cases[tc][7] in ("BLOCKED", "N/A") for tc in linked)
        if blocked and not unavailable and code not in groups["可回访"]:
            groups["受阻"].append(code)
            continue
        if not unavailable and not any(marker in row[5] for marker in ("仅历史", "仅由历史", "【历史】")):
            priority = 2 if code in groups["一次性"] else int(not done or code in groups["可回访"])
            used = {tag for case in done if case[7] == "FAIL" or has_pass_record(case)
                    for tag in TAG.findall(case[2])}
            signals.append((code, " ".join(row[1:3]), priority, used))
        if not done:
            if not unavailable:
                groups["未见可判定用例"].append(code)
        elif not any(case[1] in ("现场", "专项") for case in done):
            groups["检查是否还需边界或冲突对照"].append(code)
    for tc, row in cases.items():
        if row[1] != "现场" or row[7] not in ("PASS", "FAIL"):
            continue
        controls = set(re.findall(r"TC-\d+", row[2])) - {tc}
        if not any(has_pass_record(cases.get(ref)) for ref in controls):
            groups["核对同行是否已有正常对照"].append(tc)
    for code in sorted(links.keys() - features):
        groups["功能清单缺编号"].append(code)
    return signals


def case_gaps(cases, groups):
    for code, row in cases.items():
        status = row[7]
        if status == "PASS" and not has_pass_record(row):
            groups["PASS 待补实际结果或证据"].append(code)
        elif status == "FAIL" and not re.search(r"(?<![A-Za-z0-9])BUG-\d+", row[2] + " " + row[8]):
            groups["失败待核对归因或关联"].append(code)
        elif status in ("BLOCKED", "NOT TESTED"):
            groups[status].append(code)


def team_rows(text, mode):
    team = {}
    expected = {r[0]: r[1] for r in rows(read(TEMPLATES, "ReviewChecklist.md"))
                if re.fullmatch(r"T\d+", r[0])}
    for row in rows(text):
        code = row[0]
        if not re.match(r"T\d", code):
            continue
        check(len(row) == 5 and expected.get(code) == row[1] and code not in team, f"核实必检行 {code}")
        status = row[2]
        check(status in STATES, f"{code} 状态错误")
        team[code] = row
    if mode == "完整提审":
        check(len(expected) == 15, "请核对必检模板")
        check(team.keys() == expected.keys(), f"缺必检行 {sorted(expected.keys() - team.keys())}")
    return team
