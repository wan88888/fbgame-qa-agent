"""从本轮原始记录生成内部离线测试总览，不读人工反馈或修改结论。"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

from scripts.scheduling import review_schedule as scheduling
from scripts.testing import review_state as state
from scripts.paths import RECORDS, REPORTS
from scripts.reporting.evidence import check_image, evidence_links
from scripts.testing.records import MIME, check, clean, compare, fields, load_run, read, rows, slug
from scripts.testing.cases import STATES, case_rows, team_rows

NAME = "TestOverview.html"
MARKER = "<!doctype html>\n<!-- fbgame-qa:overview-v1 -->"
PLACEHOLDER = "<!-- report-data -->"


def display(text):
    """Plain text only. Do not forward raw Markdown links, local paths or credential fields."""
    text = clean(text)
    text = re.sub(
        r"(?i)(?:[\w.-]+://|(?:^|\s)(?:/|~[/\\]|\.\.?[/\\])|(?:Evidence|validation)/)\S+",
        " ［地址已隐藏］",
        text,
    )
    text = re.sub(
        r"(?i)(?:令牌|密码|订单号|用户ID|玩家ID|密钥|access_token|api[_-]?key)\s*[:=：]\s*\S+",
        "［已隐藏］",
        text,
    )
    return re.sub(r"\{\{.*?\}\}", "未登记", text).strip()


def references(source, pattern):
    return list(dict.fromkeys(re.findall(r"(?<![A-Za-z0-9])(?:" + pattern + r")(?![A-Za-z0-9])", source)))


class Gallery:
    """Embed a linked file once, even when it supports several different observations."""

    def __init__(self):
        self.index = {}
        self.images = []

    def collect(self, run, code, source, original=False):
        ids = []
        for path, caption in evidence_links(run, code, source):
            if path not in self.index:
                check_image(path)
                self.index[path] = len(self.images)
                encoded = base64.b64encode(path.read_bytes()).decode("ascii")
                self.images.append(
                    {
                        "src": f"data:image/{MIME[path.suffix.lower()]};base64,{encoded}",
                        "build": run.build,
                        "original": original,
                        "uses": [],
                    }
                )
            index = self.index[path]
            self.images[index]["uses"].append({"code": code, "caption": display(caption)})
            ids.append(index)
        return ids


def bug_evidence(issue):
    return "\n".join(v for k, v in issue["data"].items() if k in ("证据", "关键截图", "其他证据与缺口"))


def gap(source):
    match = re.search(r"缺图[：:]([^\n]+)", source)
    check(match and "替代" in match[1] and "补验" in match[1], "缺图须注明原因、替代证据及补验条件")
    return display(match[1])


def issue_rows(info, first, cases, gallery):
    items = []
    results = compare(info, first) if first else {}
    for origin in [first, info] if first else [info]:
        original = origin is first
        for code, issue in sorted(origin.issues.items(), key=lambda item: (item[1]["level"], int(item[0][4:]))):
            data = issue["data"]
            source = bug_evidence(issue)
            prior, missing = [], []
            if original:
                status, row = results[code]
                prior = gallery.collect(first, code, source, True)
                if not prior:
                    missing.append("首轮缺图 · " + gap(source))
                source = row[5]
                details = dict(
                    zip(("原触发", "本轮条件", "实测", "复现率", "结论", "下一步"), row[:5] + row[6:])
                )
                related = row[1]
            else:
                status = "新增"
                details = {
                    k: data[k]
                    for k in (
                        "审核影响",
                        "复现步骤",
                        "前置与复现步骤",
                        "预期结果",
                        "实际结果",
                        "实测复现率",
                        "判错依据",
                        "排查线索",
                        "修复建议",
                        "修复验收要点",
                    )
                    if k in data
                }
                related = data.get("功能模块与关联项", data.get("功能与关联项", ""))
            pics = gallery.collect(info, code, source)
            if not pics:
                missing.append("本轮缺图 · " + gap(source))
            linked = references(related, r"TC-\d+")
            linked.extend(tc for tc, entry in cases.items() if tc not in linked and code in entry["bugs"])
            items.append(
                {
                    "code": code,
                    "title": display(issue["title"]),
                    "level": issue["level"],
                    "status": status,
                    "details": {k: display(v) for k, v in details.items()},
                    "cases": linked,
                    "missing": missing,
                    "prior": prior,
                    "pics": pics,
                }
            )
    return items


def full_round(info, cases, text, gallery):
    features = read(info.root, "FeatureList.md")
    checklist = read(info.root, "ReviewChecklist.md")
    check(
        checklist.startswith(f"# {info.game} · 提审审核检查表\n\n运行编号 {info.number} · "),
        "必检表与本轮身份不符",
    )
    team = []
    for code, row in team_rows(checklist, info.mode).items():
        source = " ".join(row[3:])
        linked = references(source, r"TC-\d+")
        linked.extend(
            tc for tc, case in cases.items() if tc not in linked and code in references(case[2], r"T\d+")
        )
        team.append(
            {
                "code": code,
                "name": display(row[1]),
                "status": row[2],
                "result": display(row[3]),
                "next": display(row[4]),
                "cases": linked,
                "pics": gallery.collect(info, code, source),
            }
        )
    snapshot = state.reconstruct(info.root, info.task, cases, text, features)
    names = {row[0]: display(row[1]) for row in rows(features) if row and re.fullmatch(r"F-\d+", row[0])}
    return {"team": team, "features": names, "graph": snapshot}


def model(root, baseline=None):
    info = load_run(root)
    first = None
    if info.mode == "专项回归":
        ref = baseline or info.task.get("首轮目录")
        check(ref, "未登记首轮目录")
        first = load_run(Path(ref).resolve() if baseline else (root / ref).resolve())
    else:
        check(not baseline, "完整提审不能指定首轮目录")
    text = read(root, "TestCases.md")
    game, build = state.identity(root, info.task, None if first else read(root, "FeatureList.md"), text)
    check((game, build) == (info.game, info.build), "本轮游戏或构建与报告不符")
    cases = case_rows(text)
    check(cases, "请登记实际用例或入口受阻情况")
    # Some older reports do not have a numeric TC summary. Never override the actual rows.
    table = list(rows(info.report))
    for i, row in enumerate(table):
        if tuple(row[:5]) == STATES:
            totals = table[i + 2] if i + 2 < len(table) else []
            if any(value.isdecimal() for value in totals):
                counts = Counter(case[7] for case in cases.values())
                check(
                    totals == [str(counts[s]) for s in STATES] + [str(len(cases))],
                    "报告用例统计与 TestCases.md 不符",
                )
    gallery = Gallery()
    entries = {}
    for tc, row in cases.items():
        source = " ".join(row[2:])
        entries[tc] = {
            "status": row[7],
            "kind": row[1],
            "refs": display(row[2]),
            "scene": display(row[3]),
            "action": display(row[4]),
            "expected": display(row[5]),
            "actual": display(row[6]),
            "proof": display(row[8]),
            "supported": state.has_result(row),
            "bugs": references(row[2] + " " + row[8], r"BUG-\d+"),
            "pics": gallery.collect(info, tc, source),
        }
    issues = issue_rows(info, first, entries, gallery)
    for issue in issues:
        for tc in issue["cases"]:
            if tc in entries and issue["code"] not in entries[tc]["bugs"]:
                entries[tc]["bugs"].append(issue["code"])
    scope = info.scope
    check(re.match(r"^(完成|阶段性)(?:$|[，。；：、（\s·])", scope), "请先登记报告进度")
    duration = re.search(r"总用时\s*([0-9][0-9天小时分钟秒.：: ]{0,30})(?=\s*·|$)", info.report, re.MULTILINE)
    section = info.report.partition("\n## 提审建议\n")[2].partition("\n## ")[0]
    rationale = re.search(r"整包结论[^\n]*\n\s*\n([^\n]+)", section)
    reason = display(rationale[1]) if rationale and not rationale[1].startswith(("**", "|")) else ""
    version = fields(info.report).get("Prompt、运行编号及日期", "").split(" / ")[0]
    check(
        re.fullmatch(r"V[\w.-]+", version) and f"\n本轮规范 {version} · " in read(root, "TestTask.md"),
        "报告规范版本与登记不符",
    )
    prefix = "_Regression" if first else ""
    pack = f"{slug(game)}{prefix}_Build-{slug(build)}_{info.date.replace('-', '')}"
    links = {
        name[:-3]: name
        for name in sorted(RECORDS)
        if (root / name).is_file() and not (root / name).is_symlink()
    }
    for title, rel in (("研发清单", pack + "/index.html"), ("修复包 ZIP", pack + ".zip")):
        path = root / rel
        if path.is_file() and path.resolve() == path:
            links[title] = rel
    extra = {} if first else full_round(info, cases, text, gallery)
    return dict(
        game=game,
        build=build,
        number=info.number,
        mode=info.mode,
        date=info.date,
        result=info.result,
        reason=reason,
        scope=display(scope),
        phase="阶段性" if scope.startswith("阶段性") else "完成",
        version=version,
        duration=duration[1].strip() if duration else None,
        original={"build": first.build, "number": first.number} if first else None,
        issues=issues,
        cases=entries,
        images=gallery.images,
        links=links,
        timeline=scheduling.timeline(root, info.task),
        **extra,
    )


def generate(run, baseline=None):
    root = Path(run).resolve()
    path = root / NAME
    check(not path.is_symlink(), "总览不能写入符号链接")
    if path.exists():
        with path.open(encoding="utf-8") as stream:
            check(stream.read(len(MARKER)) == MARKER, "已有同名非脚本文件，请先保留并移走")
    template = read(REPORTS, "test_overview.html")
    check(template.startswith(MARKER) and template.count(PLACEHOLDER) == 1, "请核对总览模板")
    payload = json.dumps(model(root, baseline), ensure_ascii=False, separators=(",", ":")).replace(
        "<", r"\u003c"
    )
    with tempfile.TemporaryDirectory(prefix=".overview-", dir=root) as tmp:
        draft = Path(tmp) / NAME
        draft.write_text(template.replace(PLACEHOLDER, payload), encoding="utf-8")
        os.replace(draft, path)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--baseline", type=Path, help="仅用于专项回归")
    args = parser.parse_args()
    try:
        print("测试总览", generate(args.run, args.baseline))
    except (ValueError, OSError, subprocess.TimeoutExpired) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
