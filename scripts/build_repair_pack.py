#!/usr/bin/env python3
"""将玩家页测试记录打成离线研发修复包。Python 3.9+，不访问网络。"""

from __future__ import annotations

import argparse
import base64
import datetime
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
from dataclasses import dataclass
from pathlib import Path
from string import Template
from urllib.parse import quote, unquote
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

LEVELS = ("P0", "P1", "P2", "P3")
STATES = ("已验证修复", "仍复现", "本轮未复现", "阻塞")
START, END = "<!-- repair-pack:start -->", "<!-- repair-pack:end -->"
MARK = b"fbgame-qa:repair-pack-v1"
COMPACT = '<meta name="qa-delivery" content="compact-v1">'
ROLES = {"inputs": "必要输入", "failures": "典型失败", "controls": "成功对照"}
LINK = re.compile(r"!?\[([^\]]*)\]\(([^)]+)\)")
BUG = r"BUG-[0-9]+"
MIME = {".jpg": "jpeg", ".jpeg": "jpeg", ".png": "png", ".webp": "webp"}
ESC = html.escape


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


def safe(value):
    return ESC(clean(value))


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
            for key in ["预期结果", "实际结果", "实测复现率", "修复建议"]:
                need(data.get(key), f"{code} {key}")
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


def check_image(path):
    ext = path.suffix.lower()
    with path.open("rb") as f:
        head = f.read(12)
    valid = {
        "jpeg": head.startswith(b"\xff\xd8\xff"),
        "png": head.startswith(b"\x89PNG\r\n\x1a\n"),
        "webp": head[:4] == b"RIFF" and head[8:] == b"WEBP",
    }
    check(valid[MIME[ext]], f"截图内容与扩展名不符 {path.name}")
    try:
        from PIL import Image
    except ImportError:
        if shutil.which("magick"):
            cmd = ["magick", "-regard-warnings", str(path), "null:"]
        elif shutil.which("sips"):
            with tempfile.TemporaryDirectory() as tmp:
                dest = Path(tmp) / "check.png"
                cmd = ["sips", "-s", "format", "png", str(path), "--out", str(dest)]
                check(
                    subprocess.run(cmd, capture_output=True, timeout=30).returncode == 0
                    and dest.is_file(),
                    f"无法解码 {path.name}",
                )
                return
        else:
            raise ValueError("截图解码需要 Pillow、ImageMagick 或 macOS sips，请在可用环境下执行")
        check(
            subprocess.run(cmd, capture_output=True, timeout=30).returncode == 0, f"无法解码 {path.name}"
        )
    else:
        try:
            with Image.open(path) as img:
                img.load()
        except (OSError, ValueError) as exc:
            raise ValueError(f"无法解码 {path.name}") from exc


def evidence_links(run, code, source):
    """Resolve only supported local images, with the same rules for both reports."""
    evidence = run.root / "Evidence"
    seen = set()
    for label, link in LINK.findall(source):
        rel = Path(unquote(link.strip("<>")))
        if rel.suffix.lower() not in MIME:
            check(
                rel.suffix.lower() not in (".gif", ".bmp", ".svg", ".heic", ".tif", ".tiff"),
                f"{code} 请用 PNG、JPEG 或 WebP 截图",
            )
            continue
        check(
            rel.parts[0] == "Evidence" and ".." not in rel.parts and not evidence.is_symlink(),
            f"{code} 截图必须位于本轮 Evidence/ 内",
        )
        path = run.root / rel
        check(path.resolve() == path and path.is_file(), f"{code} 截图不存在或为链接 {rel}")
        if path in seen:
            continue
        seen.add(path)
        check(
            re.fullmatch(r"[\w. -]+", path.name) and clean(path.name) == path.name,
            f"{code} 请用不含个人信息或特殊符号的文件名 {path.name}",
        )
        yield path, clean(label) or path.name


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


def render(current, first, output):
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
                                 "实际结果", "修复建议", "修复验收要点")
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
                parts.append(f"<dt>{safe(k)}</dt><dd>{safe(v)}</dd>")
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
    template = Template(Path(__file__).with_name("repair_pack.html").read_text(encoding="utf-8"))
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
            from review_retro import review
            review(args.run, baseline=args.baseline)
        except (ImportError, ValueError, OSError, sqlite3.Error) as exc:
            parser.exit(1, f"本次修复包已校验并保留，自动复盘未完成。{exc}\n")

        try:
            from build_test_overview import generate
            print("测试总览", generate(args.run, args.baseline))
        except (ImportError, ValueError, OSError, subprocess.TimeoutExpired) as exc:
            parser.exit(1, f"修复包和复盘已保留，本次测试总览未生成，请勿交付旧总览。{exc}\n")


if __name__ == "__main__":
    main()
