"""Read authorised single-game reports without changing the weekly or shared tooling."""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
from html import unescape
import json
from pathlib import Path
import re

from scripts import build_prebuild_report as reporter
from scripts.prebuild import build_prebuild_weekly as weekly
from scripts.testing.records import check, rows


def fingerprint(value):
    text = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def summary(text, html):
    """Read the short identity block first. Never evaluate embedded scripts or links."""
    if html:
        block = weekly.one(r'<details id="summary">(.*?)</details>', text)
        pairs = [(unescape(k), unescape(v)) for k, v in re.findall(r'<td>([^<]*)</td><td>([^<]*)</td>', block)]
    else:
        block = weekly.one(r'^## 摘要\s*(.*?)^## ', text)
        pairs = [row for row in rows(block) if len(row) == 2]
    check(len(dict(pairs)) == len(pairs), "摘要字段重复")
    return dict(pairs)


def matrix(text, html):
    if html:
        block = weekly.one(r'<section id="proof">(.*?)</section>', text)
        for line in re.findall(r"<tr>(.*?)</tr>", block, re.S):
            yield [unescape(v) for v in re.findall(r"<td>(.*?)</td>", line, re.S)]
    else:
        for title in reporter.MATRIX:
            block = weekly.one(r"^## " + title + r"\s*(.*?)(?=^## |\Z)", text)
            yield from rows(block.split("### ")[0])


def parse(text, html, meta):
    item = weekly.parse(text)
    checks, proof = {}, {}
    for row in matrix(text, html):
        if row and row[0] in reporter.IDS:
            code = row[0]
            check(code not in checks and row[-1] in reporter.LOCAL, "检查项重复或状态错误")
            check(len(row) == (7 if code.startswith("F") else 5), "检查表列数不符")
            checks[code] = row[-1]
            proof[code] = row[1:-1]
    check(set(checks) == reporter.IDS and dict(Counter(checks.values())) == item["coverage"],
          "106 项判定与摘要不符")
    gate = meta["首包结论"]
    check(gate in (reporter.READY, reporter.HOLD, reporter.WAIT), "未知首包结论")
    digest = meta.get("ZIP SHA-256", "未取得").lower()
    check(digest == "未取得" or re.fullmatch("[0-9a-f]{64}", digest), "包摘要格式错误")
    if html:
        section = weekly.one(r'<section id="issues">(.*?)</section>', text)
        details = {ident: {k: unescape(v) for k, v in re.findall(r"<dt>([^<]+)</dt><dd>([^<]*)</dd>", block)}
                   for ident, block in re.findall(r'<details class="card" id="([^"]+)".*?>(.*?)</details>', section, re.S)}
    else:
        section = weekly.one(r'^## 修复问题明细与影响范围\s*(.*?)^## QA 独立补验', text)
        details = {block.partition(" ")[0]: dict(re.findall(r"^- ([^｜\n]+)｜(.*)$", block, re.M))
                   for block in re.split("^### ", section, flags=re.M)[1:]}
    for issue in item["bugs"]:
        flag = details[issue["id"]]["新增回归"]
        check(set(issue["refs"]) <= reporter.IDS and flag in ("是", "否"), "问题关联无效")
        issue["new"] = flag == "是"
    common = ("现象与修前证据", "原因与依据", "修复内容", "改动文件", "修后验证", "修复建议", "直接影响", "间接影响")
    if any("验收目标" in fields for fields in details.values()):
        common += ("验收目标", "排查线索")
    if any(b["state"] == reporter.WITHDRAWN for b in item["bugs"]):
        common += reporter.RECHECK
        item["bugs"] = [b for b in item["bugs"] if b["state"] != reporter.WITHDRAWN]
    changes = {ident: {k: fields.get(k) for k in common} for ident, fields in details.items()}
    evidence = fingerprint([proof, changes, {k: v for k, v in meta.items() if k not in ("---", "核对项")}])
    item.update(checks=checks, gate=gate, package=digest, evidence=evidence)
    item["key"] = fingerprint(item)
    return item


def collect(paths, allowed):
    """Deduplicate rendered copies. A run id with inconsistent content is not a candidate."""
    stats, pool, warnings = Counter(), defaultdict(list), []
    if not allowed:
        return [], stats
    safe = []
    for p in paths:
        p = Path(p)
        if p.is_symlink() or not p.exists():
            stats["路径无效"] += 1
        else:
            safe.append(p.resolve())
    for name, raw in weekly.inputs(safe, warnings):
        if Path(name).name in ("QARegression.md", "PrebuildRecord.md", "PrebuildReport.template.md"):
            continue
        try:
            text = raw.decode("utf-8-sig").replace("\r\n", "\n")
            if "研发首包自检报告" not in text[:1200]:
                stats["非自检报告"] += 1
                continue
            html = "<title>" in text[:1200]
            meta = summary(text, html)
            if (meta["游戏"], meta["构建"]) not in allowed:
                stats["无同构建定稿"] += 1
                continue
            item = parse(text, html, meta)
            if item["demo"] or item["mode"] == "查 ZIP":
                stats["模拟或仅查包"] += 1
                continue
            identity = item["run_id"] or (item["game"], item["build"], item["mode"], item["day"],
                                          item["start"] if item["start"] is not None else item["key"])
            pool[identity].append(item)
        except (ValueError, KeyError, OverflowError, IndexError, OSError):
            stats["格式或统计异常"] += 1
    if warnings:
        stats["文件读取异常"] += len(warnings)
    valid = []
    for copies in pool.values():
        if len({r["key"] for r in copies}) != 1:
            stats["同轮冲突"] += 1
        else:
            valid.append(copies[0])
            if len(copies) > 1:
                stats["重复副本"] += len(copies) - 1
    return valid, stats
