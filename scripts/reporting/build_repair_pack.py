#!/usr/bin/env python3
"""将玩家页测试记录打成离线研发修复包。Python 3.9+，不访问网络。"""

from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
from collections import Counter
from pathlib import Path
from string import Template
from urllib.parse import quote
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from scripts.paths import REPORTS
from scripts.reporting.evidence import check_image, evidence_links
from scripts.testing.cases import case_rows
from scripts.testing.records import LEVELS, LINK, MIME, STATES, check, clean, compare, load_run, need, read, slug

START, END = "<!-- repair-pack:start -->", "<!-- repair-pack:end -->"
MARK = b"fbgame-qa:repair-pack-v1"
COMPACT = '<meta name="qa-delivery" content="compact-v1">'
ROLES = {"inputs": "必要输入", "failures": "典型失败", "controls": "成功对照"}
ESC = html.escape


def safe(value):
    return ESC(clean(value))


def selection(root, codes):
    """Only this run may opt in to sharing files. Never walk unrelated evidence."""
    def unique(pairs):
        data = dict(pairs)
        check(len(data) == len(pairs), "精简清单存在重复字段")
        return data

    path = root / "RepairSelection.json"
    if not path.exists() and not path.is_symlink():
        return {}
    rules = json.loads(read(root, path.name), object_pairs_hook=unique)
    check(isinstance(rules, dict) and rules.keys() <= codes, "精简清单须使用本轮 BUG 编号")
    for code, rule in rules.items():
        check(isinstance(rule, dict) and rule.keys() <= {*ROLES, "readme", "screenshots", "baseline_screenshots"},
              f"{code} 精简清单字段无效")
        for key, values in rule.items():
            check(isinstance(values, list) and values and all(isinstance(v, str) and v.strip() for v in values)
                  and len(values) == len(set(values)), f"{code} {key} 须为非空且无重复的字符串数组")
    return rules


def sample_text(value):
    check(clean(value) == value.strip() and not re.search(
        r"(?i)[\x00-\x08\x0b\x0c\x0e-\x1f\u202a-\u202e]|/(?:private|tmp|var|root|mnt|Volumes)/"
        r"|(?:authorization|api[_-]?key|密码|手机号|验证码|邮箱)\s*[:=：]|(?<!\d)1[3-9]\d{9}(?!\d)", value),
        "复现说明或素材可能包含私密信息，请先脱敏")


def repro(root, output, code, rule):
    names = [(role, name) for role in ROLES for name in rule.get(role, [])]
    if not names and "readme" not in rule:
        return ""
    check(names and "readme" in rule, f"{code} 精选素材与 readme 说明须同时提供")
    dest = output / "Repro" / code
    dest.mkdir(parents=True)
    notes = "\n".join(rule["readme"]) + "\n"
    sample_text(notes)
    (dest / "README.txt").write_text(notes, encoding="utf-8")
    links = [f'<a href="Repro/{code}/README.txt">操作说明 · README.txt</a>']
    seen = {"readme.txt"}
    for role, name in names:
        check(re.fullmatch(r"[\w-][\w .()-]*", name) and name.casefold() not in seen
              and not re.search(r"kyc|jumio|证件|身份证|活体|密码|token|cookie|secret|password", name, re.I),
              f"{code} 复现文件名无效或重复")
        seen.add(name.casefold())
        source = root / "Repro" / code / name
        check(source.resolve() == source and source.is_file() and source.stat().st_size,
              f"{code} 素材须为本轮对应 Repro 目录内非空普通文件")
        target = dest / name
        ext = source.suffix.lower()
        check(ext in {*MIME, ".wav", ".mp3", ".m4a", ".mp4", ".webm", ".mov", ".txt", ".csv"},
              f"{code} 不支持该复现文件类型")
        shutil.copyfile(source, target)
        if ext in MIME:
            check_image(target)
        elif ext in (".txt", ".csv"):
            for line in read(dest, name).splitlines():
                sample_text(line)
        else:
            with target.open("rb") as stream:
                head = stream.read(64).lstrip().lower()
            check(not head.startswith((b"pk", b"mz", b"#!", b"<", b"\x7felf")),
                  f"{code} 请核对媒体内容及扩展名")
        links.append(f'<a href="Repro/{code}/{quote(name)}">{ROLES[role]} · {ESC(name)}</a>')
    return f'<dt>复现素材</dt><dd>{ESC(notes).replace(chr(10), "<br>")}{"<br>".join(links)}</dd>'


