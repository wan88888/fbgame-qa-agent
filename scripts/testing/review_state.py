"""从本轮功能表和 TC 重建玩家可见状态。只读，不接触浏览器、账号登记或其他轮次。"""
from __future__ import annotations

import re
import time
from collections import Counter, defaultdict
from decimal import Decimal

from scripts.testing.records import check, clean, read, rows

HEADER = ("状态序号", "功能", "起点", "动作", "条件", "到达", "读数", "关联 TC")
NAME = r"[a-zA-Z\u4e00-\u9fff][a-zA-Z0-9_\u4e00-\u9fff]{0,19}"
NUMBER = r"-?[0-9]{1,15}(?:\.[0-9]{1,6})?"
READING = re.compile(rf"({NAME})=(\?|{NUMBER})(?:\(([+-]?[0-9]{{1,15}}(?:\.[0-9]{{1,6}})?)\))?")
TRIGGER = re.compile(rf"【回访 ({NAME})(>=|<=|=)({NUMBER})】")
PENDING = {"待测", "受阻", "未知"}
GAPS = ("结果未知", "收支不符", "收支缺基数", "路径缺证", "回访条件已到", "待测路径", "路径受阻",
        "回访条件未到", "回访缺读数", "同条件已测", "页面不连续", "收支已复核")


def safe_label(value):
    return (re.fullmatch(r"[\w\u4e00-\u9fff（）()· +\-]{1,32}", value)
            and not re.search(r"账号|签名|令牌|token|cookie|secret|password|[0-9]{10}", value, re.I)
            and clean(value) == value)


def identity(run, task, feature_text, case_text):
    """Reject mixed registration, checkpoint and TC files before using a state."""
    game, sep, number = task.get("游戏名、运行编号", "").partition(" / ")
    version = re.search(r"(?m)^本轮规范 (V[\w.-]+) · ", read(run, "TestTask.md"))
    build = task.get("游戏构建版本", "").removesuffix("（用户提供）")
    sample = task.get("样本编号与范围", "").partition(" / ")[0]
    check(game and sep and number and version and build and sample, "本轮身份或构建登记不全")
    for text, title in ((feature_text, "功能清单"), (case_text, "探索式测试用例")):
        if text is None:
            continue
        prefix = f"# {game} · {title}\n\n运行编号 {number} · Prompt {version[1]}"
        check(text.startswith(prefix + f" · 构建 {build} · 样本 {sample}\n"),
              f"{title}与本轮游戏、构建、样本、编号或规范不符")
    return game, build


def events(text):
    section = text.partition("\n## 本轮状态记录\n")[2].partition("\n## ")[0]
    if not section:
        check(not re.search(r"(?m)^\s*\|\s*S-[0-9]", text), "状态表缺少本轮状态记录标题")
        return
    check(text.count("\n## 本轮状态记录\n") == 1, "本轮状态记录重复")
    check(not re.search(r"(?m)^[ \t]*\|[ \t]*S-[0-9]", text.replace(section, "", 1)),
          "状态行必须位于本轮状态记录表中")
    table = [line.strip() for line in section.splitlines() if line.strip().startswith("|")
             or re.match(r"^\s*S-[0-9]", line)]
    check(len(table) >= 2 and next(rows(table[0]), []) == list(HEADER), "请核对状态表表头")
    divider = next(rows(table[1]), [])
    check(len(divider) == len(HEADER) and all(re.fullmatch(r":?-+:?", v) for v in divider), "状态表分隔行错误")
    last = 0
    for line in table[2:]:
        row = next(rows(line), [])
        check(len(row) == len(HEADER) and all(row), "状态表须为八列，空项填 -")
        check(re.fullmatch(r"S-[0-9]{1,9}", row[0]) and int(row[0][2:]) > last,
              "状态序号应按实测先后严格递增，不可重复")
        last = int(row[0][2:])
        yield row


