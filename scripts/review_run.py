"""玩家页测试 · 登记、任务查询、进度和续测。常用说法见 help。"""
from __future__ import annotations

import argparse
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import review_state as state
import review_schedule as scheduling
import review_tasks as tasks
from build_repair_pack import BUG, LEVELS, STATES as REGRESSION_STATES, MIME, check, fields, load_run, need, read, rows, slug

ROOT = Path(__file__).resolve().parents[1]
STATES = ("PASS", "FAIL", "BLOCKED", "NOT TESTED", "N/A")
SOURCES = ("常规", "专项", "现场", "回归")
RECORDS = {"TestTask.md", "FeatureList.md", "TestCases.md", "ReviewChecklist.md",
           "BugList.md", "TestReport.md", "PromptValidation.md"}
MODES = {"enhanced": "增强", "single": "单帧", "observe-only": "只观察", "blocked": "阻塞"}
LOCAL_RESULTS = {
    "Python": ("可用", "版本过低"), "七份记录": ("已生成",), "Evidence": ("可写", "不可写"),
    "截图解码工具": ("Pillow", "magick", "sips", "未找到"),
    "辅助模块": ("可读", "缺失或不可读"),
    "终端 Node": ("未找到", "余量不足", "探测超时", "无法启动", "内置依赖可用", "内置依赖未通过"),
}


def terminal_node(stop):
    """Check only Node's built-ins, never attach to a browser or open the live lock table."""
    node = shutil.which("node")
    if not node:
        return "未找到"
    if stop is not None and (stop - datetime.now(timezone.utc)).total_seconds() < 1:
        return "余量不足"
    probe = """
        import { DatabaseSync } from 'node:sqlite'
        import { randomUUID } from 'node:crypto'
        const db = new DatabaseSync(':memory:')
        db.prepare('SELECT 1').get()
        db.close()
    """
    try:
        result = subprocess.run(
            [node, "--input-type=module", "-e", probe],
            env={k: v for k, v in os.environ.items() if k != "NODE_OPTIONS"},
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=1, check=False,
        )
    except subprocess.TimeoutExpired:
        return "探测超时"
    except OSError:
        return "无法启动"
    return "内置依赖可用" if result.returncode == 0 else "内置依赖未通过"


def preflight(run, stop):
    """Local startup checks are diagnostic. Only the desktop session can verify tab ownership."""
    try:
        directory = run / "Evidence" if run else ROOT / "validation"
        if directory.is_symlink():
            raise OSError("拒绝写入链接目录")
        if not run and not directory.exists():
            directory = ROOT
        with tempfile.TemporaryFile(dir=directory) as probe:
            probe.write(b"qa")
            probe.flush()
        evidence = "可写"
    except OSError:
        evidence = "不可写"
    try:
        source = read(ROOT / "scripts", "tab_leases.mjs")
        modules = all(api in source for api in ("export function queueGame(", "export function status(",
                                                "export function reviewHold(", "export function confirmExit("))
    except (OSError, ValueError):
        modules = False
    try:
        from PIL import Image  # noqa: F401 - same import as build_repair_pack.check_image
        decoder = "Pillow"
    except (ImportError, OSError):
        decoder = next((exe for exe in ("magick", "sips") if shutil.which(exe)), "未找到")
    checks = {
        "Python": "可用" if sys.version_info >= (3, 9) else "版本过低",
        "Evidence": evidence, "截图解码工具": decoder,
        "辅助模块": "可读" if modules else "缺失或不可读", "终端 Node": terminal_node(stop),
    }
    if run:
        checks["七份记录"] = "已生成"
    return checks


def print_preflight(checks):
    print("本地自检 · " + " · ".join(f"{key} {checks[key]}" for key in LOCAL_RESULTS))
    if checks["截图解码工具"] == "未找到" or checks["Evidence"] != "可写":
        print("请先核实取证和打包能力，不能省略截图校验或交付复核")


