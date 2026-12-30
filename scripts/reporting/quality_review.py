"""Evidence-gated cross-checks after independent QA and engineering reports are final."""
from __future__ import annotations

from collections import Counter
from datetime import datetime
import json
import re

from scripts.paths import RECORDS
from scripts.prebuild.quality_reports import fingerprint, reporter
from scripts.reporting.review_feedback import evaluate
from scripts.testing.cases import table_rows
from scripts.testing.records import check, clean, compare, fields, load_run, read

PENDING = "待核"
CATEGORIES = (PENDING, "自检漏检", "已报未关闭", "修复后复现", "AI修复引入", "清单缺口", "外部待验", "条件不同")
RULES = {
    "自检漏检": "补同条件失败用例，复核检查项判定依据",
    "已报未关闭": "核实未关闭原因和交测前置条件",
    "修复后复现": "核对上传产物，复测原触发、正常和相邻路径",
    "AI修复引入": "核对 AI 变更前后差异，补受影响路径的回归",
    "清单缺口": "评审新增通用检查项，先确认重复性与适用范围",
    "外部待验": "由 QA 或运营补齐真机、真实宿主或后台条件",
    "条件不同": "对齐平台、入口和账号进度后重新核实",
    PENDING: "先核对同包、触发条件及实测证据",
}


# Search hints only. Device-only paths and generic keywords never establish a miss.
HINTS = {
    "F01": "静音|silent mode", "F02": "版本号", "F03": "分享.*(默认|预填|文案)",
    "F04": "震动|振动", "F05": "广告.*道具", "F06": "banner|横幅", "F07": "toast",
    "F08": "广告.*(金币|钻石)", "F09": "广告.*复活|复活.*广告", "F10": "转盘",
    "F11": "广告.*(音乐|音效|声音)|音乐.*广告", "F12": "插屏|插页",
    "F13": "unavailable|商品.*价格", "F14": "订阅.*(价格|金额)", "F15": "恢复购买",
    "F16": "暂停.*音乐|音乐.*暂停", "F17": "(名称|包名).*感叹号", "F18": "(名称|包名).*一致",
}


def safe_label(text):
    return (isinstance(text, str) and 0 < len(text) <= 96 and text.isprintable()
            and clean(text) == text and "://" not in text and "\\" not in text)


def evidence(text):
    return (safe_label(text) and len(text.strip()) >= 3 and "{{" not in text
            and text.strip() not in ("不适用", "未验证", "待核验", "待确认", "待填写", "未提供", "未取得"))


def assess(task, run):
    """Use the original evaluator as the authority on complete, deduplicated AI/QA rows."""
    text = read(run, "PromptValidation.md")
    section = text.partition("\n## 首轮缺陷对照\n")[2].partition("\n## ")[0]
    check(fields(section).get("对照进度") == "完整", "人工对照未完整")
    info = load_run(run)
    check((info.game, info.build, info.number, info.mode, info.date) ==
          (task.game, task.build, task.number, "完整提审", task.day), "身份不符")
    check(text.startswith(f"# {task.game} · ReviewPrompt {task.version} ")
          and f"游戏构建 {task.build} · 运行编号 {task.number} · " in text.split("\n## ", 1)[0], "复盘身份不符")
    result = evaluate(run)
    check(result.meta["对照进度"] == "完整" and "模拟" not in result.meta.get("评估分组", ""), "对照不适用")
    verdicts = re.findall(r"^\*\*整包结论[：:]\s*(PASS|FAIL|INCONCLUSIVE)\*\*\s*$",
                          info.report.partition("\n## 人工复核")[0], re.M)
    check(verdicts == [info.result], "结论不唯一")
    issues = []
    for a, q, verdict, level, _, _, note in table_rows(section, "AI 编号", 7):
        if verdict != "有效":
            continue
        ai = [] if a == "-" else [x.strip() for x in a.split("、")]
        qa = [] if q == "-" else [x.strip() for x in q.split("、")]
        check(all(re.fullmatch(r"[\w.-]{1,40}", x) for x in ai + qa), "请脱敏编号")
        # Explicit checklist references or identical titles can suggest a link, never a cause.
        titles = [info.issues[k]["title"] for k in ai]
        refs = re.findall(r"(?<![\w-])(?:[FTHD]\d\d|L\d\.\d)\b", " ".join([note, *titles]))
        for key, pattern in HINTS.items():
            if any(re.search(pattern, title, re.I) for title in titles):
                refs.append(key)
        issues.append(dict(id=" / ".join(("、".join(ai) or "-", "、".join(qa) or "-")),
                           source="双方" if ai and qa else "仅AI" if ai else "仅QA",
                           level=level, titles=titles, refs=sorted(set(refs) & reporter.IDS)))
    check(len(issues) == result.tally["有效"], "对照总数不符")
    signature = fingerprint([read(run, n) for n in sorted(RECORDS)])
    return info, issues, signature


