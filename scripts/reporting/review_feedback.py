"""首轮定稿后只读核算人工对照。只输出计数，不输出原始证据。"""
from __future__ import annotations

import argparse
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from scripts.testing.records import LEVELS, check, fields, need, parse_bugs, read, rows
from scripts.testing.cases import table_rows

REASONS = ("入口遗漏", "场景遗漏", "操作失败", "判定遗漏", "取证不足", "时间不足")
VERDICTS = ("有效", "误报", "忽略", "待核", "条件不同")


def ratio(a, b):
    return f"{a}/{b}（{a/b:.2%}）" if b else "不适用"


def ids(cell, seen, label):
    if cell == "-":
        return False
    for code in cell.split("、"):
        code = code.strip()
        check(code and code != "-" and code not in seen, f"{label} 编号为空或重复")
        seen.add(code)
    return True


@dataclass
class Classification:
    code: str
    reason: str
    bugs: set

    @property
    def missed(self):
        return not self.bugs


@dataclass
class Assessment:
    report: str
    findings: list
    tally: Counter
    meta: dict
    # Each entry is one adjudicated issue, independent of actual TC usage.
    classes: list

    @property
    def missed(self):
        return Counter({k: self.tally[k] for k in REASONS if self.tally[k]})


def evaluate(run):
    task = fields(read(run, "TestTask.md"))
    check(task.get("测试类型") == "完整提审", "仅核算完整首轮，旧格式需人工对照")
    text = read(run, "PromptValidation.md")
    sections = re.split(r"^## 首轮缺陷对照[ \t]*$", text, flags=re.M)
    check(len(sections) == 2, "请保留唯一的首轮缺陷对照表")
    section = sections[1].partition("\n## ")[0]
    meta = fields(section)
    keys = [row[0] for row in rows(section) if len(row) == 2 and row[0] in meta]
    check(len(keys) == len(set(keys)), "对照字段重复，请核实进度和评估条件")
    progress = meta.get("对照进度")
    if progress == "待人工对照":
        return Assessment("待人工对照，检出率未知", [], Counter(), meta, [])
    check(progress in ("部分", "完整"), "缺少对照进度或本轮未使用 V2 对照表")
    issues, regression = parse_bugs(read(run, "BugList.md"))
    check(not regression, "专项回归不能混算")
    ai, qa, tally = set(), set(), Counter()
    findings, classes = [], []
    for row in table_rows(section, "AI 编号", 7):
        a, q, verdict, level, reason, dev, evidence = row
        own, human = ids(a, ai, "AI"), ids(q, qa, "QA")
        check(own or human, "缺少问题编号")
        check(verdict in VERDICTS and dev in ("是", "否", "-"), "未知复核或研发复现状态")
        need(evidence, "复核依据")
        check(evidence != "-", "请引用人工复核依据")
        check(verdict == "有效" or dev == "-", "仅统计有效问题的研发复现")
        check(level in LEVELS or (level == "-" and verdict != "有效"), "请核对复核级别")
        missed = verdict == "有效" and not own
        check(reason in REASONS if missed else reason == "-", "请核对漏报主因")
        if "【同类" in evidence:
            tags = re.findall(r"【同类 (EXP-[0-9]{3,})】", evidence)
            check(verdict == "有效" and len(tags) == evidence.count("【同类") == 1,
                  "每条有效项最多标一个【同类 EXP-编号】")
            need(re.sub(r"【同类 EXP-[0-9]+】", "", evidence).strip().strip("-"), "同类问题复核依据")
            classes.append(Classification(tags[0], reason, {b.strip() for b in a.split("、")} if own else set()))
        tally[verdict] += 1
        if own:
            tally["AI" + verdict] += 1
            findings.append(({code.strip() for code in a.split("、")}, verdict))
        if missed:
            tally[reason] += 1
        if verdict == "有效":
            tally["双方" if own and human else ("仅AI" if own else "仅QA")] += 1
            if level in ("P0", "P1"):
                tally["严重"] += 1
                tally["命中严重"] += own
            if own:
                tally["研发" + dev] += 1
    check(ai <= issues.keys(), "对照表含首轮不存在的 AI 编号")
    if progress == "完整":
        count = meta.get("QA 原编号数", "")
        check(count.isdecimal() and int(count) == len(qa), "请核对 QA 原编号数和逐项记录")
        check(ai == issues.keys() and not tally["待核"], "首轮编号未列齐或有待核项，改为部分对照")
    good = tally["AI有效"]
    out = [f"对照进度 {progress} · AI 原编号未登记 {len(issues.keys() - ai)}",
           "双方去重 · " + " · ".join(f"{k} {tally[k]}" for k in VERDICTS),
           "已复核 AI 有效率 " + ratio(good, good + tally["AI误报"]),
           "研发复现率（AI 有效项）" + ratio(tally["研发是"], tally["研发是"] + tally["研发否"])]
    if progress == "完整":
        out += [f"双方 {tally['双方']} · 仅 AI {tally['仅AI']} · 仅 QA {tally['仅QA']}",
                "同条件检出率 " + ratio(good, tally["有效"]),
                "同条件缺陷漏测率 " + ratio(tally["仅QA"], tally["有效"]),
                "AI 误报率 " + ratio(tally["AI误报"], good + tally["AI误报"]),
                "P0/P1 检出率 " + ratio(tally["命中严重"], tally["严重"]),
                f"严重漏报 {tally['严重'] - tally['命中严重']}"]
        seconds, features = meta.get("首轮总秒数"), meta.get("同条件功能")
        if seconds != "-":
            check(seconds and seconds.isdecimal() and int(seconds) > 0, "首轮总秒数须为正整数")
            out.append(f"每小时有效 BUG {good*3600/int(seconds):.2f}")
        if features != "-":
            check(features and re.fullmatch(r"\d+/\d+", features), "功能数须填已实测数/应测数")
            tested, total = map(int, features.split("/"))
            check(tested <= total, "功能实测数超过应测数")
            out.append("同条件功能覆盖率 " + ratio(tested, total))
            out.append("同条件功能漏测率 " + ratio(total - tested, total))
    else:
        out.append("对照未完成，暂不计算整体检出率、功能覆盖率及每小时有效 BUG")
    out.append("已确认漏报 · " + " · ".join(f"{k} {tally[k]}" for k in REASONS))
    return Assessment("\n".join(out), findings, tally, meta, classes)


def assessment(run):
    result = evaluate(run)
    return result.report, result.findings, result.missed


def assess(run):
    report, findings, _ = assessment(run)
    return report, findings


def feedback(run):
    return assess(run)[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    try:
        print(feedback(parser.parse_args().run))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
