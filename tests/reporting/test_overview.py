"""End-to-end offline QA reports from disposable records and local images."""

import json
import re
from zipfile import ZipFile

from tests.reporting.test_repair_pack import PNG
from tests.testing.test_review_memory import ProjectFixture
from tests.reporting.test_review_retro import GAP
from tests.testing.test_review_state import CASES, CLAIM, FEATURES, HOME, PLAY

FILE = "TestOverview.html"


def payload(run):
    document = (run / FILE).read_text()
    return json.loads(document.split('<script id="data" type="application/json">')[1].split("</script>")[0])


def change(run, name, old, new):
    path = run / name
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))


class OverviewTests(ProjectFixture):
    def ready(self):
        run = self.finalized()
        change(run, "BugList.md", "| 修复建议 |", f"| 关键截图 | {GAP} |\n| 修复建议 |")
        return run

    def generate(self, run, error=False):
        return self.cli(run, tool="build_test_overview", error=error)

    def test_delivery_updates_stage_and_isolates_internal_report(self):
        run = self.ready()
        self.cli(run, tool="build_repair_pack")
        self.assertFalse((run / FILE).exists())
        change(run, "TestReport.md", "报告进度 | 完成", "报告进度 | 阶段性，等待条件")
        self.assertIn(FILE, self.cli(run, "--delivery", tool="build_repair_pack"))
        data = payload(run)
        self.assertEqual((data["result"], data["phase"]), ("FAIL", "阶段性"))
        self.assertEqual(len(data["team"]), 15)
        self.assertEqual(len(data["issues"]), 3)
        self.assertTrue(all(x["missing"] for x in data["issues"]))
        self.assertIn("研发清单", data["links"])
        with ZipFile(next(run.glob("*.zip"))) as z:
            self.assertFalse(any(FILE in name for name in z.namelist()))
        saved = (run / FILE).read_bytes()
        change(run, "TestReport.md", "阶段性，等待条件", "完成")
        self.cli(run, tool="build_repair_pack")
        self.assertEqual(saved, (run / FILE).read_bytes())
        self.cli(run, "--delivery", tool="build_repair_pack")
        self.assertEqual(payload(run)["phase"], "完成")

    def test_shared_evidence_escaped_text_and_no_history(self):
        run = self.ready()
        (run / "Evidence/图.png").write_bytes(PNG)
        (run / "Evidence/unrelated.png").write_bytes(b"do not embed")
        (run / "PromptValidation.md").write_text("private-human")
        change(run, "BugList.md", GAP, "[异常](Evidence/图.png)")
        change(
            run,
            "TestCases.md",
            "private-proof",
            "[画面](Evidence/%E5%9B%BE.png) </script><script>alert(1)</script> https://private.invalid token=abc",
        )
        change(run, "ReviewChecklist.md", "| NOT TESTED | | |", "| FAIL | TC-01 [依据](Evidence/图.png) | |")
        before = {p: p.read_bytes() for p in run.glob("*.md")}
        self.generate(run)
        data = payload(run)
        self.assertEqual(before, {p: p.read_bytes() for p in run.glob("*.md")})
        self.assertFalse(self.db.exists())
        self.assertEqual(len(data["images"]), 1)
        self.assertEqual(data["issues"][0]["cases"], ["TC-01", "TC-02"])
        self.assertEqual(data["team"][0]["cases"], ["TC-01"])
        self.assertEqual(data["cases"]["TC-01"]["pics"], [0])
        text = (run / FILE).read_text()
        self.assertEqual(text.count("data:image/png;base64,"), 1)
        for private in (
            "private.invalid",
            "private-human",
            "token=abc",
            "</script><script>alert",
            str(run),
            "innerHTML",
        ):
            self.assertNotIn(private, text)

    def test_invalid_and_external_evidence_preserves_previous_result(self):
        run = self.ready()
        self.generate(run)
        saved = (run / FILE).read_bytes()
        (run / "Evidence/bad.png").write_bytes(b"bad")
        (run / "Evidence/link.png").symlink_to(run / "Evidence/bad.png")
        cases = run / "TestCases.md"
        original = cases.read_text()
        for ref in (
            "Evidence/no.png",
            "../out.png",
            "Evidence/%2e%2e/out.png",
            "Evidence/link.png",
            "Evidence/bad.png",
            "https://example.invalid/img.png",
        ):
            cases.write_text(original.replace("private-proof", f"[测试]({ref})"))
            self.generate(run, error=True)
            self.assertEqual(saved, (run / FILE).read_bytes())
        self.assertIn("本次测试总览未生成", self.cli(run, "--delivery", tool="build_repair_pack", error=True))
        self.assertTrue(next(run.glob("*.zip")).is_file())

    def test_protect_manual_output_and_mixed_identity(self):
        run = self.ready()
        path = run / FILE
        path.write_text("manual")
        self.assertIn("同名", self.generate(run, error=True))
        self.assertEqual(path.read_text(), "manual")
        path.unlink()
        path.symlink_to(run / "TestReport.md")
        self.assertIn("符号链接", self.generate(run, error=True))
        path.unlink()
        change(run, "TestCases.md", "构建 test", "构建 other")
        self.assertIn("不符", self.generate(run, error=True))
        self.assertFalse(path.exists())

    def test_zero_and_separate_observed_and_unconfirmed_edges(self):
        run = self.ready()
        bugs = run / "BugList.md"
        bugs.write_text(bugs.read_text().split("\n## BUG-")[0] + "\n本轮零新增\n")
        change(run, "TestReport.md", "| 0 | 3 | 0 | 0 | 3 |", "| 0 | 0 | 0 | 0 | 0 |")
        change(run, "TestReport.md", "整包结论：FAIL", "整包结论：INCONCLUSIVE")
        cases = run / "TestCases.md"
        cases.write_text(cases.read_text().partition("\n| TC-01")[0] + CASES)
        features = run / "FeatureList.md"
        log = f"""{HOME}
{PLAY}
{CLAIM}
| S-04 | F-03 | 首页 | 抽奖 | 首局 | 待测 | - | - |
| S-05 | F-02 | 结算 | 返回 | - | 未知 | - | - |"""
        features.write_text(
            features.read_text().replace("\n## 完整提审逐页核对", log + "\n\n## 完整提审逐页核对") + FEATURES
        )
        self.generate(run)
        data = payload(run)
        self.assertEqual(data["issues"], [])
        self.assertEqual(data["result"], "INCONCLUSIVE")
        graph = data["graph"]
        self.assertIsNone(graph["page"])
        self.assertEqual(graph["counts"], {"PASS": 2, "待测": 1, "未知": 1})
        self.assertEqual(sum(len(r["outcomes"]) for r in graph["routes"]), 2)

    def test_regression_preserves_build_scoped_images_and_original_numbers(self):
        first = self.ready()
        (first / "Evidence/a.png").write_bytes(PNG)
        change(first, "BugList.md", GAP, "[首轮异常](Evidence/a.png)")
        run = self.start(1797600000, "--build", "108", "--baseline", first)
        (run / "FeatureList.md").unlink()
        (run / "ReviewChecklist.md").unlink()
        (run / "Evidence/a.png").write_bytes(PNG)
        bugs = run / "BugList.md"
        bugs.write_text(
            bugs.read_text().split("\n## BUG-")[0]
            + f"""
## BUG-04 · 新增
| 严重程度 | P0 |
| 复现步骤 | 开局 |
| 预期结果 | 正常 |
| 实际结果 | 卡住 |
| 实测复现率 | 1/1 |
| 修复建议 | 查入口 |
| 关键截图 | {GAP} |
## 历史缺陷回归
| BUG-01 P1 | TC-01 | 已修 | 0/1 | 已验证修复（权限） | [本轮](Evidence/a.png) | 对照 |
| BUG-02 P1 | TC-02 | 同前 | 1/1 | 仍复现 | {GAP} | 修复 |
| BUG-03 P1 | TC-03 | 等待 | 不适用 | 阻塞 | {GAP} | 补验 |
"""
        )
        report = run / "TestReport.md"
        text = re.sub(r"(?m)^\| \{\{数量\}\}.*首轮原缺陷.*", "| 1 | 1 | 0 | 1 | 3 |", report.read_text())
        text = re.sub(r"(?m)^\| \{\{数量\}\}.*独立新增.*", "| 1 | 0 | 0 | 0 | 1 |", text)
        text = text.replace("{{FAIL / INCONCLUSIVE / PASS，实测后选一项}}", "FAIL")
        report.write_text(re.sub(r"\{\{.*?\}\}", "完成", text))
        cases = run / "TestCases.md"
        cases.write_text(
            cases.read_text() + "\n| TC-01 | 回归 | BUG-01 | 首局 | 前进 | 好 | 好 | PASS | 记录 |\n"
        )
        self.generate(run)
        data = payload(run)
        self.assertNotIn("graph", data)
        self.assertNotIn("team", data)
        self.assertEqual([i["status"] for i in data["issues"]], ["已验证修复", "仍复现", "阻塞", "新增"])
        self.assertEqual([i["build"] for i in data["images"]], ["test", "108"])
        self.assertNotEqual(data["issues"][0]["prior"], data["issues"][0]["pics"])
        self.assertFalse((first / FILE).exists())

    def test_numeric_case_total_mismatch(self):
        run = self.ready()
        report = run / "TestReport.md"
        text = report.read_text()
        block = text.index("| PASS | FAIL | BLOCKED | NOT TESTED | N/A |")
        text = text[:block] + re.sub(
            r"(?m)^\| 完成 \| 完成 .*", "| 4 | 0 | 0 | 0 | 0 | 4 |", text[block:], count=1
        )
        report.write_text(text)
        self.assertIn("用例统计", self.generate(run, error=True))
        change(run, "TestReport.md", "| 4 | 0 | 0 | 0 | 0 | 4 |", "| 1 | 2 | 1 | 0 | 0 | 4 |")
        self.generate(run)
