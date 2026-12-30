"""Create a new round using the seven record templates, preserving the archive layout."""
from __future__ import annotations

import json
import math
import os
import platform
import re
import uuid
from datetime import datetime, timedelta, timezone

from scripts.paths import ROOT, RECORDS, TEMPLATES, VALIDATION
from scripts.testing.preflight import preflight, print_preflight
from scripts.testing.records import check, fields, load_run, need, read, slug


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
    archive = VALIDATION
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
    from scripts.memory.review_strategy import snapshot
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
    prefix = os.path.relpath(ROOT, run).replace(os.sep, "/")
    for path in TEMPLATES.glob("*.md"):
        content = read(path.parent, path.name)
        if path.name == "TestReport.md":
            content = content.replace("validation/{{Prompt版本}}/{{游戏名}}/{{运行编号}}-{{机器标识}}/",
                                      run.relative_to(ROOT).as_posix() + "/")
            if not first:
                content = re.sub(r"(?ms)^专项回归保留下表.*?(?=^## 覆盖与缺陷统计)", "", content)
        if path.name == "BugList.md" and not first:
            content = content.partition("## 历史缺陷回归")[0].rstrip() + "\n"
        content = re.sub(r"\{\{(.*?)\}\}", lambda m: values.get(m[1].split("，")[0], m[0]), content)
        for folder in ("prompts", "scripts"):
            content = content.replace(f"](../../{folder}/", f"]({prefix}/{folder}/")
        files[path.name] = content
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