def collect(run, code, source, chosen=None):
    """Validate all linked originals even for fixed issues and unselected pictures."""
    images = []
    found = set()
    for path, caption in evidence_links(run, code, source):
        check_image(path)
        rel = path.relative_to(run.root).as_posix()
        if chosen is None or rel in chosen:
            images.append((path, caption))
            found.add(rel)
    check(chosen is None or found == set(chosen), f"{code} 精选截图须来自对应轮次的原记录")
    gap = ""
    if not images:
        m = re.search(r"缺图[：:]([^\n]+)", source)
        check(
            m and "替代" in m[1] and "补验" in m[1],
            f"{code} 缺截图，补图或填写“缺图：原因，替代证据，补验条件”",
        )
        gap = clean(m[1])
    return images, gap


def summary(counts, keys):
    return "　".join(f"{k} {counts[k]}" for k in keys) + f"　合计 {sum(counts.values())}"


def gallery(label, pictures, gap, limit, embedded):
    def figure(path, caption):
        blob = path.read_bytes()
        key = hashlib.sha256(blob).hexdigest()
        if key in embedded:
            src = f'data-copy="pic-{key}"'
        else:
            embedded.add(key)
            data = base64.b64encode(blob).decode("ascii")
            src = f'id="pic-{key}" src="data:image/{MIME[path.suffix.lower()]};base64,{data}"'
        return (
            f'<figure><button type="button" aria-label="放大 {ESC(caption)}">'
            f'<img loading="lazy" alt="{ESC(caption)}" {src}>'
            f"</button><figcaption>{ESC(caption)}<small>{ESC(path.name)}</small></figcaption></figure>"
        )

    body = f"<div><h4>{safe(label)}</h4>"
    if gap:
        return body + f'<p class="gap">缺图 · {ESC(gap)}</p></div>'
    cards = [figure(*item) for item in pictures]
    body += '<div class="grid">' + "".join(cards[:limit]) + "</div>"
    if len(cards) > limit:
        body += f'<details><summary>其余 {len(cards) - limit} 张过程截图</summary><div class="grid">{"".join(cards[limit:])}</div></details>'
    return body + "</div>"


def check_new_issues(current):
    """Only validate the current additions. Historical observations remain unchanged."""
    def observed(value):
        return value.strip() not in {"", "—", "-", "无", "待核", "待补", "待取证", "未知", "未验证",
                                     "无证据", "未复现", "无异常", "无依据", "证据不足"} and "{{" not in value

    cases = None
    for code, item in current.issues.items():
        data = item["data"]
        for field in ("预期结果", "排查线索", "修复建议", "修复验收要点"):
            value = data.get(field, "")
            if value.startswith("明文要求｜"):
                parts = value.split("｜")
                check(len(parts) == 3 and all(map(observed, parts[1:])), f"{code} 缺强制技术要求的出处或原意")
            else:
                check(not re.search(r"(?:^|[，。；：｜\s])(?:所有按钮)?(?:建议|必须|请|强制|应当|需要|统一)?"
                                    r"(?:加锁|重构|重写|更换组件|每次操作都必须上传|"
                                    r"(?:增加|新增|添加|实现|采用|引入|使用|设置|必须|强制)"
                                    r"(?:双端互斥|互斥锁|轮询|(?:\s*\d+\s*(?:ms|毫秒)\s*)?防抖))", value, re.I),
                      f"{code} {field} 请写观察目标或排查依据，强制技术要求须列明出处")
        count = re.match(r"^(\d+)\s*[/／]\s*(\d+)(?![\d./／])", data["实测复现率"])
        if count:
            check(0 < int(count[1]) <= int(count[2]), f"{code} 请核实有效复现次数，未证实的线索不计新增")
        actual = data["实际结果"]
        check(observed(actual) and actual != data["预期结果"] and not actual.startswith(("推测", "猜测", "疑似")),
              f"{code} 缺可确认的实际异常，请补证或保留待核")
        if "判错依据" not in data:
            continue  # Older BugList templates did not record a structured comparison.
        check(observed(data["预期结果"]) and observed(data["修复验收要点"]), f"{code} 请补可核对的预期和验收要点")
        basis = data["判错依据"].split("｜")
        check(len(basis) == 2 and all(map(observed, basis)), f"{code} 请写判错依据及排除正常设计的对照")
        lead = data["排查线索"].split("｜")
        check(((lead[0] == "已证实" and len(lead) == 3) or (lead[0] == "根因待核" and len(lead) == 2)
               or lead[0] == "明文要求") and all(map(observed, lead[1:])),
              f"{code} 排查线索请注明已证实的原因及证据，或根因待核及缺口")
        check(count, f"{code} 实测复现率须列复现次数 / 有效尝试次数")
        if cases is None:
            cases = case_rows(read(current.root, "TestCases.md"))
        refs = re.findall(r"TC-\d+", data.get("功能模块与关联项", ""))
        check(any(row[7] == "FAIL" and observed(row[6]) and observed(row[8])
                  and code in re.findall(r"BUG-\d+", row[2] + " " + row[8])
                  for ref in refs if (row := cases.get(ref))),
              f"{code} 缺本轮关联失败 TC、实测结果或证据，请补证或在用例中留待核验")


