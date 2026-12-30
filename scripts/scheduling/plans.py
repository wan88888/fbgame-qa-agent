"""Local release plans. Append edits separately from test rounds and account leases."""
from __future__ import annotations

from contextlib import closing, contextmanager
from collections import Counter
from datetime import date, datetime, timedelta
import json
import re
import sqlite3
import sys
from urllib.parse import unquote, urlsplit

from scripts.testing.records import check, clean

STATUSES = ("待研发提测", "待测试", "测试中", "待研发修复", "待回归", "回归测试中", "待人工确认",
            "待提审", "审核中", "已上线", "拒审待处理", "测试受阻", "暂停", "取消")
PRIORITIES = ("紧急", "高", "中", "低")
VIEWS = {"all": "全部任务", "today": "今日待办", "week": "本周计划", "next": "下一款",
         "regression": "待回归", "submit": "待提审", "risk": "延期风险"}
AUTO = {"待测试", "测试中", "待回归", "回归测试中"}
ACTIONS = {
    "待研发提测": "跟进首包或补齐入口与构建", "待测试": "安排完整首轮", "测试中": "核对原轮进度",
    "待研发修复": "跟进修复构建", "待回归": "核对首轮与修复构建", "回归测试中": "复核原编号与相邻路径",
    "待人工确认": "人工核对测试范围与交付", "待提审": "核对送审材料", "审核中": "跟进平台结果",
    "已上线": "已上线", "拒审待处理": "核对拒审原因与修复安排", "测试受阻": "核实阻塞与恢复条件",
    "暂停": "等待恢复确认", "取消": "已取消", "待核对": "核对登记并指定运行编号",
    "已登记": "核对是否已开测", "待补测": "核实缺口后补测",
}


def due_date(value, today):
    value = value.strip().removesuffix("提审").strip()
    if value in ("今天", "明天", "后天"):
        return (today + timedelta(days=("今天", "明天", "后天").index(value))).isoformat()
    match = re.fullmatch(r"([本下]?)周([一二三四五六日天])", value)
    if match:
        offset = "一二三四五六日".index(match[2].replace("天", "日")) - today.weekday()
        return (today + timedelta(days=offset + (7 if match[1] == "下" else 0))).isoformat()
    check(re.fullmatch(r"\d{4}-\d{2}-\d{2}", value), "提审日请用 YYYY-MM-DD、今天、明天或周几")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise ValueError("提审日期无效") from None


def label(value):
    check(0 < len(value) <= 120 and value.isprintable() and clean(value) == value
          and not any(x in value for x in ("|", " / ", "{{", "}}", "://", "\\")), "请核对游戏名或构建，勿写入敏感信息")
    return value


def build_id(text):
    text = re.sub(r"(?i)^build\s+", "", text.strip())
    return "" if text in ("-", "待定", "待提供") else label(text)


def player(value):
    if value in ("-", "待定", "待提供"):
        return ""
    if value == "已在 Chrome 打开":
        return value
    try:
        url = urlsplit(value)
        ok = (url.scheme == "https" and url.hostname and not url.username and not url.password
              and not url.fragment and not re.search(
                  r"(?i)token|password|secret|cookie|signature|signed_request|access_key|session|auth|(?:^|[&?])sig=",
                  unquote(value))
              and not re.search(r"\s|\\", value) and value.isprintable() and len(value) <= 2048)
    except ValueError:
        ok = False
    check(ok, "请用无凭据的 HTTPS 玩家入口、已在 Chrome 打开或 -，不保存签名链接")
    return value


def parse_batch(text, now):
    plans = []
    for index, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            fields = [s.strip() for s in line.split("|")]
            check(len(fields) in (4, 5), "每行填写 游戏 | 玩家入口 | 构建 | 目标提审日 | 可选优先级")
            game, entry, build, due = fields[:4]
            priority = fields[4] if len(fields) == 5 else "中"
            check(priority in PRIORITIES, "优先级应为紧急、高、中或低")
            entry, build = player(entry), build_id(build)
            plans.append(dict(game=label(game), entry=entry, build=build, due=due_date(due, now.date()),
                              priority=priority, status="待测试" if entry and build else "待研发提测",
                              since=now.strftime("%Y%m%d-%H%M%S"), mode="完整提审", run="", baseline=""))
        except ValueError as exc:
            raise ValueError(f"第 {index} 行 · {exc}") from None
    check(plans, "未收到任务，请从标准输入提供批量登记内容")
    return plans


