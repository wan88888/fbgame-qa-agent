"""只读任务索引与会话指令。跨轮只取登记身份、日期和进度，不解析缺陷或反馈。"""
from __future__ import annotations

import argparse
import json
import re
from dataclasses import asdict, dataclass
from datetime import date, timedelta

from scripts.testing.records import check, clean, need, rows

MENU = (
    ("首轮", "对以下新游戏执行提审前测试|帮我测一下这个游戏", "提供游戏名称、玩家入口、构建版本"),
    ("回归", "回归测试验收缺陷清单|帮我验收修复结果", "同样三项，核对首轮原编号"),
    ("任务", "查看测试任务|最近测了哪些游戏|查看未完成的测试|查看今天的测试任务", "tasks · 可按游戏、构建、日期、类型筛选"),
    ("登记排期", "登记本周测试任务|登记测试任务|批量登记测试任务", "plan add · 仅登记本机计划，未开测"),
    ("排期", "查看今日待办|查看本周测试计划|下一款测哪个游戏|查看待回归游戏|查看待提审游戏|查看延期风险|查看全部测试计划", "plan list · 查看多游戏排期，不切换游戏"),
    ("测试周报", "生成本周测试周报|查看本周测试周报", "plan weekly · 目标提审计划与已登记测试分列"),
    ("跟踪", "更新测试任务|更新提审状态|调整提审日期", "plan update · 按 QA 编号更新已确认的信息"),
    ("看板", "查看多游戏测试管理看板|生成多游戏测试管理看板|更新多游戏测试管理看板|查看测试看板|更新测试看板|生成测试看板", "dashboard · 按登记和报告统计生成本地离线看板，不启动游戏"),
    ("质量闭环", "生成质量闭环报告|查看质量闭环|汇总研发自检与QA测试质量|汇总研发自检与 QA 测试质量", "review_quality.py · 独立定稿后对照获授权的同包自检与 QA 结果"),
    ("进度", "查看测试进度|测到哪了|还有哪些没测|为什么停了|看一下发现的问题", "progress · 只读本轮进度、缺口与阻塞"),
    ("状态", "查看游戏状态", "首轮 state 和 explore，专项只查原编号"),
    ("调度", "查看测试计划|下一步测什么|查看待回访|查看恢复记录", "schedule · 本轮候选、回访及未决异常"),
    ("时间线", "查看测试时间线", "TestOverview.html 的时间线，未交付时查本轮断点"),
    ("总览", "查看测试报告|查看游戏探索地图|查看测试证据|生成测试总览", "本轮 TestOverview.html · 仅本地查阅或生成"),
    ("续测", "继续上次测试|继续测|继续昨天的测试|仅补测未完成项目", "resume · 先核对原轮，再核实账号和现场"),
    ("打包", "生成研发修复包|重新生成研发修复包|给研发打个包", "只打包已有记录，不开测、不复盘"),
    ("自检", "检查测试环境|检查环境", "doctor · 不登记、不打开游戏"),
    ("仓库健康", "检查QA仓库健康状态|检查 QA 仓库健康状态", "qa_repo.py health · 只读本地仓库检查"),
    ("仓库回归", "对QA仓库执行完整回归验证|对 QA 仓库执行完整回归验证", "qa_repo.py regression · 本地验证，不启动游戏"),
    ("评估", "查看自我评估|最近测试能力有提升吗", "双方定稿后查本机可比结果"),
    ("策略", "查看策略候选|你现在学到了什么", "只读候选，不采用或回退"),
    ("帮助", "你能做什么|常用指令|帮助", "help · 查看常用说法"),
)


def help_menu(phrase):
    """Exact matches only. Never execute an operation based on a string here."""
    key = (phrase or "").strip().rstrip("。.？！?!")
    found = False
    for name, aliases, hint in MENU:
        if phrase is None or key in aliases.split("|"):
            print(f"{name} · {aliases.replace('|', ' / ')}\n  {hint}")
            found = True
    check(found, "意图不明确，请核实任务类型。可用 help 查看常用说法")
    print("仅显示用法，未执行任务。")