def readings(cell, sid, previous, groups):
    current, changes = {}, []
    if cell == "-":
        return current, changes
    for token in cell.split():
        match = READING.fullmatch(token)
        check(match, f"{sid} 读数格式错误")
        name, value, expected = match.groups()
        check(name not in current and name != "时刻" and safe_label(name)
              and not (value == "?" and expected), f"{sid} 读数重复、敏感或无效")
        current[name] = None if value == "?" else value
        if value == "?":
            continue
        before = previous.get(name)
        if before is None and expected is None:
            continue
        actual = None if before is None else str(Decimal(value) - Decimal(before))
        if expected is not None:
            if actual is None:
                groups["收支缺基数"].append(sid)
            elif Decimal(actual) != Decimal(expected):
                groups["收支不符"].append(sid)
        changes.append(dict(event=sid, resource=name, before=before, after=value, expected=expected, actual=actual))
    return current, changes


def trigger(code, note, values, now, groups):
    if "【回访" not in note:
        return
    rules = TRIGGER.findall(note)
    check(len(rules) == note.count("【回访") and "【待解锁】" in note, f"{code} 回访条件或待解锁标记错误")
    if any(tag in note for tag in ("【受阻】", "【历史】", "仅历史", "仅由历史")):
        return
    unknown = pending = False
    conditions = []
    for name, op, target in rules:
        check(safe_label(name), f"{code} 请使用脱敏读数名")
        if name == "时刻":
            check(op == ">=" and re.fullmatch(r"[0-9]{10}", target), f"{code} 时刻须为 Unix 秒")
            value = now
        else:
            value = values.get(name)
        conditions.append(dict(name=name, operator=op, target=target, value=value))
        if value is None:
            unknown = True
        else:
            a, b = Decimal(value), Decimal(target)
            pending |= not {">=": a >= b, "<=": a <= b, "=": a == b}[op]
    label = "回访条件未到" if pending else "回访缺读数" if unknown else "回访条件已到"
    groups[label].append(code)
    return dict(feature=code, conditions=conditions, status=label)


def has_result(row):
    evidence = re.sub(r"【已核 S-[0-9]+】|【提前 EXP-[0-9]+】|BUG-[0-9]+", "", row[8]).strip(" 、，,。")
    if row[7] == "FAIL" and not re.search(r"(?<![A-Za-z0-9])BUG-[0-9]+(?![A-Za-z0-9])", row[2]+" "+row[8]):
        return False
    return row[7] in ("PASS", "FAIL") and all(
        cell not in ("", "-", "—", "待补", "待取证") and "{{" not in cell for cell in (row[6], evidence))