def render(current, first, output):
    check_new_issues(current)
    counts = Counter(x["level"] for x in current.issues.values())
    totals = "新增缺陷　" + summary(counts, LEVELS)
    groups = []
    if first:
        results = compare(current, first)
        stats = summary(Counter(s for s, _ in results.values()), STATES)
        totals = "专项回归　" + stats + "<br>" + totals
        groups.append(("原缺陷回归", first, results))
    groups.append(("本轮新增缺陷", current, {}))
    rules = selection(current.root, set(current.issues) | (set(first.issues) if first else set()))
    embedded = set()
    gaps, indexes, articles = [], [], []
    for heading, origin, results in groups:
        indexes.append(f"<h2>{heading}　{len(origin.issues)} 项</h2>")
        if not origin.issues:
            indexes.append(
                "<p>首轮无待回归缺陷</p>" if results or origin is first else "<p>本轮零新增</p>"
            )
            continue
        indexes.append('<div class="index">')
        for code, item in sorted(origin.issues.items(), key=lambda p: (p[1]["level"], int(p[0][4:]))):
            level, title, data = item["level"], safe(item["title"]), item["data"]
            status = "新增"
            fields_to_show = list(data.items())
            source = "\n".join(v for k, v in data.items() if k in ("证据", "关键截图", "其他证据与缺口"))
            rule = rules.get(code, {})
            fixed = results and results[code][0] == STATES[0]
            if fixed:
                rule = {}
            check(results or "baseline_screenshots" not in rule, f"{code} 新增项没有首轮对照图")
            images, gap = collect(origin, code, source,
                                  rule.get("baseline_screenshots" if results else "screenshots"))
            if gap:
                gaps.append(f"{code} {'首轮' if results else '本轮'}缺图 · {gap}")
            pics = "" if fixed else gallery(
                f"{'首轮' if results else '本轮'} · 构建 {origin.build}",
                images, gap, 2 if results else 4, embedded,
            )
            if results:
                status, row = results[code]
                now, missing = collect(current, code, row[5], rule.get("screenshots"))
                if missing:
                    gaps.append(f"{code} 本轮缺图 · {missing}")
                if fixed:
                    fields_to_show = [("复现／有效尝试", row[3])]
                    if status != row[4]:
                        fields_to_show.append(("修复范围", row[4]))
                    else:
                        fields_to_show.append(("验证依据", row[6]))
                    for label, reason in (("首轮缺图", gap), ("本轮缺图", missing)):
                        if reason:
                            fields_to_show.append((label, reason))
                else:
                    labels = ["原触发条件", "本轮条件与用例", "步骤与实测结果", "复现／有效尝试"]
                    fields_to_show = list(zip(labels, row[:4])) + [("依据与下一步", row[6])]
                    fields_to_show.extend(
                        ("首轮 · " + k, v) for k, v in data.items()
                        if k in ("功能模块与关联项", "功能与关联项", "复现步骤", "前置与复现步骤",
                                 "实际结果", "判错依据", "修复验收要点")
                    )
                    pics += gallery(f"本轮 · 构建 {current.build} · {status}", now, missing, 2, embedded)
            tag = f'<span class="badge {level}">{level}</span><b>{code}</b>'
            state = f'<strong class="state s{STATES.index(status) if results else 4}">{status}</strong>'
            indexes.append(f'<a href="#{code}">{tag}<span>{title}</span>{state}</a>')
            parts = []
            for k, v in fields_to_show:
                if k in ("证据", "关键截图", "严重程度", "最终结论"):
                    continue
                if k == "其他证据与缺口":
                    v = LINK.sub("", v).strip(" 、，。")
                    if not v or v == "无":
                        continue
                label = "排查线索（不指定实现方案）" if k in ("排查线索", "修复建议") else k
                parts.append(f"<dt>{safe(label)}</dt><dd>{safe(v)}</dd>")
            parts.append(repro(current.root, output, code, rule))
            cls = "compare" if results else "single"
            articles.append(
                f'<article id="{code}"><div class="bar">{tag}{state}<a href="#top">返回索引 ↑</a></div>'
                f'<h2>{title}</h2><dl>{"".join(parts)}</dl><div class="{cls}">{pics}</div></article>'
            )
        indexes.append("</div>")
    meta = f"本轮 {safe(current.number)} · 构建 {safe(current.build)}"
    if first:
        meta = f"首轮 {safe(first.number)} · 构建 {safe(first.build)}　→　" + meta
    template = Template((REPORTS / "repair_pack.html").read_text(encoding="utf-8"))
    if first:
        meta += f"<br>首轮环境 · {safe(first.environment)}"
    page = template.substitute(
        game=safe(current.game),
        mode=current.mode,
        date=current.date,
        meta=meta,
        result=current.result,
        environment=safe(current.environment),
        scope=safe(current.scope),
        counts=totals,
        index="".join(indexes),
        items="".join(articles),
    )
    (output / "index.html").write_text(page, encoding="utf-8")
    return totals.replace("<br>", " / "), gaps