@dataclass(frozen=True)
class Task:
    game: str
    build: str
    number: str
    mode: str
    version: str
    day: str
    phase: str

    def label(self):
        return " · ".join((self.day, self.game, self.build, self.mode, self.number, self.version, self.phase))


def header(run, name, keys):
    """Do not read beyond the registration table or retain free-form report content."""
    path = run / name
    check(path.is_file() and not path.is_symlink(), f"缺少普通文件 {name}")
    data = {}
    started = False
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            if not line.lstrip().startswith("|"):
                if started or (name == "TestReport.md" and line.startswith("## ")):
                    break
                continue
            started = True
            row = next(rows(line), [])
            if len(row) == 2 and row[0] in keys:
                check(row[0] not in data, f"{name} 重复登记")
                data[row[0]] = row[1]
    return data


def registration(run):
    task = header(run, "TestTask.md", {"游戏名、运行编号", "游戏构建版本", "测试类型", "样本编号与范围"})
    report = header(run, "TestReport.md", {"游戏、构建及入口", "Prompt、运行编号及日期", "报告进度"})
    game, _, number = task.get("游戏名、运行编号", "").partition(" / ")
    build = task.get("游戏构建版本", "").removesuffix("（用户提供）")
    mode = task.get("测试类型")
    meta = report.get("Prompt、运行编号及日期", "").split(" / ")
    if not mode and "完整首轮" in task.get("样本编号与范围", ""):
        mode = "完整提审"
    check(mode in ("完整提审", "专项回归") and len(meta) == 3, "请人工核对旧版或不完整登记")
    version, report_number, day = meta
    if not version.startswith(("V1.", "V2.")):
        check(task.get("测试类型") == mode and task.get("样本编号与范围", "").endswith(" / " + mode),
              "样本范围与测试类型不符")
    if version.startswith("V1."):
        # Legacy build fields included free-form provenance. Use only the report's build.
        parts = report.get("游戏、构建及入口", "").split(" / ", 2)
        check(len(parts) >= 2, "旧版报告缺少构建")
        build = parts[1]
    for label in (game, build, number):
        check(need(label, "任务身份") == clean(label) and label.isprintable(), "任务身份含敏感信息")
    check(re.fullmatch(r"V[0-9]+(?:\.[0-9]+){2}(?:-rc\.[0-9]+)?", version) and number == report_number
          and report.get("游戏、构建及入口", "").split(" / ", 2)[:2] == [game, build],
          "登记与报告身份不符")
    scope = report.get("报告进度", "")
    if scope.startswith("{{完成 / 阶段性"):
        phase = "已登记"
    elif re.match(r"^(完成|阶段性)(?:$|[，。；：、（\s·])", scope):
        phase = "完成" if scope.startswith("完成") else "阶段性"
    else:
        phase = "待核实"
    return Task(game, build, number, mode, version, date.fromisoformat(day).isoformat(), phase)


def selectors(parser):
    parser.add_argument("--game", help="游戏名，精确匹配")
    parser.add_argument("--build", help="构建，精确匹配")
    parser.add_argument("--number", help="运行编号")
    parser.add_argument("--mode", choices=("完整提审", "专项回归"))
    parser.add_argument("--day", type=query_day, help="登记日期 YYYY-MM-DD、今天或昨天")


def query_day(day):
    if day in ("今天", "昨天"):
        day = (date.today() - timedelta(days=int(day == "昨天"))).isoformat()
    try:
        return date.fromisoformat(day).isoformat()
    except ValueError:
        raise argparse.ArgumentTypeError("登记日期请填 YYYY-MM-DD、今天或昨天") from None


def matches(task, args):
    return all(value is None or value == actual for actual, value in (
        (task.game, args.game), (task.build, args.build), (task.number, args.number),
        (task.mode, args.mode), (task.day, args.day)))