@contextmanager
def store(root, write=False):
    folder = root.resolve() / "validation/.planning"
    db = folder / "plans.sqlite3"
    check(folder.resolve() == folder and not db.is_symlink(), "请核对任务库路径，不可使用链接")
    if not write and not db.exists():
        yield None
        return
    if write:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    for suffix in ("-wal", "-shm", "-journal"):
        check(not db.with_name(db.name + suffix).is_symlink(), "任务库辅助文件不可使用链接")
    new = not db.exists()
    try:
        with closing(sqlite3.connect(db.as_uri() + ("?mode=rwc" if write else "?mode=ro"), uri=True)) as con:
            with con:
                if write:
                    if new:
                        db.chmod(0o600)
                    con.execute("BEGIN IMMEDIATE")
                    con.execute("CREATE TABLE IF NOT EXISTS revisions (seq INTEGER PRIMARY KEY, "
                                "task INTEGER NOT NULL, stamp TEXT NOT NULL, body TEXT NOT NULL)")
                yield con
    except sqlite3.Error as exc:
        raise ValueError("任务库不可用，请核对权限、锁或备份，未自动重建") from exc


def history(con, task_id=None):
    plans = {}
    if con is None:
        return plans
    sql = "SELECT task,stamp,body FROM revisions"
    if task_id is not None:
        sql += " WHERE task=?"
    for key, stamp, body in con.execute(sql + " ORDER BY seq", () if task_id is None else (task_id,)):
        plan = json.loads(body)
        check(isinstance(plan, dict) and all(isinstance(plan.get(k), str) for k in (
            "game", "build", "entry", "due", "priority", "status", "mode", "since", "run", "baseline"))
            and plan["status"] in STATUSES and plan["priority"] in PRIORITIES, "任务库记录不完整，请核对备份")
        plan["id"] = f"QA-{key:04d}"
        plan["history"] = plans.get(key, {}).get("history", []) + [
            dict(at=stamp, **{k: plan[k] for k in ("status", "build", "due", "priority", "run")})]
        plans[key] = plan
    return plans


def save(con, key, plan, now):
    body = {k: v for k, v in plan.items() if k not in ("id", "history")}
    con.execute("INSERT INTO revisions(task,stamp,body) VALUES(?,?,?)",
                (key, now.isoformat(timespec="seconds"), json.dumps(body, ensure_ascii=False)))


def unique(plans, new, ignore=None):
    for key, p in plans.items():
        if key != ignore and p["status"] != "取消":
            check((p["game"], p["build"]) != (new["game"], new["build"]),
                  f"游戏与构建已登记为 QA-{key:04d}，请按编号更新，整批未写入")


def add(root, text, now):
    batch = parse_batch(text, now)
    with store(root, write=True) as con:
        plans = history(con)
        first = max(plans, default=0) + 1
        for key, item in enumerate(batch, first):
            unique(plans, item)
            plans[key] = item
            save(con, key, item, now)
    for key, item in enumerate(batch, first):
        print(f"QA-{key:04d}", item["game"], item["build"] or "待定", item["due"], item["status"])


def matching(p, rounds):
    """Never select by newest file. Manual binding may explicitly identify an older round."""
    items = [r for r in rounds if (r["game"], r["build"], r["mode"]) == (p["game"], p["build"], p["mode"])]
    if p["baseline"]:
        items = [r for r in items if r.get("baseline", {}).get("number") == p["baseline"]]
    if p["run"]:
        items = [r for r in items if r["number"] == p["run"]]
    else:
        items = [r for r in items if re.fullmatch(r"\d{8}-\d{6}", r["number"]) and r["number"] >= p["since"]]
    return items


def update(root, args, now, rounds):
    check(re.fullmatch(r"QA-\d{4,10}", args.id), "请指定 QA-0001 形式的任务编号")
    key = int(args.id[3:])
    entry = player(sys.stdin.read().strip()) if args.entry else None
    with store(root, write=True) as con:
        plans = history(con)
        check(key in plans, "未找到该任务")
        old = plans[key]
        p = old.copy()
        if args.due:
            p["due"] = due_date(args.due, now.date())
        if args.priority:
            p["priority"] = args.priority
        if args.entry:
            p["entry"] = entry
        if args.build is not None:
            p["build"] = build_id(args.build)
        if args.status:
            p["status"] = args.status
        if p["build"] != old["build"]:
            check(args.status in ("待测试", "待回归", "待研发提测"), "换构建请同时指定待测试、待回归或待研发提测")
        if p["status"] in AUTO:
            check(p["entry"] and p["build"], "请先补齐构建和玩家入口")
            p["mode"] = "专项回归" if "回归" in p["status"] else "完整提审"
        if p["build"] != old["build"] or p["mode"] != old["mode"]:
            prior = matching(old, rounds)
            if p["mode"] == "专项回归" and old["mode"] == "完整提审":
                check(len(prior) <= 1, "首轮存在多条登记，请先指定原运行编号")
                p["baseline"] = prior[0]["number"] if prior else ""
            elif p["mode"] == "完整提审":
                p["baseline"] = ""
            p.update(run="", since=now.strftime("%Y%m%d-%H%M%S"))
        if args.run is not None:
            p["run"] = args.run
            check(p["run"] and len(matching(p, rounds)) == 1, "请核对运行编号、游戏、构建、测试类型与原首轮")
        check(p != old, "没有需要更新的字段")
        if p["status"] != "取消":
            unique(plans, p, key)
        save(con, key, p, now)
    print("已更新", args.id, p["game"], p["due"], p["status"])