def verify(folder, archive):
    files = {
        p.relative_to(folder.parent).as_posix(): p
        for p in folder.rglob("*")
        if p.is_file() and p.name != ".DS_Store"
    }
    with ZipFile(archive) as z:
        check(z.testzip() is None and sorted(z.namelist()) == sorted(files), "ZIP 校验失败")
        for name, path in files.items():
            check(z.read(name) == path.read_bytes(), f"ZIP 内容与原文件不一致 {name}")
        page = z.read(folder.name + "/index.html").decode("utf-8")
    ids = re.findall(r'<article id="(BUG-\d+)"', page)
    check(len(ids) == len(set(ids)) and ids == re.findall(r'href="#(BUG-\d+)"', page), "索引与详情不符")
    encoded = re.findall(r'src="data:image/\w+;base64,([^"]+)"', page)
    if COMPACT in page[:512]:
        images = re.findall(r'id="pic-([0-9a-f]{64})" src="data:image/\w+;base64,([^"]+)"', page)
        keys = {key for key, data in images}
        copies = re.findall(r'data-copy="pic-([^"]+)"', page)
        check(len(encoded) == len(images) == len(keys) and set(copies) <= keys
              and len(images) + len(copies) == page.count("<figure>"), "内嵌图片或共用引用不一致")
        for key, data in images:
            check(hashlib.sha256(base64.b64decode(data, validate=True)).hexdigest() == key,
                  "内嵌截图内容不符")
        for path in files.values():
            if path.suffix.lower() in MIME:
                check(hashlib.sha256(path.read_bytes()).hexdigest() not in keys,
                      "复现素材重复附带了内嵌截图，请只在 HTML 展示")
        linked = []
        for code, body in re.findall(r'<article id="(BUG-\d+)">(.*?)</article>', page, re.S):
            links = re.findall(r'href="(Repro/[^"]+)"', body)
            check(all(link.startswith(f"Repro/{code}/") for link in links), f"{code} 复现素材归属错误")
            if 'class="state s0"' in body:
                check(not links and "<figure>" not in body, f"{code} 已修复项不应含附件")
            if links:
                check(links[0] == f"Repro/{code}/README.txt" and len(links) > 1, f"{code} 复现说明缺失")
            linked.extend(links)
        expected = [quote(p.relative_to(folder).as_posix()) for p in files.values()
                    if p != folder/"index.html"]
        check(sorted(linked) == sorted(expected), "复现素材与链接不一致")
        return len(images)
    # 旧包另存了逐项图片。先按原格式核对，避免重打时覆盖手工改动。
    check(len(encoded) == len(files) - 1, "嵌入图片数与归档数不符")
    for code, body in re.findall(r'<article id="(BUG-\d+)">(.*?)</article>', page, re.S):
        shots = Counter(base64.b64decode(b, validate=True) for b in re.findall(r'base64,([^"]+)"', body))
        originals = Counter(
            p.read_bytes() for p in (folder / "Evidence" / code).rglob("*") if p.is_file()
        )
        check(shots == originals, f"{code} 内嵌图片与归档不一致")
    return len(encoded)


def report_text(run, folder, totals, gaps, count):
    link = quote(folder)
    section = f"""{START}
| 交付项 | 本轮记录 |
|---|---|
| 包类型与状态 | {run.mode} · 已生成，文件校验通过 |
| 交付文件 | [ZIP 下载]({link}.zip) · [离线 HTML 预览]({link}/index.html) |
| 清单核对 | {totals} |
| 截图核对 | HTML 内嵌去重截图 {count} 张（已验证修复项仅保留结论）。{("<br>".join(gaps) if gaps else "无整项缺图")} |
| 文件校验 | ZIP 完整性、文件内容、索引编号、图片解码和嵌入数量已核对 |
{END}"""
    s = run.report
    if START in s or END in s:
        check(
            s.count(START) == s.count(END) == 1 and s.index(START) < s.index(END), "报告自动回填标记异常"
        )
        return s[: s.index(START)] + section + s[s.index(END) + len(END) :]
    # Preserve all previous report text when upgrading a legacy run.
    return s.rstrip() + "\n\n## 研发修复包交付记录\n\n" + section + "\n"