def regressions(first, entries):
    done, pending = 0, 0
    for task, path in entries:
        if task.mode != "专项回归" or task.game != first.game:
            continue
        try:
            header = fields(read(path, "TestTask.md"))
            if (header.get("首轮运行编号"), header.get("原构建")) != (first.number, first.build):
                continue
            check((path / header["首轮目录"]).resolve() == first.root and task.phase == "完成", "待核回归")
            compare(load_run(path), first)
            done += 1
        except (ValueError, OSError, KeyError, RuntimeError):
            pending += 1
    return done, pending


def candidates(qa, dev):
    exact = [b for b in dev["bugs"] if b["title"] in qa["titles"]]
    by_code = [b for b in dev["bugs"] if set(b["refs"]) & set(qa["refs"])]
    return [b["id"] for b in exact or by_code]


def suggestion(issue, dev):
    ids = candidates(issue, dev)
    checks = {c: dev["checks"][c] for c in issue["refs"]}
    if ids:
        action = "逐号核对是否同一触发、是否已修、上传后是否复现"
    elif "通过" in checks.values():
        action = "核对本地同条件能否发现，补修前操作和实际结果"
    elif checks:
        action = "核对本地判定与外部待验条件"
    else:
        action = "按原用例核对全部检查项，确认是否存在清单缺口"
    return {"候选编号": ids, "候选项": checks, "建议复核": action}


def draft(info, issues, signature, dev):
    matches = {}
    for issue in issues:
        matches[issue["id"]] = {"分类": PENDING, "检查项": "", "研发编号": "", "依据": "", "缺口主题": "",
                                "本地复现": "", "变更对照": "", **suggestion(issue, dev)}
    return {
        "游戏": info.game, "构建": info.build, "首轮": info.number, "首轮指纹": signature,
        "自检指纹": dev["key"], "自检日期": dev["day"], "自检模式": dev["mode"],
        "同包依据": "", "首包": PENDING, "首包依据": "", "问题": matches,
        "修复复验": {b["id"]: {"原触发": "", "正常": "", "相邻": ""}
                     for b in dev["bugs"] if b["state"] == reporter.FIXED},
    }


def unique_keys(pairs):
    check(len(dict(pairs)) == len(pairs), "复核字段重复")
    return dict(pairs)


def review_file(folder, info, issues, signature, dev):
    expected = draft(info, issues, signature, dev)
    name = f"{info.number}-{signature[:16]}-{dev['key'][:16]}.json"
    path = folder / name
    check(not path.is_symlink(), "复核文件不可为链接")
    if not path.exists():
        with path.open("x", encoding="utf-8") as f:
            json.dump(expected, f, ensure_ascii=False, indent=2)
            f.write("\n")
    check(path.is_file() and path.stat().st_size <= 2 * 1024**2, "请核对复核文件")
    data = json.loads(path.read_text("utf-8"), object_pairs_hook=unique_keys)
    check(isinstance(data, dict) and all(data.get(k) == expected[k] for k in
          ("游戏", "构建", "首轮", "首轮指纹", "自检指纹")), "复核来源不符")
    check(all(isinstance(data.get(k), dict) and data[k].keys() == expected[k].keys()
              for k in ("问题", "修复复验")), "复核编号不全或重复")
    return name, data