def deadlines(epoch, minutes):
    start = datetime.fromtimestamp(epoch, timezone.utc)
    if minutes is None:
        return start.astimezone(), None, None
    check(math.isfinite(minutes) and minutes > 0, "时限必须为正数")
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
    start, stop, end = deadlines(args.start, args.minutes)
    limit = "默认不限时" if args.minutes is None else f"{args.minutes:g} 分钟（用户指定）"
    timing = f"{limit} · 开始 {start.isoformat(timespec='seconds')}"
    if stop is not None:
        timing += f" · 停止实测 {stop.isoformat(timespec='seconds')} · 交付截止 {end.isoformat(timespec='seconds')}"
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
    from review_strategy import snapshot
    check(not (first and args.arm), "专项回归不能作为排序对照")
    values = {
        "本轮探索策略": "专项回归" if first else snapshot(args.arm),
        "游戏名": game, "Prompt版本": version, "匿名编号": sample, "运行编号": number,
        "机器标识": machine, "规范文件": "prompts/ReviewPrompt.md", "YYYY-MM-DD": str(start.date()),
        "完整提审 或 专项回归": mode, "完整探索、专项回归或盲测": mode,
        "开始时间与计时规则": timing, "总时限": limit,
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
        files[path.name] = re.sub(r"\]\(\.\./(prompts|scripts)/", r"](../../../../\1/", content)
    check(files.keys() == RECORDS, "请核对七份模板")
    run.mkdir(parents=True, exist_ok=False)
    (run / "Evidence").mkdir()
    for name, content in files.items():
        (run / name).write_text(content, encoding="utf-8")
    print(run.relative_to(ROOT), mode, sample, timing, sep="\n")
    checks = preflight(run, stop)
    print_preflight(checks)
    print("仅完成本地登记，未取得开测资格。打开或绑定游戏前按 scripts/parallel.md 调用 queueGame，"
          "确认排到且前一游戏已退出。账号保护跨游戏累计，协调不可用时安全降级，禁止开页与输入")
    try:
        (run / "preflight.json").write_text(json.dumps(checks, ensure_ascii=False, indent=2) + "\n",
                                            encoding="utf-8")
    except OSError:
        print("无法归档自检结果，沿用原运行目录和起点，人工注明缺口")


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


def regression_progress(run, task, cases, *, compact=False, output=None, resume=False, completed=False):
    """List gaps while the regression table is still being filled in. Never accept a fix."""
    emit = print if output != "json" else lambda *args: None
    candidates = []
    ref = task.get("首轮目录", "")
    if not ref or ref == "不适用" or "{{" in ref:
        check(not output, "未登记首轮目录，请核对原编号")
        emit("未登记首轮目录，请核对原编号")
        return
    first = load_run((run / ref).resolve())
    check(
        first.mode == "完整提审"
        and first.root != run.resolve()
        and task.get("游戏名、运行编号", "").split(" / ", 1)[0] == first.game
        and task.get("首轮运行编号") == first.number
        and task.get("原构建") == first.build,
        "请核对首轮游戏、运行编号和原构建",
    )
    entries = defaultdict(list)
    for block in re.split(r"(?m)^## ", read(run, "BugList.md"))[1:]:
        if not block.startswith("历史缺陷回归"):
            continue
        for row in rows(block):
            if row[0].startswith(("原 BUG", "---", "{{")):
                continue
            match = re.match(BUG + r"\b", row[0])
            if not match:
                emit("回归表存在无法识别的原编号，请核对")
                continue
            entries[match[0]].append(row)
    emit("首轮原缺陷", len(first.issues), "项，按表检查缺口，证据仍须逐项复核")
    results = Counter()

    def pending(code, reason):
        emit(reason, code)
        candidates.append({"target": code, "reason": reason, "goal": "按原触发、正常及相邻路径核对本轮证据"})

    for code, data in sorted(first.issues.items(), key=lambda item: item[1]["level"]):
        found = entries.get(code, [])
        if len(found) != 1:
            pending(code, "重复原编号" if found else "待验收")
            continue
        row = found[0]
        if (
            len(row) != 7
            or any(not cell or "{{" in cell for cell in row)
            or not re.search(r"\b" + data["level"] + r"\b", row[0])
            or not (row[4] in REGRESSION_STATES or re.fullmatch(r"已验证修复（.+）", row[4]))
        ):
            pending(code, "待补全或核对")
            continue
        results[row[4].split("（")[0]] += 1
        if row[4] == "阻塞":
            emit("阻塞待回访", code)
        elif row[4].startswith("已验证修复"):
            label, gaps = fixed_case_gaps(row, cases)
            if label:
                candidates.append(
                    {"target": code, "reason": label, "goal": "核实本轮关联用例，不自动关闭原编号"}
                )
                emit(f"{label} {code} {'、'.join(gaps)}".rstrip())
    for code in entries.keys() - first.issues.keys():
        emit("非首轮原编号", code)
    report = scheduling.decide(
        run, task, cases, {}, candidates, resume=resume, completed=completed, originals=set(first.issues)
    )
    if output == "json":
        print(json.dumps(report, ensure_ascii=False))
        return
    scheduling.show(report, compact=compact, resume=resume, regression=True, details=bool(output))
    if compact or report["hold"] or output:
        emit("回归表已登记 ·", " · ".join(f"{key} {results[key]}" for key in REGRESSION_STATES))
        emit("核对原编号的触发、正常及相邻路径证据和阻塞条件")
        return
    from review_memory import suggest

    # Use only the registered defects, never an unrestricted full-game feature scan.
    suggest(
        [
            (code, item["title"] + " " + item["data"].get("模块", ""), 0, set())
            for code, item in first.issues.items()
        ]
    )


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
    from review_memory import TAG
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


def candidate_steps(signals, groups, methods):
    """Rank current gaps. Nothing here is permission to operate the player."""
    available = {code for code, _, _, _ in signals}
    goals = (
        ("结果未知", "停止输入，先核实原操作和当前页面，重新定位前不得重放"),
        ("一次性", "先留初值和触发条件，再核对最终读数与下一步"),
        ("收支不符", "对照相邻读数和原始证据，排除其他收支与显示延迟，勿重复扣发"),
        ("收支缺基数", "查原证据补同一操作前的读数，不从未知值推算"),
        ("待复核", "核对异常前提与正常对照，排除干扰后再判定"),
        ("失败待核对归因或关联", "先看原证据，核实异常与缺陷编号"),
        ("PASS 待补实际结果或证据", "回查实际结果与证据，缺样本时保留缺口"),
        ("路径缺证", "先查原路径结果与 TC 证据，未核实前不重复操作"),
        ("回访条件已到", "核实入口是否已开放，确认后更新标签并验证实际效果"),
        ("可回访", "确认条件已满足，复走原停点并核对后续操作"),
        ("待测路径", "核对当前起点和条件，优先补未验证分支，勿重放旧操作"),
        ("NOT TESTED", "核对该用例前置与判据，只在条件满足后验证"),
        ("未见可判定用例", "先验证正常路径和可观察结果，再只改变一个条件"),
        ("核对同行是否已有正常对照", "复用有依据的正常样本，核对唯一变化"),
        ("检查是否还需边界或冲突对照", "核实是否有未覆盖的边界或跨入口冲突"),
    )
    for reason, goal in goals:
        pending = [
            c
            for c in groups[reason]
            if c.startswith(("TC-", "S-")) or c in available or reason == "回访条件已到"
        ]
        if not pending:
            continue
        method = next((m for m in methods if m["context"] in pending), None)
        if method:
            pending.remove(method["context"])
            pending.insert(0, method["context"])
        for target in pending:
            hint = f" · 可对照 {method['id']}" if method and target == method["context"] else ""
            yield {"target": target, "reason": reason, "goal": goal + hint}


def plan(
    run, task, cases, snapshot, signals, groups, *, compact=False, output=None, resume=False, completed=False
):
    import review_memory as memory
    import review_strategy as strategy

    methods = []
    notice = ""
    label = task.get("探索策略", "默认")
    try:
        entries = memory.catalog()
        default = memory.ranked(entries, signals, 5)
        methods = default
        code = strategy.preferred(label, entries)
        if code:
            methods = memory.ranked(entries, signals, 5, code)
            if methods != default:
                notice = f"同级建议提前 {code} · 实际据此改变顺序且已取证时在证据列注明"
    except (ValueError, OSError):
        notice = "策略或索引不可用，按默认排序或原场景手工查漏"
    blocked = set(groups["受阻"]) | set(groups["待解锁"])
    groups["NOT TESTED"] = [
        tc for tc in groups["NOT TESTED"] if not blocked.intersection(re.findall(r"F-[0-9]+", cases[tc][2]))
    ]
    report = scheduling.decide(
        run,
        task,
        cases,
        snapshot,
        candidate_steps(signals, groups, methods),
        blocked_features=set(groups["受阻"] + groups["待解锁"]),
        resume=resume,
        completed=completed,
    )
    if output == "json":
        print(json.dumps(report, ensure_ascii=False))
        return
    if not report["hold"] and notice:
        print(notice)
    if groups["结果未知"] and not compact and not resume and not output and not report["limits"]:
        print("建议下一步 ·", groups["结果未知"][0], "· 结果未知 · 停止输入，先核实原操作")
    scheduling.show(report, compact=compact, resume=resume, details=bool(output))
    if methods and not compact and not report["hold"] and not output:
        memory.display(methods)


def case_gaps(cases, groups):
    for code, row in cases.items():
        status = row[7]
        if status == "PASS" and not has_pass_record(row):
            groups["PASS 待补实际结果或证据"].append(code)
        elif status == "FAIL" and not re.search(r"(?<![A-Za-z0-9])BUG-\d+", row[2] + " " + row[8]):
            groups["失败待核对归因或关联"].append(code)
        elif status in ("BLOCKED", "NOT TESTED"):
            groups[status].append(code)


def explore(run, *, resume=False, game=None, build=None, output=None, completed=False):
    """Keep first-round exploration blind. Only regressions use the registered baseline."""
    task = fields(read(run, "TestTask.md"))
    mode = task.get("测试类型")
    check(mode in ("完整提审", "专项回归"), "请核对测试类型")
    groups = defaultdict(list)
    case_text = read(run, "TestCases.md")
    cases = case_rows(case_text)
    restricted = tasks.restrictions(task) if output != "json" else False
    if output:
        state.identity(run, task, read(run, "FeatureList.md") if mode == "完整提审" else None, case_text)
    if resume:
        state.resume(run, task, case_text, game, build)
    case_gaps(cases, groups)

    def show(label):
        if groups[label]:
            print(label, "、".join(groups[label]))

    if mode == "专项回归":
        if output != "json":
            print("专项回归仅核对原编号、正常对照及相邻路径")
        regression_progress(
            run, task, cases, compact=restricted, output=output, resume=resume, completed=completed
        )
        if output:
            return
        for label in ("失败待核对归因或关联", "PASS 待补实际结果或证据", "NOT TESTED", "BLOCKED"):
            show(label)
        return

    signals = feature_gaps(run, cases, groups)
    snapshot = state.reconstruct(run, task, cases, case_text, read(run, "FeatureList.md"))
    state.apply(snapshot, signals, groups)
    if output:
        plan(run, task, cases, snapshot, signals, groups, output=output, completed=completed)
        return
    state.show(snapshot)
    print("本轮探索线索 · 仅列编号，结合当前画面判断，不能据此放行")
    for label in (
        "一次性",
        "待复核",
        "失败待核对归因或关联",
        "可回访",
        "未见可判定用例",
        "PASS 待补实际结果或证据",
        "NOT TESTED",
        "检查是否还需边界或冲突对照",
        "核对同行是否已有正常对照",
        "待解锁",
        "受阻",
        "BLOCKED",
        "关联 TC 缺失",
        "功能清单缺编号",
    ):
        show(label)
    plan(run, task, cases, snapshot, signals, groups, resume=resume)


def sampling_summary(run):
    if (run / "preflight.json").exists():
        try:
            checks = json.loads(read(run, "preflight.json"))
            check(all(checks[key] in options for key, options in LOCAL_RESULTS.items()), "自检字段无效")
            print_preflight(checks)
        except (OSError, ValueError, KeyError, TypeError):
            print("本地自检记录不完整，请核实实际环境")
    source = run / "tab-events.jsonl"
    if not source.exists():
        print("实际操作、争用与取证方式以本轮报告为准")
        return
    counts = Counter()
    current = None
    try:
        for line in read(run, source.name).splitlines():
            event = json.loads(line)
            kind = event["event"]
            check(kind in ("preflight", "sample", "busy", "interrupted", "reserve", "verified"), "未知采样记录")
            counts[kind] += 1
            if kind == "reserve" and event.get("handoff") is True:
                counts["handoff"] += 1
            if kind == "interrupted" and event.get("pending") is True:
                counts["pending"] += 1
            if kind == "preflight":
                current = event["mode"]
                check(current in MODES, "未知桌面自检结果")
                counts[current] += 1
            if kind == "sample":
                sample_mode = event.get("mode")
                if sample_mode is not None:
                    check(sample_mode in MODES, "未知采样模式")
                    counts["单帧"] += sample_mode == "single"
                check(isinstance(event["frames"], list) and event["frames"], "没有采样帧")
                check(isinstance(event["parallel"], bool) and isinstance(event["active"], bool)
                      and isinstance(event["hints"], list), "采样字段无效")
                counts["parallel"] += bool(event["parallel"])
                counts["background"] += not event["active"]
                counts["frames"] += len(event["frames"])
                counts["gaps"] += bool(set(event["hints"]) & {
                    "sampling-gap", "sample-truncated", "slow-capture"
                })
    except (OSError, KeyError, ValueError, TypeError):
        print("采样记录不完整，请人工核实并行与取证缺口")
        return
    if current:
        print(f"桌面自检最近为{MODES[current]} · " +
              " · ".join(f"{label} {counts[key]} 次" for key, label in MODES.items()))
    else:
        print("无桌面自检记录，不能判定增强能力已启用")
    if not counts["sample"]:
        print("无采样批次，请核实本轮实际取证方式")
    if counts["单帧"]:
        print(f"单帧降级采样 {counts['单帧']} 批")
    if counts["reserve"] or counts["verified"]:
        print(f"前台独占 {counts['reserve']} 次，其中需交接 {counts['handoff']} 次，"
              f"操作前核对 {counts['verified']} 次，核对后中断 {counts['pending']} 次。"
              "不据此计算实际操作或刷新次数")
    print(f"采样 {counts['sample']} 批，共 {counts['frames']} 帧（归档数另计），"
          f"并行 {counts['parallel']} 批，后台或焦点未核 {counts['background']} 批，"
          f"采样受限 {counts['gaps']} 批，争用 {counts['busy']} 次，中断 {counts['interrupted']} 次")


def team_rows(text, mode):
    team = {}
    expected = {r[0]: r[1] for r in rows(read(ROOT / "templates", "ReviewChecklist.md"))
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


def summary(run):
    task = fields(read(run, "TestTask.md"))
    mode = task.get("测试类型")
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
    for code, row in team_rows(read(run, "ReviewChecklist.md"), mode).items():
        status = row[2]
        if status in ("PASS", "FAIL", "BLOCKED"):
            need(row[3], code + " 实测结果及证据或停点")
        if status in ("BLOCKED", "NOT TESTED", "N/A"):
            need(row[4], code + " 缺口或不适用依据")
        team[code] = status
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
    if mode == "完整提审":
        state.show(state.reconstruct(run, task, case_rows(text), text, read(run, "FeatureList.md")))
    sampling_summary(run)
    evidence = run / "Evidence"
    check(evidence.is_dir(), "缺少 Evidence 目录")
    print("归档截图", sum(p.is_file() and not p.is_symlink() and p.suffix.lower() in MIME
                      for p in evidence.rglob("*")))


def doctor():
    """Run local diagnostics without registering a test or using a browser."""
    from check_team_checks import verify
    from review_memory import catalog

    checks = preflight(None, None)
    problems = []
    for name, valid, hint in (
        ("Python", {"可用"}, "使用 Python 3.9 或更高版本"),
        ("终端 Node", {"内置依赖可用"}, "核对 Node 与 node:sqlite 支持"),
        ("Evidence", {"可写"}, "检查 validation 或其父目录的写权限"),
        ("截图解码工具", {"Pillow", "magick", "sips"}, "检查 Pillow、magick 或 sips"),
        ("辅助模块", {"可读"}, "核对 tab_leases.mjs"),
    ):
        print("本地归档位置" if name == "Evidence" else name, checks[name])
        if checks[name] not in valid:
            problems.append(hint)
    try:
        prompt = read(ROOT / "prompts", "ReviewPrompt.md")
        version = re.search(r"Prompt 版本 (V[\w.-]+)", prompt)
        check(version and prompt == read(ROOT / "prompts/archive", f"ReviewPrompt.{version[1]}.md")
              and f"export const version = '{version[1]}'" in read(ROOT / "scripts", "tab_leases.mjs"),
              "版本不一致")
        print("主规范、快照及协调模块版本一致", version[1])
    except (ValueError, OSError):
        problems.append("核对主规范、最新快照和协调模块版本")
    try:
        folder = ROOT / "templates"
        check({p.name for p in folder.glob("*.md")} == RECORDS
              and all(read(folder, name).strip() for name in RECORDS)
              and read(ROOT / "scripts", "repair_pack.html").strip()
              and read(ROOT / "scripts", "test_overview.html").count("<!-- report-data -->") == 1, "模板缺失")
        print("七份记录模板、修复包 HTML 和测试总览模板可读")
        errors = verify(read(ROOT / "references", "GameTestingChecklist.md"),
                        read(folder, "ReviewChecklist.md"))
        problems.extend(errors)
        if not errors:
            print("团队必检与历史检查已核对")
    except (ValueError, OSError):
        problems.append("检查七份记录模板、修复包 HTML、测试总览模板及团队清单")
    try:
        print("通用经验", len(catalog()), "条")
    except (ValueError, OSError):
        problems.append("运行 review_memory.py check 核对经验索引")
    print("未登记、未排队。Chrome 权限、登录、原标签与账号保护须在开测时另行核实。")
    check(not problems, "待处理 · " + " · ".join(problems))


def progress(run, registration):
    task = fields(read(run, "TestTask.md"))
    text = read(run, "TestCases.md")
    first = registration.mode == "完整提审"
    features = read(run, "FeatureList.md") if first else None
    state.identity(run, task, features, text)
    cases = case_rows(text)
    bugs = read(run, "BugList.md")
    checklist = read(run, "ReviewChecklist.md") if first else None
    for record, title in ((bugs, "缺陷清单"), (checklist, "提审审核检查表")):
        if record is not None:
            prefix = f"# {registration.game} · {title}\n\n运行编号 {registration.number} · Prompt {registration.version}\n"
            check(record.startswith(prefix), f"{title}与本轮登记不符")
    issues = tasks.issue_counts(bugs)
    groups = defaultdict(list)
    case_gaps(cases, groups)
    tasks.restrictions(task)
    print("只读记录 · 不代表实时画面、放行结论或操作授权")
    done = sum(row[7] in ("PASS", "FAIL") for row in cases.values())
    print(f"TC 有判定 {done}/{len(cases)}（含全部登记） · 有结果和依据字段 {sum(map(state.has_result, cases.values()))}")
    for label in ("BLOCKED", "NOT TESTED", "失败待核对归因或关联", "PASS 待补实际结果或证据"):
        if groups[label]:
            print(label, "、".join(groups[label]))
    levels = Counter(issues.values())
    print("本轮新增已登记", len(issues), "·", " · ".join(f"{k} {levels[k]}" for k in (*LEVELS, "待定级")))
    if groups["BLOCKED"]:
        print("用例受阻 · 核对原 TC 的停点与补验条件")
    if not first:
        regression_progress(run, task, cases, compact=True, completed=registration.phase == "完成")
        return
    team = team_rows(checklist, registration.mode)
    judged = sum(row[2] in ("PASS", "FAIL") for row in team.values())
    print(f"团队必检有判定 {judged}/{len(team)} · 受阻、未测和不适用分列")
    for label in ("FAIL", "BLOCKED", "NOT TESTED", "N/A"):
        ids = [key for key, row in team.items() if row[2] == label]
        if ids:
            print("必检", label, "、".join(ids))
    signals = feature_gaps(run, cases, groups)
    snapshot = state.reconstruct(run, task, cases, text, features)
    state.apply(snapshot, signals, groups)
    print(f"现场功能关联有依据用例 {snapshot['linked_features']}/{snapshot['features']} · 仅计已登记功能")
    print("最近记录", snapshot["page"] or "位置未核实", "·", state.overview(snapshot))
    for reason in ("结果未知", "收支不符", "路径缺证", "受阻", "待解锁", "回访条件已到",
                   "回访条件未到", "回访缺读数", "待测路径", "未见可判定用例"):
        if groups[reason]:
            print(reason, "、".join(groups[reason]))
    if groups["结果未知"]:
        print("必须停止输入 · 先核实原操作、账号保护和当前画面，不得重放")
    plan(run, task, cases, snapshot, signals, groups, compact=True, completed=registration.phase == "完成")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    guide = commands.add_parser("help", help="常用指令或查询一句话的用法，不执行任务")
    guide.add_argument("phrase", nargs="?")
    commands.add_parser("doctor", help="独立检查本地环境，不登记、不排队")
    listing = commands.add_parser("tasks", help="查看本地测试任务")
    tasks.selectors(listing)
    listing.add_argument("--open", action="store_true", dest="pending", help="排除报告已完成的轮次")
    listing.add_argument("--json", action="store_true")
    card = commands.add_parser("progress", help="只读本轮进度，省略目录时按登记唯一定位")
    card.add_argument("run", nargs="?", type=Path)
    tasks.selectors(card)
    new = commands.add_parser("start", help="登记新轮次")
    new.add_argument("--start", type=int, required=True, help="三项齐备时读取的 Unix 秒")
    new.add_argument("--game", required=True)
    new.add_argument("--build", required=True)
    new.add_argument("--minutes", type=float, help="默认不限时，仅用户指定总时长时填写")
    new.add_argument("--baseline", type=Path, help="仅专项回归，填写已确定的首轮目录")
    new.add_argument("--sample")
    experiment = new.add_mutually_exclusive_group()
    experiment.add_argument("--control", dest="arm", action="store_const", const="对照", help="排序试验的独立对照首轮")
    experiment.add_argument("--trial", dest="arm", action="store_const", const="试用", help="排序试验的独立试用首轮")
    commands.add_parser("summary", help="只读计数").add_argument("run", type=Path)
    commands.add_parser("explore", help="只读本轮探索缺口").add_argument("run", type=Path)
    graph = commands.add_parser("state", help="只读重建本轮状态、路径和资源变化")
    graph.add_argument("run", type=Path)
    output = graph.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true")
    output.add_argument("--mermaid", action="store_true", help="仅输出实见页面及跳转图")
    resume = commands.add_parser("resume", help="核实原轮登记并列出续测停点，不取得账号名额")
    resume.add_argument("run", nargs="?", type=Path, help="原轮目录，省略时只匹配未完成任务")
    tasks.selectors(resume)
    schedule = commands.add_parser("schedule", help="查看本轮调度、回访与恢复限制")
    schedule.add_argument("run", nargs="?", type=Path)
    tasks.selectors(schedule)
    schedule.add_argument("--json", action="store_true")
    checkpoint = commands.add_parser("checkpoint", help="记录关键停点、异常或已核实的恢复结果")
    checkpoint.add_argument("run", type=Path)
    kind = checkpoint.add_mutually_exclusive_group()
    kind.add_argument("--stage", choices=scheduling.STAGES)
    kind.add_argument("--incident", choices=scheduling.INCIDENTS)
    kind.add_argument("--observe", help="补记原加载异常 E 编号的最新连续观察时长")
    kind.add_argument("--resolve", help="原异常 E 编号")
    checkpoint.add_argument("--result", choices=("已恢复", "未恢复"))
    checkpoint.add_argument("--verified", action="store_true", help="仅记录已经完成的人工复核，不解除账号保护")
    checkpoint.add_argument("--seconds", type=float, default=0, help="加载持续 0% 的有效连续观察秒数")
    checkpoint.add_argument("--tc", help="本轮关联用例编号")
    args = parser.parse_args()
    try:
        if args.action == "help":
            tasks.help_menu(args.phrase)
        elif args.action == "doctor":
            doctor()
        elif args.action == "tasks":
            tasks.find(ROOT, args)
        elif args.action == "checkpoint":
            run = args.run.resolve()
            registration = tasks.registration(run)
            task = fields(read(run, "TestTask.md"))
            check(f"\n本轮规范 {registration.version} · " in read(run, "TestTask.md"), "本轮规范与报告不符")
            text = read(run, "TestCases.md")
            features = read(run, "FeatureList.md") if registration.mode == "完整提审" else None
            state.identity(run, task, features, text)
            cases = case_rows(text)
            snapshot = state.reconstruct(run, task, cases, text, features) if features is not None else {}
            scheduling.save(run, task, cases, snapshot, args)
        elif args.action in ("resume", "progress", "schedule"):
            if args.run:
                run, registration = args.run, tasks.registration(args.run)
            else:
                run, registration = tasks.find(ROOT, args)
            check(f"\n本轮规范 {registration.version} · " in read(run, "TestTask.md"), "本轮规范与报告不符")
            check(tasks.matches(registration, args), "游戏或构建不符，请核对运行编号、日期和测试类型")
            if not getattr(args, "json", False):
                print(registration.label())
            if args.action == "schedule":
                explore(run, output="json" if args.json else "text", completed=registration.phase == "完成")
            elif args.action == "resume":
                explore(run, resume=True, game=registration.game, build=registration.build)
            else:
                progress(run, registration)
        elif args.action == "start":
            create(args)
        elif args.action == "state":
            task = fields(read(args.run, "TestTask.md"))
            check(task.get("测试类型") == "完整提审", "状态图仅用于完整首轮，专项回归按原编号核实")
            text = read(args.run, "TestCases.md")
            snapshot = state.reconstruct(args.run, task, case_rows(text), text, read(args.run, "FeatureList.md"))
            if args.json:
                print(json.dumps(snapshot, ensure_ascii=False, indent=2))
            elif args.mermaid:
                state.mermaid(snapshot)
            else:
                state.show(snapshot, graph=True)
        elif args.action == "explore":
            explore(args.run)
        else:
            summary(args.run)
    except (OSError, ValueError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
