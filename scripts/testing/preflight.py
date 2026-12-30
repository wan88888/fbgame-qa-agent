"""Local environment probes. No game registration or account lease."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

from scripts.paths import ROOT, RECORDS, REPORTS, TEMPLATES
from scripts.testing.records import check, read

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


def doctor():
    """Run local diagnostics without registering a test or using a browser."""
    from scripts.maintenance.check_team_checks import verify
    from scripts.memory.review_memory import catalog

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
        folder = TEMPLATES
        check({p.name for p in folder.glob("*.md")} == RECORDS
              and all(read(folder, name).strip() for name in RECORDS)
              and read(REPORTS, "repair_pack.html").strip()
              and read(REPORTS, "test_overview.html").count("<!-- report-data -->") == 1, "模板缺失")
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
