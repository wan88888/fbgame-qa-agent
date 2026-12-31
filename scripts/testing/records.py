"""Shared parsing, redaction and validation of player-page records."""
from __future__ import annotations

import datetime
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

LEVELS = ("P0", "P1", "P2", "P3")
STATES = ("已验证修复", "仍复现", "本轮未复现", "阻塞")
LINK = re.compile(r"!?\[([^\]]*)\]\(([^)]+)\)")
BUG = r"BUG-[0-9]+"
MIME = {".jpg": "jpeg", ".jpeg": "jpeg", ".png": "png", ".webp": "webp"}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def read(run, name):
    path = run / name
    check(path.is_file() and not path.is_symlink(), f"缺少普通文件 {path}")
    return path.read_text(encoding="utf-8-sig")


def rows(text):
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("|") and line.endswith("|"):
            yield [s.strip().replace(r"\|", "|") for s in re.split(r"(?<!\\)\|", line[1:-1])]


def fields(text):
    data = {}
    for row in rows(text):
        if len(row) == 2 and row[0] != "字段" and not re.fullmatch(r":?-+:?", row[0]):
            data[row[0]] = row[1]
    return data


def need(value, label):
    check(value and "{{" not in value and "}}" not in value, f"请填写 {label}")
    return value.strip()


def clean(value):
    # Only display labels, never the test URL, local evidence paths or raw logs.
    value = LINK.sub(r"\1", value)
    value = re.sub(
        r"(?i)(?:https?://|file:|/Users/|/home/|[a-z]:[\\/])[^\s，。；]+", "［地址已隐藏］", value
    )
    value = re.sub(
        r"(?i)(?:\b(?:[\w.-]*token|password|secret|cookie|signature|account|email)|账号|签名)\s*[:=：]\s*[^\s，。；]+|bearer\s+\S+|[\w.+-]+@[\w.-]+",
        "［已隐藏］",
        value,
    )
    return value.strip()


def slug(value):
    value = re.sub(r"[^\w.-]+", "-", value).strip(".-")
    check(value, "包名缺少可用的游戏名或构建号")
    return value


def validate_totals(report, headers, expected):
    table = list(rows(report))
    matches = [i for i, row in enumerate(table) if tuple(row[:4]) == headers]
    check(len(matches) == 1, f"TestReport.md 应有一张统计表 {headers}")
    i = matches[0] + 2
    numbers = [str(expected[key]) for key in headers] + [str(sum(expected.values()))]
    check(i < len(table) and table[i] == numbers, f"TestReport.md 的 {headers} 和合计应为 {numbers}")


@dataclass
class Run:
    root: Path
    game: str
    build: str
    number: str
    date: str
    mode: str
    environment: str
    scope: str
    result: str
    report: str
    issues: dict
    regression: list
    task: dict


def load_run(root):
    task = fields(read(root, "TestTask.md"))
    report = read(root, "TestReport.md")
    bugs = read(root, "BugList.md")
    info = fields(report)
    # Older reports may have a heading and a separate build/entry field.
    if "游戏、构建及入口" in info:
        parts = info["游戏、构建及入口"].split(" / ", 2)
        meta = info.get("Prompt、运行编号及日期", "").split(" / ")
        check(
            len(parts) >= 2 and len(meta) == 3,
            "报告的游戏、构建、运行编号和日期请按模板用空格 / 空格分隔",
        )
        game, build = parts[:2]
        _, number, date = meta
        mode = task.get("测试类型") or task.get("研发修复包", "").split(" · ")[0]
        if "游戏名、运行编号" in task:
            check(
                task["游戏名、运行编号"] == f"{game} / {number}",
                "任务登记中的游戏名或运行编号与报告不符",
            )
        env = info.get("实测范围与环境", "").split("；构建来源")[0]
        scope = info.get("报告进度", "")
    else:
        meta = re.search(r"^运行编号 (\S+) · (\d{4}-\d\d-\d\d)", report, re.M)
        check(
            meta and "完整首轮" in task.get("样本编号与范围", ""), "请按 TestReport.md 模板登记运行信息"
        )
        number, date = meta.groups()
        game = report.splitlines()[0].removeprefix("# ").split(" · ")[0]
        build = info.get("构建及入口", "").split("，")[0]
        mode, env, scope = "完整提审", info.get("环境", "").split("。")[0], info.get("进度", "")
    for value, key in [
        (game, "游戏名"),
        (build, "构建版本"),
        (number, "运行编号"),
        (date, "测试日期"),
        (env, "实测范围与环境"),
        (scope, "报告进度"),
    ]:
        need(value, key)
    datetime.date.fromisoformat(date)
    check(
        all(clean(x) == x for x in (game, build, number)), "游戏名、构建、运行编号中有敏感地址或账号信息"
    )
    check(mode in ("完整提审", "专项回归"), "TestTask.md 的测试类型须为完整提审或专项回归")
    check(bugs.splitlines()[:1] == [f"# {game} · 缺陷清单"], "BugList.md 游戏名与报告不符")
    match = re.search(r"^运行编号\s+(\S+)", bugs, re.M)
    check(match and match[1] == number, "BugList.md 运行编号与报告不符")
    result = re.search(r"整包结论[为：:\s*]+(INCONCLUSIVE|FAIL|PASS)\b", report)
    check(result, "TestReport.md 未填写整包结论")
    issues, regression = parse_bugs(bugs)
    if mode == "完整提审":
        check(not regression, "完整提审不应包含专项回归结果，请核对测试类型")
    validate_totals(report, LEVELS, Counter(x["level"] for x in issues.values()))
    return Run(
        root, game, build, number, date, mode, env, scope, result[1], report, issues, regression, task
    )


