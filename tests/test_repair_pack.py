"""Exercise the public CLI with disposable, generated QA records."""

import base64
import hashlib
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/build_repair_pack.py"
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)
STATES = ["已验证修复", "仍复现", "本轮未复现", "阻塞"]


def make_run(root, ids=(), results=None):
    reg = results is not None
    root.mkdir()
    (root / "Evidence").mkdir()
    (root / "Evidence/1.png").write_bytes(PNG)
    (root / "Evidence/other.txt").write_text("unrelated")
    mode = "专项回归" if reg else "完整提审"
    (root / "TestTask.md").write_text(f"| 测试类型 | {mode} |\n| 首轮目录 | ../first |\n")
    n = len(ids)
    table = ""
    if reg:
        counts = " | ".join(str(list(results.values()).count(s)) for s in STATES)
        table = f"""| 已验证修复 | 仍复现 | 本轮未复现 | 阻塞 | 待回归总数 |
|---|---|---|---|---|
| {counts} | {len(results)} |
"""
    (root / "TestReport.md").write_text(f"""# 休闲游戏 · 提审前测试报告
| 游戏、构建及入口 | 休闲游戏 / {2 if reg else 1} / https://example.invalid/?token=private |
| Prompt、运行编号及日期 | V1.1.0-rc.5 / {root.name} / 2026-12-16 |
| 报告进度 | 阶段性，真机待验 |
| 实测范围与环境 | 桌面 Chrome · {mode} |

<!-- repair-pack:start -->
未生成
<!-- repair-pack:end -->

**整包结论：INCONCLUSIVE**
{table}
| P0 | P1 | P2 | P3 | 本轮新增缺陷数 |
|---|---|---|---|---|
| 0 | {n} | 0 | 0 | {n} |

## 人工复核
保留这行
""")
    bugs = f"# 休闲游戏 · 缺陷清单\n\n运行编号 {root.name} · Prompt V1.1.0-rc.5\n"
    if not ids:
        bugs += "本轮零新增\n"
    for code in ids:
        bugs += f"""
## {code} · 示例 <title>

| 严重程度 | P1 |
| 复现步骤 | 进入后点击 |
| 预期结果 | 正常 |
| 实际结果 | 异常 token=private |
| 实测复现率 | 1/1 |
| 关键截图 | [首屏异常](Evidence/1.png) |
| 修复建议 | 检查反馈 |
"""
    if reg:
        bugs += """
## 历史缺陷回归（有旧问题时填写）
| 原 BUG、级别与触发条件 | 本轮条件、差异与关联 TC | 实测步骤、预期与实际 | 复现次数／有效尝试 | 最终结论 | 截图及说明 | 判定依据与下一步 |
|---|---|---|---|---|---|---|
"""
        for code, state in results.items():
            count = "不适用" if state == "阻塞" else ("1/1" if state == "仍复现" else "0/1")
            bugs += f"| {code} P1 进入 | TC-01 | 对照 | {count} | {state} | [本轮](Evidence/1.png) | 初始页面 |\n"
    (root / "BugList.md").write_text(bugs)


class PackageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.first = Path(tmp.name) / "first"
        self.next = Path(tmp.name) / "next"

    def pack(self, run, fail=""):
        result = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), str(run)], text=True, capture_output=True
        )
        if fail:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(fail, result.stderr)
            return
        self.assertEqual(result.returncode, 0, result.stderr)
        (archive,) = run.glob("*.zip")
        with zipfile.ZipFile(archive) as z:
            self.assertIsNone(z.testzip())
            names = z.namelist()
            page = z.read(archive.stem + "/index.html").decode()
        report = (run / "TestReport.md").read_text()
        self.assertIn("保留这行", report)
        self.assertEqual(report.count("[ZIP 下载]"), 1)
        self.assertNotIn("private", page)
        self.assertNotIn("other.txt", str(names))
        return page, names

    def test_current_project_templates(self):
        for run in [self.first, self.next]:
            reg = run == self.next
            make_run(run)
            for name in ["TestTask.md", "TestReport.md", "BugList.md"]:
                text = (ROOT / "templates" / name).read_text()
                values = {
                    "游戏名": "休闲游戏",
                    "运行编号": run.name,
                    "Prompt版本": "V1.1.0-rc.5",
                    "完整提审 或 专项回归": "专项回归" if reg else "完整提审",
                    "仅回归填写已定位的首轮运行目录": "../first",
                    "与首轮报告相同的运行编号": "first",
                    "与首轮报告相同的构建号": "1",
                    "构建版本或未知": "2" if reg else "1",
                    "YYYY-MM-DD": "2026-12-16",
                    "FAIL / INCONCLUSIVE / PASS": "PASS" if reg else "FAIL",
                    "序号": "001",
                    "P0 / P1 / P2 / P3": "P1",
                    "数量": "0",
                    "逐张链接本轮 Evidence/ 下的触发前、异常、恢复或正常对照截图": "[首轮](Evidence/1.png)",
                    "以 BUG-01 P1 这样的原编号和级别开头": "BUG-001 P1 首屏",
                    "已验证修复／仍复现／本轮未复现／阻塞": "已验证修复",
                    "只链接本轮截图": "[恢复](Evidence/1.png)",
                }
                if name == "BugList.md":
                    pre, history = text.split("## 历史缺陷回归")
                    text = (
                        pre.split("## BUG-")[0] + "\n本轮零新增\n\n## 历史缺陷回归" + history
                        if reg
                        else pre
                    )
                if name == "TestReport.md":
                    text = re.sub(
                        r"(?m)^\| \{\{数量\}\}.*独立新增.*$",
                        "| 0 | 0 | 0 | 0 | 0 |" if reg else "| 0 | 1 | 0 | 0 | 1 |",
                        text,
                    )
                    text = re.sub(
                        r"(?m)^\| \{\{数量\}\}.*首轮原缺陷总数.*$", "| 1 | 0 | 0 | 0 | 1 |", text
                    )
                text = re.sub(r"\{\{(.*?)\}\}", lambda m: values.get(m[1].split("，")[0], "示例"), text)
                (run / name).write_text(text)
            result = subprocess.run(
                [sys.executable, "-B", str(SCRIPT), str(run)], text=True, capture_output=True
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("[离线 HTML 预览]", (run / "TestReport.md").read_text())
            with zipfile.ZipFile(next(run.glob("*.zip"))) as z:
                self.assertEqual(len(z.namelist()), 3 if reg else 2)

    def test_legacy_package_is_protected(self):
        make_run(self.first, ["BUG-01"])
        self.pack(self.first)
        old = next(self.first.glob("*.zip"))
        with zipfile.ZipFile(old, "a") as z:
            z.comment = b"handmade"
        contents = old.read_bytes()
        self.pack(self.first, "手工交付包")
        self.assertEqual(old.read_bytes(), contents)

    def test_first_rerun_and_preserve_on_failure(self):
        make_run(self.first, ["BUG-01", "BUG-002"])
        self.pack(self.first)
        path = self.first / "BugList.md"
        path.write_text(path.read_text().replace("示例", "续测"))
        page, names = self.pack(self.first)
        self.assertIn("续测 &lt;title&gt;", page)
        self.assertEqual(len(names), 3)
        archive = next(self.first.glob("*.zip"))
        original = hashlib.sha256(archive.read_bytes()).digest()
        path.write_text(path.read_text().replace("1.png", "missing.png"))
        self.pack(self.first, "截图不存在")
        self.assertEqual(hashlib.sha256(archive.read_bytes()).digest(), original)

    def test_regression_and_new(self):
        results = {f"BUG-{i:03}": s for i, s in enumerate(STATES)}
        make_run(self.first, results)
        make_run(self.next, ["BUG-08"], results)
        page, names = self.pack(self.next)
        for code, state in results.items():
            self.assertEqual(page.count(f'id="{code}"'), 1)
            self.assertGreaterEqual(page.count(state), 3)
            for slot in ["Original", "Regression"]:
                self.assertTrue(any(path.endswith(f"/{code}/{slot}/1.png") for path in names))
        self.assertIn("BUG-08", page)
        self.assertEqual(len(names), 10)
        self.assertFalse(list(self.first.glob("*.zip")))

    def test_all_fixed_and_empty(self):
        make_run(self.first, ["BUG-001"])
        make_run(self.next, results={"BUG-001": "已验证修复"})
        page, names = self.pack(self.next)
        self.assertEqual(len(names), 3)
        self.assertIn("本轮零新增", page)

    def test_no_bugs(self):
        make_run(self.first)
        make_run(self.next, results={})
        self.assertEqual(len(self.pack(self.first)[1]), 1)
        self.assertIn("首轮无待回归缺陷", self.pack(self.next)[0])

    def test_mismatch(self):
        make_run(self.first, ["BUG-01", "BUG-02"])
        make_run(self.next, results={"BUG-01": "阻塞"})
        self.pack(self.next, "回归遗漏")
        path = self.next / "BugList.md"
        path.write_text(path.read_text() + path.read_text().splitlines()[-1] + "\n")
        self.pack(self.next, "重复")
        self.assertFalse(list(self.next.glob("*.zip")))

    def test_missing_image_exception_and_escape(self):
        make_run(self.first, ["BUG-01"])
        path = self.first / "BugList.md"
        old = path.read_text()
        path.write_text(old.replace("Evidence/1.png", "Evidence/../1.png"))
        self.pack(self.first, "Evidence/")
        path.write_text(
            old.replace("[首屏异常](Evidence/1.png)", "缺图：载入失败，替代证据为日志，补验需重试")
        )
        self.assertIn("载入失败", self.pack(self.first)[0])

    def test_bad_stats_and_corrupt_image(self):
        make_run(self.first, ["BUG-01"])
        report = self.first / "TestReport.md"
        original = report.read_text()
        report.write_text(original.replace("| 0 | 1 |", "| 0 | 2 |"))
        self.pack(self.first, "合计")
        report.write_text(original)
        (self.first / "Evidence/1.png").write_bytes(PNG[:10])
        self.pack(self.first, "无法解码")


if __name__ == "__main__":
    unittest.main()