def effective(p, r, conflict):
    state = p["status"]
    if state not in AUTO:
        return state
    if conflict:
        return "待核对"
    if not r:
        return state
    if r["limit"]:
        return "测试受阻"
    if r["phase"] == "已登记":
        return state if state in ("测试中", "回归测试中") else "已登记"
    if r["phase"] == "待核实":
        return "待核对"
    if r["phase"] == "阶段性":
        return "待补测"
    if r["verdict"] == "FAIL" or (r["regression"] or {}).get("仍复现"):
        return "待研发修复"
    if r["verdict"] == "INCONCLUSIVE":
        return "待补测"
    if (r["verdict"] != "PASS" or not r["cases"] or not r["issues"]
            or r["issues"]["P0"] or r["issues"]["P1"] or r["cases"]["FAIL"]
            or (r["mode"] == "专项回归" and not r["regression"])):
        return "待核对"
    if (r["cases"]["BLOCKED"] or r["cases"]["NOT TESTED"] or
            any((r["regression"] or {}).get(k) for k in ("本轮未复现", "阻塞"))):
        return "待补测"
    return "待人工确认"


def project(p, rounds, today):
    candidates = matching(p, rounds)
    conflict = len(candidates) > 1 or (bool(p["run"]) and not candidates)
    r = candidates[0] if len(candidates) == 1 else None
    state = effective(p, r, conflict)
    delta = (date.fromisoformat(p["due"]) - today).days
    submitted = state in ("审核中", "已上线", "取消")
    urgent = state in ("测试受阻", "拒审待处理", "待核对") or bool(r and r["limit"])
    risk = "" if submitted else ("已逾期" if delta < 0 else "今日到期" if delta == 0 else
                                 "临近提审" if delta == 1 else "受阻风险" if urgent else "")
    level = PRIORITIES.index(p["priority"])
    if not submitted:
        level = min(level, 0 if delta <= 0 else 1 if delta == 1 or urgent else 3)
    if not submitted and r and r["issues"] and r["issues"]["P0"]:
        level = 0
    hold = "停止实测" if any(item["limit"] == "停止实测" for item in candidates) else (r["limit"] if r else None)
    action = ACTIONS[state]
    if hold and not submitted:
        action = hold + " · 核实限制"
    if conflict and not submitted:
        action = ACTIONS["待核对"]
    views = ["all"]
    if 0 <= delta + today.weekday() < 7:
        views.append("week")
    if risk:
        views.append("risk")
    if state in ("待回归", "回归测试中") or (p["mode"] == "专项回归" and state in ("待补测", "已登记")):
        views.append("regression")
    if state == "待提审":
        views.append("submit")
    if state not in ("已上线", "取消", "暂停") and (delta <= 1 or state not in ("待研发提测", "审核中")):
        views.append("today")
    if state in ("待测试", "待回归", "测试中", "回归测试中", "已登记", "待补测") and not conflict and not hold:
        views.append("candidate")
    public = {k: p[k] for k in ("id", "game", "build", "due", "priority", "status", "mode", "baseline", "history")}
    return dict(**public, ready=bool(p["entry"] and p["build"]), state=state, risk=risk,
                level=PRIORITIES[level], action=action, conflict=conflict, views=views,
                number=r["number"] if r else None, limit=hold, verdict=r["verdict"] if r else None)


def schedule(root, rounds, today):
    with store(root) as con:
        items = [project(p, rounds, today) for p in history(con).values()]
    items.sort(key=lambda p: (p["state"] in ("已上线", "取消", "审核中", "暂停"),
                              PRIORITIES.index(p["level"]), p["due"], p["id"]))
    holds = [p["id"] for p in items if p["limit"] == "停止实测" and p["state"] not in ("已上线", "取消")]
    if not holds:
        # Prefer an already registered round over starting a second game.
        for p in sorted(items, key=lambda item: item["state"] not in ("测试中", "回归测试中")):
            if "candidate" in p["views"]:
                p["views"].append("next")
                break
    return dict(items=items, holds=holds, views=VIEWS)


