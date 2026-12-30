"""同一轮的调度、断点与恢复记录。不读取账号协调表，不操作游戏。"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
import time
from datetime import datetime
from pathlib import Path

from scripts.testing import review_state as state
from scripts.testing.records import check, fields, read

JOURNAL = "checkpoints.json"
STAGES = ("停点", "回访", "中断", "现场复核", "整理")
INCIDENTS = {
    "加载0%": "重新核实首次进入或测试刷新后的同一次加载",
    "卡顿": "暂停输入，观察计时、动画与最终结果，普通卡顿不刷新",
    "遮挡": "核实遮挡来源和安全关闭入口，广告及支付按账号保护处理",
    "失焦": "停止输入，复核原标签、焦点、布局、画面和落点",
    "意外重载": "核实存档和进度差异，补定位行，不重放原动作",
    "结果未知": "停止输入，先核实原动作后果与当前画面，不得重放",
    "广告异常": "先登记账号保护并核实广告结果，未决或连续异常暂停广告和内购",
    "支付未决": "停止输入，暂停广告和内购，人工核实订单，禁止重试",
    "账号限制": "停止账号实测，保留证据，人工核实前不得恢复",
}
PROTECTED = {"账号限制", "支付未决", "广告异常"}
LIMITS = ("停止实测", "暂停广告内购", "需协助", "等待条件")


def refresh(task):
    value = task.get("已用刷新（测试 / 恢复）", "")
    return value if re.fullmatch("[01] / [01]", value) else "未核实"


def limits(task):
    return [v for v in LIMITS if f"【{v}】" in task.get("本轮重点与限制", "")]


def fingerprint(run, task):
    version = re.search(r"(?m)^本轮规范 (V[\w.-]+) · ", read(run, "TestTask.md"))
    check(version, "缺少规范版本")
    identity = [version[1]] + [
        task.get(k)
        for k in (
            "游戏名、运行编号",
            "游戏构建版本",
            "样本编号与范围",
            "测试类型",
            "首轮运行编号",
            "原构建",
            "测试计时",
        )
    ]
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def validate(events):
    check(isinstance(events, list), "断点列表格式错误")
    active = {}
    last = 0
    for index, e in enumerate(events, 1):
        check(
            isinstance(e, dict)
            and set(e)
            == {
                "id",
                "at",
                "kind",
                "parent",
                "tc",
                "seconds",
                "refresh",
                "limits",
                "state",
                "open",
                "page",
                "values",
            },
            "断点字段异常",
        )
        check(
            e["id"] == f"E-{index:03}" and type(e["at"]) is int and last <= e["at"] <= 9999999999,
            "断点顺序或时间异常",
        )
        last = e["at"]
        check(
            isinstance(e["kind"], str)
            and isinstance(e["parent"], str)
            and isinstance(e["tc"], str)
            and re.fullmatch(r"-|TC-[0-9]+", e["tc"])
            and isinstance(e["refresh"], str)
            and re.fullmatch(r"未核实|[01] / [01]", e["refresh"])
            and isinstance(e["limits"], list)
            and all(tag in LIMITS for tag in e["limits"])
            and isinstance(e["state"], str)
            and re.fullmatch(r"-|S-[0-9]+", e["state"])
            and isinstance(e["open"], list)
            and all(isinstance(tc, str) and re.fullmatch(r"TC-[0-9]+", tc) for tc in e["open"]),
            "断点编号或状态无效",
        )
        check(
            (e["page"] is None or isinstance(e["page"], str) and state.safe_label(e["page"]))
            and isinstance(e["values"], dict)
            and all(
                re.fullmatch(state.NAME, k)
                and state.safe_label(k)
                and (v is None or isinstance(v, str) and re.fullmatch(state.NUMBER, v))
                for k, v in e["values"].items()
            ),
            "断点页面或读数不合规",
        )
        kind = e["kind"]
        check(
            type(e["seconds"]) in (int, float)
            and 0 <= e["seconds"] <= 999999999
            and math.isfinite(e["seconds"])
            and (kind in ("加载0%", "复读0%") or not e["seconds"]),
            "仅加载0%登记连续观察秒数",
        )
        if kind in INCIDENTS or kind in ("中断", "现场复核"):
            for pending in active.values():
                if pending["kind"] == "加载0%":
                    pending["seconds"] = 0
        if kind == "复读0%":
            original = active.get(e["parent"])
            check(
                original
                and original["kind"] == "加载0%"
                and not original.get("failed")
                and original["tc"] == e["tc"]
                and e["seconds"] > 0,
                "只能为待核实的加载0%补记有效观察秒数",
            )
            original["seconds"] = e["seconds"]
        elif e["parent"]:
            key = e["parent"]
            check(
                key in active and kind in ("已恢复", "未恢复") and active[key]["tc"] == e["tc"],
                "异常编号不存在或已结案",
            )
            if kind == "已恢复":
                del active[key]
            else:
                check(not active[key].get("failed"), "已记录未恢复，禁止重复尝试")
                active[key]["failed"] = True
        elif kind in INCIDENTS:
            check(not any(v["kind"] == kind for v in active.values()), "同类异常未决，请先核实原事件")
            active[e["id"]] = dict(e)
        else:
            check(kind in STAGES, "无效停点类型")
    return active


def history(run, task):
    path = run / JOURNAL
    check(not path.is_symlink(), "断点不能为符号链接")
    if not path.exists():
        return [], {}
    journal = json.loads(read(run, JOURNAL))
    check(
        isinstance(journal, dict) and journal.get("round") == fingerprint(run, task), "断点与原轮身份或计时不符"
    )
    events = journal.get("events")
    check(events, "断点记录为空，请核实原文件")
    return events, validate(events)


def summary(events, active):
    incidents = [e for e in events if e["kind"] in INCIDENTS]
    failed = sum(bool(v.get("failed")) for v in active.values())
    return {
        "异常": len(incidents),
        "已恢复": len(incidents) - len(active),
        "未恢复": failed,
        "待核实": len(active) - failed,
    }


def timeline(run, task):
    events, active = history(run, task)
    started = None
    match = re.search(r"开始 (\S+)", task.get("测试计时", ""))
    if match:
        try:
            value = datetime.fromisoformat(match[1])
            if value.tzinfo:
                started = int(value.timestamp())
        except ValueError:
            pass
    return {"started": started, "events": events, "stats": summary(events, active)}


def integrity(events, task, cases, snapshot):
    gaps = []
    current = refresh(task)
    if any(
        e["refresh"] != "未核实" and (current == "未核实" or any(e["refresh"][i] > current[i] for i in (0, 4)))
        for e in events
    ):
        gaps.append("刷新累计回退，核实原登记前不得刷新")
    refs = {tc for e in events for tc in [e["tc"], *e["open"]] if tc != "-"}
    if refs - cases.keys():
        gaps.append("原断点用例缺失 " + "、".join(sorted(refs - cases.keys())))
    last = next((e["state"] for e in reversed(events) if e["state"] != "-"), None)
    sid = snapshot.get("event")
    if (
        events
        and sid
        and sid == events[-1]["state"]
        and (events[-1]["page"] != snapshot.get("page") or events[-1]["values"] != snapshot.get("values", {}))
    ):
        gaps.append("同一状态的页面或读数发生变化，核实原证据并追加定位")
    if last and (not sid or int(last[2:]) > int(sid[2:])):
        gaps.append("原断点状态缺失或回退 " + last)
    return gaps


def save(run, task, cases, snapshot, args):
    """Append on explicit checkpoint only. Serialize writers and publish atomically."""
    lock = run / ".checkpoint.lock"
    try:
        handle = lock.open("x")
    except FileExistsError:
        raise ValueError("断点正在更新，请核实写入状态") from None
    try:
        handle.close()
        events, active = history(run, task)
        kind = args.incident or args.stage or args.result or "停点"
        if args.observe is not None:
            check(args.observe in active and not args.tc, "观察须沿用原异常和用例")
            kind = "复读0%"
        check(bool(args.resolve) == bool(args.result), "恢复结果和异常编号须一起填写")
        check(not args.resolve or not (args.tc or args.incident or args.stage), "恢复沿用原异常及用例")
        check(not args.verified or (args.resolve and kind == "已恢复"), "人工复核只用于已恢复的原异常")
        tc = active[args.observe]["tc"] if args.observe else args.tc or "-"
        if args.resolve:
            check(args.resolve in active, "异常编号不存在或已结案")
            original = active[args.resolve]
            tc = original["tc"]
            if kind == "已恢复":
                check(not snapshot.get("gaps", {}).get("结果未知"), "未确认原操作，须先核实现场并补定位")
                if original["kind"] in ("意外重载", "结果未知") and task["测试类型"] == "完整提审":
                    check(
                        snapshot.get("page") and snapshot["event"] != original["state"],
                        "先核实实际页面、读数及结果，再追加新定位",
                    )
                if original["kind"] in PROTECTED:
                    check(
                        args.verified and not limits(task),
                        "须人工核实实际账号保护和原限制后登记，命令不解除保护",
                    )
        check(tc == "-" or tc in cases, "关联用例不存在")
        issues = integrity(events, task, cases, snapshot)
        check(not issues, "断点记录回退或缺失，请先核对")
        event = {
            "id": f"E-{len(events) + 1:03}",
            "at": int(time.time()),
            "kind": kind,
            "parent": args.resolve or args.observe or "",
            "tc": tc,
            "seconds": args.seconds,
            "refresh": refresh(task),
            "limits": limits(task),
            "state": snapshot.get("event") or "-",
            "page": snapshot.get("page"),
            "values": snapshot.get("values", {}),
            "open": [k for k, v in cases.items() if v[7] in ("BLOCKED", "NOT TESTED")],
        }
        events.append(event)
        validate(events)
        check(fields(read(run, "TestTask.md")) == task, "任务已变化，请重新核实")
        with tempfile.TemporaryDirectory(dir=run, prefix=".save-") as tmp:
            draft = Path(tmp) / JOURNAL
            draft.write_text(
                json.dumps({"round": fingerprint(run, task), "events": events}, ensure_ascii=False, indent=2)
                + "\n",
                encoding="utf-8",
            )
            os.replace(draft, run / JOURNAL)
        print("已保存本轮断点", event["id"], kind, "· 仅登记，不操作游戏或解除保护")
    finally:
        lock.unlink()


def advice(item, task):
    reason = item["kind"]
    if item.get("failed"):
        warning = INCIDENTS[reason] + "。" if reason in PROTECTED else ""
        return warning + "恢复未成功，保留停点与补验条件，不重复尝试"
    if reason != "加载0%":
        return INCIDENTS[reason]
    if refresh(task) == "未核实":
        return "恢复刷新次数未核实，不得刷新"
    if refresh(task).endswith("1"):
        return "已用恢复刷新，不再刷新，核实导航及恢复结果"
    if item["seconds"] <= 30:
        return "尚未超过 30 秒，保持同次前台观察，中断或进度变化须重新计时"
    return "仅当首次进入或持久化刷新后持续 0% 超过 30 秒、复读仍不可操作且前台独占通过，按规范在原标签恢复刷新一次，发出即记账"


def loop(text):
    """Flag three identical terminal cycles, including unchanged evidence and readings."""
    tail = []
    for row in state.events(text):
        if row[5] == "待测":
            continue
        if row[1] == "-" or row[5] == "未知":
            tail.clear()
        else:
            tail.append(row)
    for width in range(1, min(4, len(tail) // 3) + 1):
        recent = tail[-3 * width :]
        keys = [r[1:] for r in recent]
        if keys == keys[-width:] * 3:
            return [r[0] for r in recent]
    return []


def waiting(snapshot, cases, now):
    waits = []
    for item in snapshot.get("revisits", []):
        timers = [int(c["target"]) for c in item["conditions"] if c["name"] == "时刻"]
        waits.append((item["feature"], max(timers, default=None), item["status"], False))
    for code, row in cases.items():
        if row[7] not in ("NOT TESTED", "BLOCKED"):
            continue
        match = re.findall(r"【回访 时刻>=([0-9]{10})】", row[8])
        check(row[8].count("【回访") == len(match) <= 1, f"{code} 回访须为单个十位 Unix 秒")
        if match:
            due = int(match[0])
            waits.append(
                (code, due, "回访条件已到" if due <= now else "回访条件未到", "【连续观察】" in row[8])
            )
    result = []
    for code, due, status, continuous in waits:
        seconds = max(0, due - now) if due is not None else None
        if status == "回访条件已到":
            hint = "核实实际条件和最终结果，不能按到时判定通过"
        elif not seconds:
            hint = "核实可见读数和其他前置，不推测解锁"
        elif continuous:
            hint = "按必要判据保持连续前台观察，不切换任务"
        elif seconds <= 30:
            hint = "正常观察目标状态，结果明确即继续"
        elif seconds <= 90:
            hint = "需留在现场才继续观察，否则先做其他可测项"
        elif seconds <= 180:
            hint = "穿插不影响计时和取证的用例，再回访"
        else:
            hint = "不专门空等，收尾回访，保留未达条件和补验缺口"
        result.append(
            {"target": code, "status": status, "seconds": seconds, "continuous": continuous, "hint": hint}
        )
    return sorted(result, key=lambda w: (w["seconds"] is None, w["seconds"] or 0))


def decide(
    run,
    task,
    cases,
    snapshot,
    candidates,
    *,
    resume=False,
    completed=False,
    now=None,
    originals=None,
    blocked_features=(),
):
    now = int(time.time()) if now is None else now
    events, active = history(run, task)
    stop = integrity(events, task, cases, snapshot)
    gaps = list(stop)
    if refresh(task) == "未核实":
        gaps.append("两类刷新未核实，不得推定为零")
    if not events:
        gaps.append("无历史断点，按原轮手工核实")
    elif events[-1]["state"] != (snapshot.get("event") or "-"):
        gaps.append("记录已越过断点，核实最新位置")
    restrictions = limits(task)
    waits = waiting(snapshot, cases, now)
    blocked_cases = {
        code
        for code, row in cases.items()
        if row[7] in ("NOT TESTED", "BLOCKED")
        and set(re.findall(r"F-[0-9]+", row[2])).intersection(blocked_features)
    }
    for item in waits:
        if item["target"] in blocked_cases:
            item["status"] = "关联功能尚未核实开放"
            item["hint"] = "先核实功能入口和前置，保留用例停点"
    if originals is not None:
        for item in waits:
            tc = item["target"]
            refs = sorted(set(re.findall(r"BUG-[0-9]+", cases[tc][2])) & originals)
            item["originals"] = refs
            if not refs:
                item["hint"] = "须先核对首轮原编号，不扩展专项范围"
    if resume:
        stop = list(gaps)
    if completed:
        stop.append("报告已完成，仅复核交付与剩余限制")
    if "停止实测" in restrictions:
        stop.append("停止账号实测，等待人工核实")
    if snapshot.get("gaps", {}).get("结果未知"):
        stop.append("结果未知，停止输入，重新定位前不得重放")
    timing = task.get("测试计时", "")
    if "用户指定" in timing:
        match = re.search(r"停止实测 (\S+)", timing)
        check(match, "明确时限缺停止实测时间")
        deadline = datetime.fromisoformat(match[1])
        check(deadline.tzinfo, "停止实测时间缺时区")
        if now >= deadline.timestamp():
            stop.append("已到用户指定停止实测时间，保留缺口并收尾")
    interruption = next((e["kind"] for e in reversed(events) if e["kind"] in ("中断", "现场复核")), None)
    if interruption == "中断":
        stop.append("中断后先核实名额、焦点、实际页面及未决操作，再登记现场复核")
    if "暂停广告内购" in restrictions or "需协助" in restrictions:
        stop.append("核实限制范围，暂停受影响操作，只处理明确允许的项目")
    ordered = sorted(active.values(), key=lambda e: e["kind"] == "加载0%")
    for item in ordered:
        if stop and item["kind"] == "加载0%":
            stop.append(item["id"] + " 加载0% · 先解决停止条件，不得刷新")
        else:
            stop.append(f"{item['id']} {item['kind']} · " + advice(item, task))
    features = read(run, "FeatureList.md") if task["测试类型"] == "完整提审" else ""
    cycle = loop(features)
    if cycle:
        gaps.append("疑似重复路径 " + "、".join(cycle) + "，核实是否为必要复现，无新增依据时换目标")
    # The same wait must not reappear as a runnable test under another label.
    deferred = {w["target"] for w in waits if w["status"] != "回访条件已到"}
    deferred.update(blocked_cases)
    deferred.update(target for target, row in cases.items() if row[7] == "BLOCKED")
    due = [w for w in waits if w["status"] == "回访条件已到"]
    deferred.update(w["target"] for w in due if w["target"].startswith("TC-"))
    for w in waits:
        deferred.update(w.get("originals", []))
    queue = []
    seen = set()
    for entry in candidates:
        target = entry["target"]
        if target not in seen and target not in deferred:
            queue.append(entry)
            seen.add(target)
    for w in reversed(due):
        code = w["target"]
        if code.startswith("TC-") and code not in seen:
            start = next(
                (
                    i
                    for i, x in enumerate(queue)
                    if x["reason"]
                    in ("回访条件已到", "可回访", "待测路径", "NOT TESTED", "未见可判定用例", "待验收")
                ),
                len(queue),
            )
            for target in w.get("originals", [code]):
                if target not in seen:
                    queue.insert(
                        start, {"target": target, "reason": "回访条件已到", "goal": code + " · " + w["hint"]}
                    )
                    seen.add(target)
    if cycle:
        # Preserve evidence reviews, only postpone matching exploratory work.
        repeats = {row[1] for row in state.events(features) if row[0] in cycle}
        queue = [e for e in queue if e["target"] not in repeats or e["reason"] in ("待复核", "一次性")]
    for w in waits:
        if w["continuous"] and not stop:
            stop.append(w["target"] + " · " + w["hint"])
    soon = next((w for w in waits if w["seconds"] and w["seconds"] <= 30), None)
    if not stop and not due and soon and (not queue or queue[0]["reason"] != "一次性"):
        stop.append(soon["target"] + " · 正常观察目标状态，结果明确即继续")
    if "等待条件" in restrictions and not waits:
        stop.append("缺少回访条件，先核实原停点")
    return {
        "queue": [] if stop else queue,
        "waits": waits,
        "hold": stop,
        "checks": gaps,
        "loop": cycle,
        "recovery": summary(events, active),
        "history": [
            {key: e[key] for key in ("id", "at", "kind", "parent", "tc", "seconds")}
            for e in events
            if e["kind"] in INCIDENTS or e["parent"]
        ],
        "last": events[-1] if events else None,
        "refresh": refresh(task),
        "limits": restrictions,
    }


def show(report, *, compact=False, resume=False, regression=False, details=False):
    last = report["last"]
    if last:
        print(
            "最近断点",
            last["id"],
            datetime.fromtimestamp(last["at"]).astimezone().isoformat(timespec="seconds"),
            last["kind"],
            last["state"],
            last["page"] or "位置未核实",
            "· 断点待处理",
            "、".join(last["open"]) or "无",
        )
        print("恢复记录 ·", " · ".join(f"{k} {v}" for k, v in report["recovery"].items()))
        if details:
            for e in report["history"]:
                stamp = datetime.fromtimestamp(e["at"]).astimezone().isoformat(timespec="seconds")
                parent = "对应 " + e["parent"] if e["parent"] else ""
                duration = f"{e['seconds']:g} 秒" if e["seconds"] else ""
                print(
                    " · ".join(
                        v for v in (e["id"], stamp, e["kind"], e["tc"], parent, duration) if v and v != "-"
                    )
                )
    if resume and last and last["values"]:
        print("断点读数 ·", " ".join(f"{k}={v or '?'}" for k, v in last["values"].items()))
    if resume:
        print("续测前核实 · 原轮名额、标签与焦点、最近页面和读数、订单结果、刷新、证据及时间")
    for gap in report["checks"]:
        if (resume or gap.startswith("疑似")) and gap not in report["hold"]:
            print("待核 ·", gap)
    for line in report["hold"]:
        print("优先处理 ·", line)
    if not report["hold"]:
        for i, item in enumerate(report["queue"][: 1 if compact else 5]):
            print(
                ("回归核对" if regression else "建议下一步") if not i else f"候选 {i + 1}",
                "·",
                item["target"],
                "·",
                item["reason"],
                "·",
                item["goal"],
            )
        if not report["queue"] and not compact:
            print(
                "仅核对原编号和补验依据"
                if regression
                else "倒查可见入口、必检分支与证据。受阻项核实解除条件，勿据此推断完成"
            )
    for w in report["waits"]:
        eta = "" if w["seconds"] is None else f" · 计时剩余 {w['seconds']} 秒"
        print(w["target"], w["status"] + eta, "·", w["hint"] if not report["hold"] else "服从优先限制")
