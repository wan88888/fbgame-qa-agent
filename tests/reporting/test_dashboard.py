"""Exercise the cross-round snapshot with disposable registrations, never a live game."""
import json
import re
import shutil
from urllib.parse import unquote

from tests.reporting.test_overview import change
from tests.reporting.test_review_retro import GAP
from tests.testing.test_review_memory import ProjectFixture


class DashboardTests(ProjectFixture):
    def setUp(self):
        super().setUp()
        self.output = self.root / "validation/dashboard/index.html"

    def board(self, *args, error=False):
        return self.cli("dashboard", *args, tool="review_run", error=error)

    def data(self):
        return json.loads(self.board("--json"))

    def page(self):
        self.assertIn("轮", self.board())
        return self.output.read_text()

    def test_empty_and_read_only_options(self):
        self.assertIn("dashboard", self.cli("help", "查看测试看板", tool="review_run"))
        self.assertEqual(self.data()["rounds"], [])
        self.assertFalse((self.root / "validation").exists())
        self.assertIn('"games": 0', self.page())
        self.assertFalse(self.db.exists())

    def test_group_games_but_keep_distinct_rounds_and_builds(self):
        first = self.finalized()
        second = self.start(1797600000)
        third = self.start(1797700000)
        for f in ["TestTask.md", "TestReport.md"]:
            change(third, f, "private-game", "other-game")
        change(second, "TestTask.md", "test（用户提供）", "build-2（用户提供）")
        change(second, "TestReport.md", " / test / ", " / build-2 / ")
        change(first, "TestReport.md", "| 完成 | 完成 | 完成 | 完成 | 完成 | 完成 |",
               "| 13 | 2 | 4 | 1 | 6 | 26 |")
        change(first, "TestReport.md", "总用时 完成", "总用时 5分26秒")
        change(second, "TestTask.md", "本轮重点与限制 |", "本轮重点与限制 | 【等待条件】【停止实测】 private-note")
        data = self.data()
        self.assertEqual((data["games"], data["skipped"], len(data["rounds"])), (2, 0, 3))
        _, pending, done = data["rounds"]
        self.assertEqual((pending["build"], pending["limit"]), ("build-2", "停止实测"))
        self.assertIsNone(pending["cases"])
        self.assertIsNone(pending["issues"])
        self.assertEqual((done["phase"], done["verdict"], done["duration"]), ("完成", "FAIL", "5分26秒"))
        self.assertEqual((done["issues"]["P1"], done["cases"]["BLOCKED"]), (3, 4))
        self.assertNotIn("private-note", self.page())

    def test_regression_does_not_double_count_original_issues(self):
        first = self.finalized()
        run = self.start(1797600000, "--baseline", str(first))
        report = run / "TestReport.md"
        text = report.read_text()
        text = re.sub(r"\{\{完成 / 阶段性.*?\}\}", "阶段性，等待复核", text)
        text = re.sub(r"(?m)^\| \{\{数量\}\}.*首轮原缺陷.*", "| 1 | 0 | 1 | 1 | 3 |", text)
        text = re.sub(r"(?m)^\| \{\{数量\}\}.*独立新增.*", "| 0 | 0 | 0 | 0 | 0 |", text)
        report.write_text(text)
        item, original = self.data()["rounds"]
        self.assertEqual(item["phase"], "阶段性")
        self.assertEqual(item["baseline"]["number"], original["number"])
        self.assertEqual(item["regression"], {"已验证修复": 1, "仍复现": 0, "本轮未复现": 1, "阻塞": 1})
        self.assertEqual(sum(item["issues"].values()), 0)
        self.assertIsNone(original["regression"])
        self.assertEqual(original["issues"]["P1"], 3)

    def test_inconsistent_stats_are_not_zero_or_a_pass(self):
        run = self.finalized()
        change(run, "TestReport.md", "| 0 | 3 | 0 | 0 | 3 |", "| 0 | 3 | 0 | 0 | 2 |")
        change(run, "TestReport.md", "**整包结论：FAIL**", "**整包结论：FAIL**\n**整包结论：PASS**")
        item = self.data()["rounds"][0]
        self.assertIsNone(item["issues"])
        self.assertIsNone(item["cases"])
        self.assertIsNone(item["verdict"])
        self.assertEqual(item["phase"], "完成")

    def test_invalid_duplicate_and_linked_archives(self):
        one = self.start()
        two = self.start(1797600000)
        shutil.copytree(one, one.with_name(one.name+"-copy"))
        (one.parent/"alias").symlink_to(one, target_is_directory=True)
        change(two, "TestReport.md", " / test / ", " / wrong / ")
        data = self.data()
        self.assertEqual((data["skipped"], data["rounds"]), (3, []))
        self.assertNotIn("private-game", self.page())

    def test_no_feedback_defect_evidence_or_raw_notes_in_snapshot(self):
        run = self.finalized()
        for f in ["TestTask.md", "TestReport.md"]:
            change(run, f, "private-game", "name</script><script>alert(1)</script>")
        for f in ("BugList.md", "TestCases.md", "PromptValidation.md"):
            (run / f).unlink()
        change(run, "TestReport.md", "报告进度 | 完成", "报告进度 | 完成，private-note https://private.invalid")
        with (run / "TestReport.md").open("a") as f:
            f.write("\n## 提审建议\n**整包结论：PASS**\nprivate-human\n")
        (run / "TestOverview.html").symlink_to(run / "TestTask.md")
        (run / "fake.zip").write_text("secret")
        before = {p: p.read_bytes() for p in run.glob("*.md")}
        page = self.page()
        for text in ["private-note", "private.invalid", "private-human", "fake.zip", str(self.root), "</script><script>"]:
            self.assertNotIn(text, page)
        self.assertIn(r"name\u003c/script\u003e", page)
        self.assertEqual(self.data()["rounds"][0]["files"], ["报告"])
        self.assertEqual(before, {p: p.read_bytes() for p in run.glob("*.md")})

    def test_relative_files_and_rebuild_preserve_other_reports(self):
        run = self.finalized()
        change(run, "BugList.md", "| 修复建议 |", f"| 关键截图 | {GAP} |\n| 修复建议 |")
        self.cli(run, tool="build_repair_pack")
        (run / "TestOverview.html").write_text("offline")
        page = self.page()
        data = json.loads(page.split('<script id="data" type="application/json">')[1].split('</script>')[0])
        links = data["rounds"][0]["links"]
        self.assertEqual(set(links), {"总览", "报告", "预览", "修复包"})
        for link in links.values():
            target = (self.output.parent / unquote(link)).resolve()
            self.assertTrue(target.is_relative_to(run.resolve()) and target.is_file())
        change(run, "TestReport.md", "报告进度 | 完成", "报告进度 | 阶段性")
        self.assertIn('"phase": "阶段性"', self.page())
        self.assertEqual((run / "TestOverview.html").read_text(), "offline")

    def test_rejects_symlinks_manual_output_and_broken_template(self):
        saved = self.page()
        template = self.root / "templates/reports/dashboard.html"
        original = template.read_text()
        template.write_text("broken")
        self.assertIn("模板不完整", self.board(error=True))
        self.assertEqual(self.output.read_text(), saved)
        template.write_text(original)
        self.output.write_text("manual")
        self.assertIn("保留同名", self.board(error=True))
        self.assertEqual(self.output.read_text(), "manual")
        self.output.unlink()
        self.output.symlink_to(template)
        self.assertIn("链接", self.board(error=True))
        self.output.unlink()
        self.output.parent.rmdir()
        self.output.parent.symlink_to(self.root, target_is_directory=True)
        self.assertIn("链接", self.board(error=True))
        self.assertFalse((self.root / "index.html").exists())