def parse_bugs(text):
    issues, regression = {}, []
    for block in re.split(r"(?m)^##\s+", text)[1:]:
        heading, _, content = block.partition("\n")
        if heading.startswith("历史缺陷回归"):
            for row in rows(content):
                if row[0].startswith("原 BUG") or row[0].startswith("---"):
                    continue
                check(
                    len(row) == 7 and re.match(BUG + r"\b", row[0]),
                    f"回归表须按模板填写七列，异常行 {row[0]}",
                )
                regression.append([need(x, row[0]) for x in row])
        elif heading.startswith("BUG"):
            m = re.fullmatch(f"({BUG})\\s*·\\s*(.+)", heading.strip())
            check(m, f"缺陷标题格式错误 {heading}")
            code, title = m.groups()
            check(code not in issues, f"重复编号 {code}")
            data = fields(content)
            level = re.match(r"P[0-3]\b", data.get("严重程度", ""))
            check(level, f"{code} 缺少 P0–P3 级别")
            for key in ["预期结果", "实际结果", "实测复现率"]:
                need(data.get(key), f"{code} {key}")
            if "排查线索" in data or "判错依据" in data:
                for key in ("判错依据", "排查线索", "修复验收要点"):
                    need(data.get(key), f"{code} {key}")
            else:
                need(data.get("修复建议"), f"{code} 修复建议")  # Earlier records
            need(data.get("复现步骤") or data.get("前置与复现步骤"), f"{code} 复现步骤")
            for key, value in data.items():
                need(value, f"{code} {key}")
            issues[code] = dict(title=need(title, code), level=level[0], data=data)
    zero = re.search(r"(?m)^(?:本轮|首轮)?(?:零新增|无新增缺陷|新增缺陷[数为 ]*0|零缺陷)", text)
    check(issues or zero, "无新增时请在 BugList.md 正文明确写“本轮零新增”")
    check(not (issues and zero), "BugList.md 同时声明零新增和新增缺陷，请核对")
    return issues, regression


def compare(current, first):
    check(
        first.mode == "完整提审" and first.game == current.game and first.root != current.root,
        "回归来源必须是同一游戏的独立首轮目录",
    )
    check(not (set(first.issues) & set(current.issues)), "回归新增编号与首轮原编号冲突")
    if "首轮运行编号" in current.task:
        check(
            current.task["首轮运行编号"] == first.number and current.task.get("原构建") == first.build,
            "首轮目录与任务登记的原构建或首轮运行编号不符",
        )
    results = {}
    for row in current.regression:
        code = re.match(BUG, row[0])[0]
        check(code in first.issues and code not in results, f"原编号不存在或重复 {code}")
        level = first.issues[code]["level"]
        check(re.search(r"\b" + level + r"\b", row[0]), f"{code} 回归表应保留原级别 {level}")
        status = row[4]
        if re.fullmatch(r"已验证修复（.+）", status):
            status = STATES[0]
        check(status in STATES, f"{code} 回归结论不在四类中")
        results[code] = (status, row)
    check(set(results) == set(first.issues), f"回归遗漏 {sorted(set(first.issues) - set(results))}")
    validate_totals(current.report, STATES, Counter(s for s, _ in results.values()))
    return results