def run_directories(archive):
    """Do not follow links, including links at the version and game levels."""
    if not archive.exists():
        return
    for version in archive.iterdir():
        if not version.name.startswith("V") or version.is_symlink() or not version.is_dir():
            continue
        for game in version.iterdir():
            if game.is_symlink() or not game.is_dir():
                continue
            for run in game.iterdir():
                if not run.is_symlink() and run.is_dir() and any(
                        (run / name).exists() for name in ("TestTask.md", "TestReport.md")):
                    yield run


def scan(root, *, include_legacy):
    """Shared identity checks for the task list, scoped lookups and offline dashboard."""
    archive = root / "validation"
    check(not archive.is_symlink(), "请核对 validation 目录")
    results, skipped, legacy = [], 0, 0
    for run in run_directories(archive):
        old = bool(re.fullmatch(r"V(?:[12]\..*|3\.0\..*)", run.parent.parent.name))
        if old and not include_legacy:
            legacy += 1
            continue
        try:
            task = registration(run)
            check(task.version == run.parent.parent.name, "版本目录冲突")
            if not old:
                check(run.name.startswith(task.number + "-"), "运行目录与编号不符")
        except (OSError, ValueError):
            skipped += 1
            continue
        results.append((task, run))
    results.sort(key=lambda pair: (pair[0].day, pair[0].number), reverse=True)
    return results, skipped, legacy


def find(root, args):
    items, skipped, legacy = scan(root, include_legacy=args.action == "tasks")
    pending = args.action == "resume" or getattr(args, "pending", False)
    results = [(task, run) for task, run in items
               if matches(task, args) and not (pending and task.phase == "完成")]
    if getattr(args, "json", False):
        print(json.dumps({"tasks": [asdict(t) for t, _ in results], "skipped": skipped}, ensure_ascii=False))
        return
    if legacy and not results:
        print(f"另有 {legacy} 轮早于 V3.1 的旧档，需按原目录人工核对，不参与自动定位")
    if args.action == "tasks" or len(results) != 1 or skipped:
        for task, _ in results:
            print(task.label())
        if skipped:
            print(f"另有 {skipped} 轮登记异常或格式不兼容，需指定原目录核对")
        if not results:
            print("没有匹配的测试任务")
    if args.action == "tasks":
        return
    check(not skipped, "无法唯一定位，存在异常登记，请指定原目录核对")
    check(len(results) == 1, "无法唯一定位，请指定运行编号或原目录，不按最新时间猜选")
    task, run = results[0]
    check(task.phase != "待核实", "报告进度待核实，请先核对原目录")
    check(task == registration(run), "登记发生变化，请重新查询任务")
    return run, task


def issue_counts(text):
    """New issues only. Keep incomplete headings visible during testing."""
    issues = {}
    for block in re.split(r"(?m)^##\s+", text)[1:]:
        title, _, body = block.partition("\n")
        if not title.startswith("BUG") or title.startswith("BUG-{{"):
            continue
        code = re.match(r"(BUG-[0-9]+)\b", title)
        check(code and code[1] not in issues, "缺陷编号错误或重复，请核对本轮清单")
        levels = [row[1] for row in rows(body) if len(row) == 2 and row[0] == "严重程度"]
        match = re.match(r"P[0-3]\b", levels[0]) if len(levels) == 1 else None
        issues[code[1]] = match[0] if match else "待定级"
    return issues


def restriction(task):
    notes = task.get("本轮重点与限制", "")
    for tag, action in (
        ("停止实测", "停止账号实测，保留现场，人工核实前不得恢复"),
        ("暂停广告内购", "暂停广告和内购，先核实未决结果及账号保护，不自动解除"),
        ("需协助", "核实授权、环境或前置，说明需人工处理的具体事项"),
        ("等待条件", "先查其他允许项，到期核实原条件，不自动重放"),
    ):
        if "【" + tag + "】" in notes:
            return tag, action
    return None


def restrictions(task):
    item = restriction(task)
    if item:
        print("限制 ·", item[0], "·", item[1])
    return bool(item)