def publish(run, folder, archive, updated):
    """Replace only a matching script-owned pair. Roll back if any move fails."""
    root = run.root
    old = root / folder.name
    old_zip = root / archive.name
    report = root / "TestReport.md"
    check(not old.is_symlink() and not old_zip.is_symlink(), "修复包输出位置不能是符号链接")
    if old.exists() or old_zip.exists():
        check(old.is_dir() and old_zip.is_file(), "已有不成对的同名目录或 ZIP，请先保留并移走")
        with ZipFile(old_zip) as z:
            check(z.comment == MARK, "已存在手工交付包，请先保留并移走，避免覆盖")
        check(not any(p.is_symlink() for p in old.rglob("*")), "原包包含符号链接")
        verify(old, old_zip)
    check(read(root, "TestReport.md") == run.report, "打包中报告发生变化，请重新执行")
    stage = folder.parent
    temp_report = stage / "TestReport.md"
    temp_report.write_text(updated, encoding="utf-8")
    moved = []
    try:
        for src, dst in (
            (old, stage / "previous"),
            (old_zip, stage / "previous.zip"),
            (folder, old),
            (archive, old_zip),
            (temp_report, report),
        ):
            if src.exists():
                os.replace(src, dst)
                moved.append((src, dst))
    except OSError:
        for src, dst in reversed(moved):
            os.replace(dst, src)
        raise


def build(root, baseline=None):
    run = load_run(Path(root).resolve())
    first = None
    if run.mode == "专项回归":
        if not baseline:
            ref = need(run.task.get("首轮目录"), "TestTask.md 首轮目录")
            baseline = run.root / ref
        first = load_run(Path(baseline).resolve())
    else:
        check(not baseline, "完整提审不能指定回归来源")
    prefix = "_Regression" if first else ""
    name = f"{slug(run.game)}{prefix}_Build-{slug(run.build)}_{run.date.replace('-', '')}"
    with tempfile.TemporaryDirectory(prefix=".repair-", dir=run.root) as tmp:
        folder = Path(tmp) / name
        folder.mkdir()
        totals, gaps = render(run, first, folder)
        archive = folder.with_name(name + ".zip")
        with ZipFile(archive, "w", compression=ZIP_DEFLATED) as z:
            z.comment = MARK
            for p in sorted(folder.rglob("*")):
                if p.is_file():
                    z.write(p, p.relative_to(tmp).as_posix())
        count = verify(folder, archive)
        for path in (folder / "Repro").glob("*/*"):
            if path.name != "README.txt":
                src = run.root / path.relative_to(folder)
                check(src.resolve() == src and src.is_file() and src.read_bytes() == path.read_bytes(),
                      "打包期间复现素材发生变化")
        publish(run, folder, archive, report_text(run, name, totals, gaps, count))
    return run.root / name, totals, gaps


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="本轮运行目录")
    parser.add_argument("--baseline", type=Path, help="回归首轮目录，默认取任务登记的首轮目录")
    parser.add_argument("--delivery", action="store_true", help="交付时校验打包、自动复盘并生成本地测试总览，独立打包不加")
    args = parser.parse_args()
    try:
        output, totals, gaps = build(args.run, args.baseline)
    except (ValueError, OSError, BadZipFile, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))
    print(totals)
    for gap in gaps:
        print("证据缺口", gap)
    print("ZIP", str(output) + ".zip")
    print("HTML", output / "index.html")
    print("文件校验通过。请核对图文、脱敏和离线交互后填写报告的交付复核。")
    if args.delivery:
        try:
            from scripts.reporting.review_retro import review
            review(args.run, baseline=args.baseline)
        except (ImportError, ValueError, OSError, sqlite3.Error) as exc:
            parser.exit(1, f"本次修复包已校验并保留，自动复盘未完成。{exc}\n")

        try:
            from scripts.reporting.build_test_overview import generate
            print("测试总览", generate(args.run, args.baseline))
        except (ImportError, ValueError, OSError, subprocess.TimeoutExpired) as exc:
            parser.exit(1, f"修复包和复盘已保留，本次测试总览未生成，请勿交付旧总览。{exc}\n")


if __name__ == "__main__":
    main()
