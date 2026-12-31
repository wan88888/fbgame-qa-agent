"""Exercise the public CLI with disposable, generated QA records."""

import base64
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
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
                text = (ROOT / "templates/testing" / name).read_text()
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
                    "模块、F / TC / R 编号": "首页 TC-01",
                    "适用规则或玩家可见承诺": "首页开始入口应可用",
                    "排除正常设计的对照或直接证据": "按钮已启用，其他入口可点击",
                    "期望画面、状态或数值": "进入关卡",
                    "实际画面、状态或数值；是否有恢复途径": "仍停留首页",
                    "复现次数": "1",
                    "尝试次数": "1",
                    "已证实｜原因｜证据": "根因待核｜缺启动日志",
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
            (run / "TestCases.md").write_text(
                (ROOT / "templates/testing/TestCases.md").read_text()
                + "\n| TC-01 | 常规 | BUG-001 | 首页 | 开始 | 进入关卡 | 仍停留首页 | FAIL | 首屏截图 1 |\n"
            )
            result = subprocess.run(
                [sys.executable, "-B", str(SCRIPT), str(run)], text=True, capture_output=True
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("[离线 HTML 预览]", (run / "TestReport.md").read_text())
            with zipfile.ZipFile(next(run.glob("*.zip"))) as z:
                self.assertEqual(len(z.namelist()), 1)
                self.assertTrue(z.namelist()[0].endswith("/index.html"))

    def test_legacy_package_is_protected(self):
        make_run(self.first, ["BUG-01"])
        self.pack(self.first)
        old = next(self.first.glob("*.zip"))
        with zipfile.ZipFile(old, "a") as z:
            z.comment = b"handmade"
        contents = old.read_bytes()
        self.pack(self.first, "手工交付包")
        self.assertEqual(old.read_bytes(), contents)

    def test_evidence_before_export_and_no_unverified_prescription(self):
        make_run(self.first, ["BUG-01"])
        bugs = self.first / "BugList.md"
        text = bugs.read_text().replace("| 修复建议 | 检查反馈 |", """| 功能模块与关联项 | 存档 TC-01 |
| 判错依据 | T10｜已核对同账号和上传回执 |
| 排查线索 | 根因待核｜缺后台写入日志 |
| 修复验收要点 | 冷启动读到第 8 关 |""").replace("正常", "读到第 8 关").replace("异常 token", "读到第 3 关 token")
        cases = self.first / "TestCases.md"
        header = (ROOT / "templates/testing/TestCases.md").read_text()
        row = "\n| TC-01 | 常规 | BUG-01 | 同账号 | 冷启动 | 第 8 关 | 第 3 关 | FAIL | 录屏 A1 |\n"
        cases.write_text(header + row)
        for old, new, error in [
            ("1/1", "0/1", "有效复现次数"),
            ("T10｜已核对同账号和上传回执", "T10｜待补", "判错依据"),
            ("读到第 3 关", "疑似回档", "实际异常"),
            ("根因待核｜缺后台写入日志", "必须增加双端互斥锁", "强制技术要求"),
            ("根因待核｜缺后台写入日志", "已证实｜后台写入异常", "排查线索"),
            ("冷启动读到第 8 关", "必须重构存档模块", "强制技术要求"),
        ]:
            with self.subTest(new=new):
                bugs.write_text(text.replace(old, new))
                self.pack(self.first, error)
        bugs.write_text(text)
        for bad in (row.replace("FAIL", "PASS"), row.replace("BUG-01", "BUG-010"), row.replace("录屏 A1", "待补")):
            cases.write_text(header + bad)
            self.pack(self.first, "关联失败 TC")
        cases.write_text(header + row)
        page, _ = self.pack(self.first)
        self.assertIn("根因待核", page)
        self.assertIn("排查线索", page)
        self.assertNotIn("修复建议", page)

    def test_first_rerun_and_preserve_on_failure(self):
        make_run(self.first, ["BUG-01", "BUG-002"])
        self.pack(self.first)
        path = self.first / "BugList.md"
        path.write_text(path.read_text().replace("示例", "续测"))
        page, names = self.pack(self.first)
        self.assertIn("续测 &lt;title&gt;", page)
        self.assertEqual(len(names), 1)
        self.assertEqual(page.count("data:image/png;base64,"), 1)
        self.assertEqual(page.count('data-copy="pic-'), 1)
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
            article = page.split(f'<article id="{code}">')[1].split("</article>")[0]
            self.assertEqual(article.count("<figure>"), 0 if state == "已验证修复" else 2)
            if state != "已验证修复":
                self.assertIn("首轮 · 构建 1", article)
                self.assertIn("本轮 · 构建 2", article)
        self.assertIn("BUG-08", page)
        self.assertEqual(len(names), 1)
        self.assertEqual(page.count("data:image/png;base64,"), 1)
        self.assertEqual(page.count('data-copy="pic-'), 6)
        self.assertFalse(list(self.first.glob("*.zip")))

    def test_all_fixed_and_empty(self):
        make_run(self.first, ["BUG-001"])
        make_run(self.next, results={"BUG-001": "已验证修复"})
        page, names = self.pack(self.next)
        self.assertEqual(len(names), 1)
        self.assertNotIn("data:image/", page)
        self.assertNotIn("进入后点击", page)
        self.assertIn("本轮零新增", page)

    def test_selected_files_and_screenshots_only(self):
        make_run(self.first, ["BUG-01"])
        group = self.first/"Repro/BUG-01"
        group.mkdir(parents=True)
        for name in ["input.csv", "fail.txt", "good.txt", "private.txt"]:
            (group/name).write_text(name)
        (self.first/"Evidence/b.png").write_bytes(PNG)
        listing = self.first/"BugList.md"
        listing.write_text(listing.read_text().replace("(Evidence/1.png)", "(Evidence/1.png) [对照](Evidence/b.png)"))
        selected = dict(inputs=["input.csv"], failures=["fail.txt"], controls=["good.txt"],
                        readme=["播放对照"], screenshots=["Evidence/b.png"])
        config = self.first/"RepairSelection.json"
        config.write_text(json.dumps({"BUG-01":selected}))
        page, names = self.pack(self.first)
        self.assertEqual(len(names), 5)
        self.assertNotIn("1.png", page)
        self.assertIn("对照", page)
        self.assertIn("b.png", page)
        self.assertIn("成功对照", page)
        self.assertTrue((group/"private.txt").is_file())
        archive = next(self.first.glob("*.zip"))
        before = archive.read_bytes()
        with zipfile.ZipFile(archive) as z:
            self.assertEqual(z.read(archive.stem+"/Repro/BUG-01/README.txt").decode(), "播放对照\n")
            self.assertEqual(z.read(archive.stem+"/Repro/BUG-01/fail.txt"), b"fail.txt")
        (group/"linked.txt").symlink_to(group/"input.csv")
        (group/"auth.txt").write_text("token=private")
        (group/"duplicate.png").write_bytes(PNG)
        for change, error in [
            (dict(inputs=["../input.csv"]), "文件名"), (dict(inputs=["linked.txt"]), "普通文件"),
            (dict(inputs=["duplicate.png"]), "重复附带"),
            (dict(inputs=["auth.txt"]), "私密信息"), (dict(inputs=["missing.txt"]), "普通文件"),
            (dict(inputs=["fail.txt"]), "重复"), (dict(readme=["token=private"]), "私密信息"),
            (dict(screenshots=["Evidence/unlisted.png"]), "原记录"),
        ]:
            with self.subTest(change=change):
                config.write_text(json.dumps({"BUG-01":dict(selected, **change)}))
                self.pack(self.first, error)
                self.assertEqual(archive.read_bytes(), before)

    def test_fixed_scope_and_source_checks(self):
        make_run(self.first, ["BUG-01"])
        make_run(self.next, results={"BUG-01":"已验证修复"})
        listing = self.next/"BugList.md"
        listing.write_text(listing.read_text().replace("| 已验证修复 |", "| 已验证修复（首屏及返回） |"))
        (self.next/"RepairSelection.json").write_text(json.dumps({"BUG-01":dict(inputs=["unused.txt"])}))
        page, names = self.pack(self.next)
        self.assertIn("首屏及返回", page)
        self.assertEqual(len(names), 1)
        self.assertNotIn("原触发条件", page)
        (self.next/"Evidence/1.png").unlink()
        self.pack(self.next, "截图不存在")

    def test_repack_previous_layout(self):
        make_run(self.first, ["BUG-01"])
        folder = self.first/"休闲游戏_Build-1_20261216"
        (folder/"Evidence/BUG-01").mkdir(parents=True)
        (folder/"Evidence/BUG-01/1.png").write_bytes(PNG)
        image = base64.b64encode(PNG).decode()
        (folder/"index.html").write_text(f'<a href="#BUG-01"></a><article id="BUG-01">'
                                         f'<img src="data:image/png;base64,{image}"></article>')
        with zipfile.ZipFile(str(folder)+".zip", "w") as z:
            z.comment = b"fbgame-qa:repair-pack-v1"
            for path in folder.rglob("*"):
                if path.is_file():
                    z.write(path, path.relative_to(self.first))
        page, names = self.pack(self.first)
        self.assertEqual(len(names), 1)
        self.assertIn("compact-v1", page)
        self.assertEqual((self.first/"Evidence/1.png").read_bytes(), PNG)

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