def classify(issue, item, dev, bugs):
    key, code, ident = item["分类"], item["检查项"], item["研发编号"]
    check(key in CATEGORIES and isinstance(code, str) and isinstance(ident, str), "分类无效")
    check(not code or code in dev["checks"], "检查项无效")
    matched = bugs.get(ident)
    check(not ident or matched, "研发编号无效")
    if key != PENDING:
        check(evidence(item["依据"]), "缺复核依据")
    if key == "清单缺口":
        check(not ident and not code and evidence(item["缺口主题"]), "须提供缺口主题")
    if key == "自检漏检":
        check(dev["mode"] != "只修复", "局部复验不能认定全量自检漏检")
        check(not ident and dev["checks"].get(code) == "通过", "漏检必须有同条件通过记录")
        check(evidence(item["本地复现"]), "缺本地同条件可检依据")
        check(not any(b["title"] in issue["titles"] for b in dev["bugs"]), "研发有同名记录，请先核对")
    if key in ("已报未关闭", "修复后复现"):
        check(matched and code in matched["refs"], "研发编号与检查项不符")
        check((matched["state"] == reporter.FIXED) == (key == "修复后复现"), "修复状态冲突")
    if key == "AI修复引入":
        check(matched and dev["mode"] in ("只修复", "自检并修复")
              and matched["state"] in (reporter.FIXED, reporter.CHANGED)
              and evidence(item["变更对照"]) and item["变更对照"] != item["依据"], "缺 AI 变更与因果对照")
    return dict(id=issue["id"], source=issue["source"], level=issue["level"], category=key,
                code=code, dev=ident, topic=item["缺口主题"] if key == "清单缺口" else "",
                local=dev["checks"].get(code), action=RULES[key])


def reconcile(data, dev, issues):
    check(evidence(data["同包依据"]), "缺同包依据")
    first = data["首包"]
    check(first in (PENDING, "是", "否") and (first == PENDING or evidence(data["首包依据"])), "缺首包依据")
    bugs = {b["id"]: b for b in dev["bugs"]}
    results = [classify(issue, data["问题"][issue["id"]], dev, bugs) for issue in issues]
    failed = {x["dev"] for x in results if x["category"] == "修复后复现"}
    fixes = {}
    for key, tests in data["修复复验"].items():
        check(isinstance(tests, dict) and set(tests) == {"原触发", "正常", "相邻"}, "复验字段不完整")
        ok = all(isinstance(s, str) and s.startswith("通过｜") and evidence(s[3:]) for s in tests.values())
        check(not (ok and key in failed), "复验结论互相冲突")
        fixes[key] = "复现" if key in failed else "有效" if ok else PENDING
    engineering = []
    for ident, bug in bugs.items():
        links = [f["id"] for f in results if f["dev"] == ident and f["category"] in ("修复后复现", "已报未关闭")]
        engineering.append(dict(id=ident, refs=bug["refs"], state=bug["state"], linked=links,
                                review=fixes.get(ident) or ("已关联" if links else "待查玩家路径")))
    return dict(first=first, engineering=engineering, findings=results, fixes=fixes, gate=dev["gate"],
                devStates=dict(Counter(b["state"] for b in bugs.values())),
                devNew=sum(b["new"] for b in bugs.values()))


def match(item, reports, folder):
    info, issues, signature = item
    found, choices, invalid = [], [], False
    start = re.search(r"开始 (\d{4}-\d\d-\d\dT[\d:.]+[+-]\d\d:\d\d)", info.task.get("测试计时", ""))
    for dev in reports:
        if (dev["game"], dev["build"]) != (info.game, info.build):
            continue
        if dev["day"] > info.date or (start and dev["end"] and
                dev["end"] > datetime.fromisoformat(start[1]).timestamp() * 1000):
            continue
        try:
            name, data = review_file(folder, info, issues, signature, dev)
        except (ValueError, OSError, RecursionError):
            invalid = True
            continue
        choices.append(dict(file=name, mode=dev["mode"], day=dev["day"], gate=dev["gate"],
                            issues=len(dev["bugs"]), suggested=sum(bool(q["refs"] or candidates(q, dev)) for q in issues)))
        if "同包依据" not in data:
            invalid = True
        elif data["同包依据"]:
            found.append((name, data, dev))
    if invalid:
        return dict(status="复核单损坏或来源不符", choices=choices)
    if not found:
        return dict(status="待核同包" if choices else "缺同构建前置报告", choices=choices)
    if len(found) > 1:
        return dict(status="多份同包确认冲突", choices=choices)
    name, data, dev = found[0]
    try:
        result = reconcile(data, dev, issues)
    except (ValueError, TypeError, KeyError) as exc:
        # Only our own fixed validation messages may appear in the HTML.
        reason = str(exc) if type(exc) is ValueError else "字段缺失或格式错误"
        return dict(status="复核单需要更正", reason=reason, choices=choices, selected=name)
    return dict(status="已配对", choices=choices, selected=name, reportKey=dev["key"],
                **result)