def reconstruct(run, task, cases, case_text, text, *, now=None):
    """Each route has one current resolution. Historical observations remain in the graph."""
    feature_rows, links = {}, defaultdict(set)
    for row in rows(text):
        if row and re.fullmatch(r"F-[0-9]+", row[0]):
            check(len(row) == 6 and row[0] not in feature_rows, "功能行格式错误或重复")
            feature_rows[row[0]] = row
            links[row[0]].update(re.findall(r"TC-[0-9]+", row[4]))
    for tc, row in cases.items():
        for feature in re.findall(r"(?<![A-Za-z0-9])F-[0-9]+(?![A-Za-z0-9])", row[2]):
            links[feature].add(tc)
    excluded = set()
    for code, row in feature_rows.items():
        statuses = {cases[t][7] if t in cases else None for t in links[code]}
        if (any(t in row[5] for t in ("【历史】", "仅历史", "仅由历史", "【受阻】"))
                or statuses == {"N/A"} or (statuses and statuses <= {"N/A", "BLOCKED"}
                                           and "【可回访】" not in row[5] and "【待解锁】" not in row[5])):
            excluded.add(code)
    log = list(events(text))
    if log or "## 本轮状态记录" in text or any("【回访" in row[5] for row in feature_rows.values()):
        identity(run, task, text, case_text)
    now = int(time.time()) if now is None else now
    groups, routes, pages, changes = defaultdict(list), {}, set(), []
    latest, page, values, unknown = None, None, {}, None
    for sid, feature, start, action, condition, end, cell, tc in log:
        check(all(safe_label(v) for v in (start, action, condition, end)), f"{sid} 请用脱敏的简短页面、动作和条件名")
        anchor = feature == "-"
        ref = None
        if anchor:
            check(start == tc == "-" and action == "定位" and end not in PENDING and end != "-",
                  f"{sid} 定位行须有已确认的到达页")
        else:
            check(feature in feature_rows and start != "-" and action != "-" and end != "-", f"{sid} 功能或路径无效")
            ref = cases.get(tc)
            if tc != "-":
                check(ref and tc in links[feature],
                      f"{sid} TC 缺失或与功能不符")
            key = feature, start, action, condition
            route = routes.setdefault(key, dict(feature=feature, start=start, action=action, condition=condition,
                                                outcomes=[], status="待测", event=sid))
            if route["status"] in ("PASS", "FAIL") and end == "待测":
                groups["同条件已测"].append(sid)
                check(cell == "-", f"{sid} 待测行不能带读数")
                continue
            if route["status"] in ("未知", "缺证") and end == "待测":
                check(cell == "-", f"{sid} 待测行不能带读数")
                continue
            route.update(event=sid, tc=tc)
            if end in PENDING:
                check(cell == "-", f"{sid} 尚未确认到达，不能登记终值")
                route["status"] = end
                if end == "未知":
                    latest, page, values, unknown = sid, None, {}, sid
                continue
            check(not unknown, "结果未知后须先核实现场并补定位行")
            proven = ref is not None and has_result(ref)
            route["status"] = ref[7] if proven else "缺证"
            route["outcomes"].append(dict(event=sid, end=end, tc=tc, status=route["status"]))
            pages.add(start)
            if page and start != page:
                groups["页面不连续"].append(sid)
                values = {}
        values, deltas = readings(cell, sid, {} if anchor else values, groups)
        if ref and has_result(ref) and f"【已核 {sid}】" in ref[8]:
            for reason in ("收支缺基数", "收支不符"):
                if sid in groups[reason]:
                    groups[reason] = [item for item in groups[reason] if item != sid]
                    groups["收支已复核"].append(sid)
        changes.extend(deltas)
        latest, page = sid, end
        if anchor:
            unknown = None
        pages.add(end)

    if unknown:
        groups["结果未知"].append(unknown)
    revisits = []
    for code, row in feature_rows.items():
        if code not in excluded:
            rule = trigger(code, row[5], values, now, groups)
            if rule:
                revisits.append(rule)
    counts = Counter(r["status"] for r in routes.values())
    for route in sorted(routes.values(), key=lambda r: r["start"] != page):
        sid, status = route["event"], route["status"]
        if status in ("缺证", "未知"):
            groups["路径缺证"].append(sid)
        elif status in ("待测", "受阻"):
            note = feature_rows[route["feature"]][5]
            locked = route["feature"] in excluded or "【待解锁】" in note
            if status == "受阻" or locked:
                groups["路径受阻"].append(sid)
            else:
                groups["待测路径"].append(sid)
    visible = [f for f, row in feature_rows.items()
               if not any(mark in row[5] for mark in ("【历史】", "仅历史", "仅由历史"))]
    linked = sum(any(t in cases and has_result(cases[t]) for t in links[f]) for f in visible)
    return dict(event=latest, page=page, values=values, pages=sorted(pages), routes=list(routes.values()),
                features=len(visible), linked_features=linked,
                changes=changes, revisits=revisits, counts=dict(counts),
                gaps={k: list(dict.fromkeys(groups[k])) for k in GAPS if groups[k]})