def configure(commands):
    plan = commands.add_parser("plan", help="本机任务排期与提审状态，不启动游戏")
    actions = plan.add_subparsers(dest="operation", required=True)
    actions.add_parser("add", help="从标准输入批量登记，每行 游戏 | 入口 | 构建 | 提审日 | 可选优先级")
    edit = actions.add_parser("update", help="按任务编号更新，提审与上线状态需明确确认")
    edit.add_argument("id")
    edit.add_argument("--status", choices=STATUSES)
    edit.add_argument("--entry", action="store_true", help="从标准输入更新玩家入口")
    edit.add_argument("--build")
    edit.add_argument("--due")
    edit.add_argument("--priority", choices=PRIORITIES)
    edit.add_argument("--run", help="绑定唯一匹配的运行编号")
    actions.add_parser("inputs", help="明确指定任务开测时在本机取回三项输入，不写入看板").add_argument("id")
    actions.add_parser("weekly", help="汇总本周目标提审计划和本周登记的实际测试轮次")
    listing = actions.add_parser("list", help="只读查看排期和风险")
    listing.add_argument("--view", choices=VIEWS, default="all")
    listing.add_argument("--json", action="store_true")


def weekly(data, today):
    monday = today - timedelta(days=today.weekday())
    sunday = monday + timedelta(days=6)
    due = [p for p in data["plan"]["items"] if "week" in p["views"]]
    runs = [r for r in data["rounds"] if monday.isoformat() <= r["day"] <= sunday.isoformat()]
    print("QA 测试周报", monday, "至", sunday)
    print(f"本周目标提审 {len(due)} 项（含取消），当前状态按本次快照统计")
    for state, count in Counter(p["state"] for p in due).items():
        print(state, count)
    for p in due:
        print(p["id"], p["game"], p["due"], p["state"], p["risk"], p["action"])
    print(f"本周登记测试 {len(set(r['game'] for r in runs))} 款、{len(runs)} 轮")
    for mode in ("完整提审", "专项回归"):
        group = [r for r in runs if r["mode"] == mode]
        known = [r["issues"] for r in group if r["issues"]]
        severe = sum(t["P0"] + t["P1"] for t in known) if known else "未统计"
        print(mode, len(group), "轮，报告完成", sum(r["phase"] == "完成" for r in group),
              "轮，新增 P0/P1", severe, f"（有效统计 {len(known)}/{len(group)} 轮）")
    print("全库另有", data["skipped"], "个目录待核对。未统计真实平台审批量，不读研发自检。")


def execute(root, args):
    from scripts.reporting.dashboard import dashboard, snapshot
    now = datetime.now().astimezone()
    if args.operation == "weekly":
        weekly(snapshot(root), now.date())
        return
    if args.operation == "inputs":
        check(re.fullmatch(r"QA-\d{4,10}", args.id), "请核对任务编号")
        key = int(args.id[3:])
        with store(root) as con:
            p = history(con, key).get(key)
        check(p and p["entry"] and p["build"], "请核对任务编号及开测输入")
        print(json.dumps({k: p[k] for k in ("game", "entry", "build", "mode")}, ensure_ascii=False))
        return
    if args.operation == "add":
        add(root, sys.stdin.read(), now)
    elif args.operation == "update":
        update(root, args, now, snapshot(root)["rounds"])
    else:
        plan = snapshot(root)["plan"]
        items = [p for p in plan["items"] if args.view in p["views"]]
        if args.json:
            print(json.dumps(dict(items=items, holds=plan["holds"]), ensure_ascii=False))
            return
        print(VIEWS[args.view], now.date(), f"共 {len(items)} 项")
        if plan["holds"]:
            print("先核实停止实测限制", "、".join(plan["holds"]), "未推荐下一款")
        for p in items:
            print(" · ".join(filter(None, (p["id"], p["game"], p["build"] or "待定", p["due"],
                                           p["level"], p["state"], p["risk"], p["action"], p["number"]))))
        print("仅供安排顺序，不授予账号名额，不启动或恢复游戏。")
        return
    try:
        dashboard(root, json_only=False)
    except (ValueError, OSError) as exc:
        raise ValueError(f"任务已保存，看板更新失败，请单独更新看板。{exc}") from exc