def overview(state):
    counts = state["counts"]
    total = sum(counts.values())
    if not total:
        return "尚无可核对路径，不能推定覆盖"
    return (f"已记录页面 {len(state['pages'])} · 路径有结果与依据 {counts.get('PASS', 0)+counts.get('FAIL', 0)}/{total}"
            f"（PASS {counts.get('PASS', 0)}、FAIL {counts.get('FAIL', 0)}）"
            f" · 待测 {len(state['gaps'].get('待测路径', []))} · 受阻或未开放 {len(state['gaps'].get('路径受阻', []))}"
            f" · 缺证 {len(state['gaps'].get('路径缺证', []))} · 仅限已登记路径")


def show(state, graph=False):
    if state["event"]:
        values = " ".join(f"{k}={v if v is not None else '?'}" for k, v in state["values"].items())
        print("最近记录", state["event"], state["page"] or "位置未核实", values)
    print(overview(state))
    for item in state["revisits"]:
        rules = " 且 ".join(f"{c['name']}{c['operator']}{c['target']}" for c in item["conditions"])
        print(item["feature"], rules, item["status"])
    if graph:
        for route in state["routes"]:
            outcomes = "、".join(dict.fromkeys(o["end"] for o in route["outcomes"])) or "-"
            print(route["event"], route["feature"], route["start"], "→", route["action"],
                  f"（{route['condition']}）→", outcomes, route["status"], route["tc"])
    elif state["gaps"].get("待测路径"):
        first = state["gaps"]["待测路径"][0]
        route = next(r for r in state["routes"] if r["event"] == first)
        print("待补分支", first, route["feature"], route["start"], route["action"], route["condition"])
    for change in state["changes"]:
        if graph or change["expected"] is not None:
            print(change["event"], change["resource"], "实差", change["actual"] or "未知",
                  "预期", change["expected"] or "未知")
    for name, codes in state["gaps"].items():
        print(name, "、".join(codes))


def mermaid(state):
    """Only observed edges enter the diagram. Labels were validated by safe_label()."""
    print("flowchart LR")
    nodes = {page: f"P{i}" for i, page in enumerate(state["pages"])}
    for page, node in nodes.items():
        print(f'  {node}["{page}"]')
    for route in state["routes"]:
        for outcome in route["outcomes"]:
            label = " · ".join((outcome["event"], route["feature"], route["action"], route["condition"],
                                outcome["tc"], outcome["status"]))
            print(f'  {nodes[route["start"]]} -->|"{label}"| {nodes[outcome["end"]]}')
    if state["page"]:
        print(f'  style {nodes[state["page"]]} stroke:#087f71,stroke-width:3px')


def apply(state, signals, groups):
    """Keep the ordinary feature audit intact and overlay specific route opportunities."""
    for reason, codes in state["gaps"].items():
        groups[reason].extend(codes)
    by_feature = defaultdict(set)
    for route in state["routes"]:
        by_feature[route["feature"]].add(route["status"])
    blocked = {f for f, statuses in by_feature.items() if statuses <= {"受阻", "未知"}}
    signals[:] = [item for item in signals if item[0] not in blocked]
    if groups["结果未知"]:
        signals.clear()


def resume(run, task, case_text, game, build):
    first = task["测试类型"] == "完整提审"
    feature_text = read(run, "FeatureList.md") if first else None
    registered, version = identity(run, task, feature_text, case_text)
    check((game is None or game == registered) and (build is None or build == version), "续测游戏或构建不符")
    refresh = task.get("已用刷新（测试 / 恢复）", "")
    if not re.fullmatch(r"[01] / [01]", refresh):
        refresh = "未核实，先核对原登记，勿假定为零"
    print("仅恢复本地记录。重新核实游戏、构建、原标签和现场，沿用原计时、存档、证据和账号保护。")
    print("已用刷新（测试 / 恢复）", refresh)
    print("先核对原轮占用、广告、支付和订单结果。未取得原轮许可前不得开页、输入或重放。")
