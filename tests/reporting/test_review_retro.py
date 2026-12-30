"""Test delivery and the independent feedback pass in an isolated project."""
import json
import re
from zipfile import ZipFile

from tests.testing.test_review_memory import ProjectFixture

GAP = "缺图：环境限制，替代证据为记录，补验条件为恢复"
START, END = "<!-- auto-review:start -->", "<!-- auto-review:end -->"


class RetroTests(ProjectFixture):
    def ready(self):
        run = self.add_evidence(self.finalized())
        features = run / "FeatureList.md"
        features.write_text(features.read_text() + """
| F-01 | 余额 | 商店 | 是 | TC-01 | 可见 |
| F-02 | 冷却 | 商店 | 是 | TC-03 | 【受阻】 |
| F-03 | 激励广告 private-label | 首页 | 是 | - | 【一次性】 |
""")
        return run

    def delivery(self, run, error=False):
        return self.cli(run, "--delivery", tool="build_repair_pack", error=error)

    def retro(self, run, *args, error=False):
        return self.cli(run, *args, tool="review_retro", error=error)

    def block(self, run):
        return (run / "PromptValidation.md").read_text().partition(START)[2].partition(END)[0]

    def test_pack_alone_is_unchanged_and_delivery_replaces_only_the_managed_section(self):
        run = self.ready()
        path = run / "PromptValidation.md"
        original = path.read_text().replace("## 复核与改进", "## 复核与改进\n\n我的手工备注")
        path.write_text(original)
        self.cli(run, tool="build_repair_pack")
        self.assertEqual(path.read_text(), original)
        self.assertFalse(self.db.exists())
        self.assertIn("自动复盘已更新", self.delivery(run))
        updated = path.read_text()
        for _ in range(2):
            self.delivery(run)
            self.assertEqual(path.read_text(), updated)
        self.assertEqual(updated.replace(self.block(run), "\n尚未复盘。\n"), original)
        for label in ("待人工对照", "TC-03", "可补对照 F-03", "EXP-012", "待核编号 3", "T15"):
            self.assertIn(label, self.block(run))
        for secret in ("private-proof", "private-label", "private-game", str(self.root)):
            self.assertNotIn(secret, self.block(run))
        with ZipFile(next(run.glob("*.zip"))) as z:
            self.assertEqual(len(z.namelist()), 1)
            self.assertNotIn("自动复盘", z.read(z.namelist()[0]).decode())
        self.assertEqual(json.loads(self.cli("stats", "--json"))[0]["cases"], 3)

    def test_stage_then_completion_and_correction_of_the_same_round(self):
        run = self.ready()
        report = run / "TestReport.md"
        report.write_text(report.read_text().replace("报告进度 | 完成", "报告进度 | 阶段性，受阻"))
        self.delivery(run)
        self.assertIn("阶段性", self.block(run))
        self.assertFalse(self.db.exists())
        self.assertIn("仅已完成", self.retro(run, "--feedback", error=True))
        report.write_text(report.read_text().replace("阶段性，受阻", "完成"))
        self.delivery(run)
        self.assertNotIn("阶段性", self.block(run))
        self.assertIn("缺少已定稿", self.retro(run, "--feedback", error=True))
        cases = run / "TestCases.md"
        cases.write_text(cases.read_text().replace("EXP-012", ""))
        self.delivery(run)
        self.assertEqual(json.loads(self.cli("stats", "--json")), [])

    def test_feedback_is_deduplicated_correctable_and_never_inferred(self):
        run = self.ready()
        self.delivery(run)
        path = run / "PromptValidation.md"
        partial = path.read_text().replace("对照进度 | 待人工对照", "对照进度 | 部分").replace("\n## 样本", """
| BUG-01、BUG-02 | Q-01 | 有效 | P1 | - | 是 | private-qa |
| BUG-03 | - | 误报 | - | - | - | 判断依据 |
| - | Q-02 | 有效 | P2 | 场景遗漏 | - | private-evidence |

## 样本""")
        path.write_text(partial)
        report = (run / "TestReport.md").read_bytes()
        self.retro(run, "--feedback")
        self.assertIn("场景遗漏 1 项", self.block(run))
        self.assertIn("只改变一个临界条件", self.block(run))
        self.assertNotIn("private-", self.block(run))
        self.assertNotIn("同条件检出率", self.block(run))
        self.assertIn("确认命中 1 · 误报 1", self.block(run))
        complete = partial.replace("进度 | 部分", "进度 | 完整").replace("QA 原编号数 | -", "QA 原编号数 | 2")
        path.write_text(complete)
        self.retro(run, "--feedback")
        self.assertIn("同条件检出率 1/2", self.block(run))
        path.write_text(path.read_text().replace("误报 | -", "有效 | P1"))
        self.retro(run, "--feedback")
        before = path.read_bytes()
        self.retro(run, "--feedback")
        self.assertEqual(before, path.read_bytes())
        self.assertIn("同条件检出率 2/3", self.block(run))
        self.assertIn("确认命中 2 · 误报 0", self.block(run))
        self.assertEqual(report, (run / "TestReport.md").read_bytes())
        self.assertIn("--feedback", self.retro(run, error=True))
        self.assertEqual(before, path.read_bytes())
        stats = self.cli("stats", "--json")
        path.write_text(path.read_text().replace("Q-02", "Q-01"))
        old = path.read_bytes()
        self.assertIn("重复", self.retro(run, "--feedback", error=True))
        self.assertEqual(path.read_bytes(), old)
        self.assertEqual(stats, self.cli("stats", "--json"))

    def test_zero_defects_and_empty_human_list_still_require_explicit_feedback(self):
        run = self.start()
        bugs = run / "BugList.md"
        bugs.write_text(bugs.read_text().split("\n## BUG-")[0] + "\n本轮零新增\n")
        report = run / "TestReport.md"
        text = re.sub(r"(?m)^\| \{\{数量\}\}.*独立新增.*", "| 0 | 0 | 0 | 0 | 0 |", report.read_text())
        text = text.replace("{{FAIL / INCONCLUSIVE / PASS，实测后选一项}}", "PASS")
        report.write_text(re.sub(r"\{\{.*?\}\}", "完成", text))
        cases = run / "TestCases.md"
        cases.write_text(cases.read_text() +
                         "\n| TC-01 | 常规 | T02 H01 | 入口 | 打开 | 首页 | 已进入 | PASS | 截图 |\n")
        path = run / "PromptValidation.md"
        path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes().replace(b"\n", b"\r\n"))
        self.delivery(run)
        self.assertIn("新增缺陷 0", self.block(run))
        self.assertIn("检出率未知", self.block(run))
        self.assertTrue(path.read_bytes().startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\n", path.read_bytes().replace(b"\r\n", b""))
        path.write_text(path.read_text().replace("进度 | 待人工对照", "进度 | 完整")
                        .replace("QA 原编号数 | -", "QA 原编号数 | 0"))
        self.retro(run, "--feedback")
        self.assertIn("同条件检出率 不适用", self.block(run))
        self.assertFalse(self.db.exists())

    def test_validation_errors_keep_existing_review_and_usage(self):
        run = self.ready()
        self.delivery(run)
        path = run / "PromptValidation.md"
        old, stats = path.read_bytes(), self.cli("stats", "--json")
        for file, source, invalid in [
            ("TestCases.md", "EXP-012", "EXP-999"),
            ("TestCases.md", "private-proof", "private-proof BUG-99"),
            ("FeatureList.md", "private-game", "other-game"),
            ("ReviewChecklist.md", "| T15 ", "| T16 "),
            ("TestReport.md", "报告进度 | 完成", "报告进度 | 待核"),
        ]:
            with self.subTest(file=file, invalid=invalid):
                record = run / file
                original = record.read_text()
                record.write_text(original.replace(source, invalid))
                self.retro(run, error=True)
                self.assertEqual(path.read_bytes(), old)
                self.assertEqual(self.cli("stats", "--json"), stats)
                record.write_text(original)

    def test_failures_before_and_after_pack_publication(self):
        run = self.finalized()
        path = run / "PromptValidation.md"
        original = path.read_bytes()
        self.assertIn("缺截图", self.delivery(run, error=True))
        self.assertEqual(path.read_bytes(), original)
        self.assertFalse(self.db.exists())
        self.assertFalse(list(run.glob("*.zip")))
        run = self.add_evidence(run)
        path.write_text(path.read_text().replace(END, START))
        old = path.read_bytes()
        self.assertIn("本次修复包已校验并保留", self.delivery(run, error=True))
        self.assertEqual(path.read_bytes(), old)
        self.assertFalse(self.db.exists())
        with ZipFile(next(run.glob("*.zip"))) as z:
            self.assertIsNone(z.testzip())
        path.write_bytes(original)
        self.retro(run)
        before, stats = path.read_bytes(), self.cli("stats", "--json")
        checklist = self.root / "references/GameTestingChecklist.md"
        checklist.write_text(checklist.read_text().replace("| T01 |", "| T01 | 已修改"))
        self.assertIn("原文有变动", self.retro(run, error=True))
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(self.cli("stats", "--json"), stats)

    def add_evidence(self, run):
        bugs = run / "BugList.md"
        bugs.write_text(bugs.read_text().replace("| 修复建议 |", f"| 关键截图 | {GAP} |\n| 修复建议 |"))
        return run

    def test_regression_keeps_original_ids_and_does_not_touch_first_round_usage(self):
        first = self.ready()
        self.delivery(first)
        before = self.cli("stats", "--json")
        run = self.start(1797600000, "--baseline", first)
        bugs = run / "BugList.md"
        bugs.write_text(bugs.read_text().split("\n## BUG-")[0] + f"""
本轮零新增
## 历史缺陷回归
| BUG-01 P1 | TC-01 | 已验证 | 0/1 | 已验证修复（原路径） | {GAP} | 成功 |
| BUG-02 P1 | TC-02 | 异常 | 1/1 | 仍复现 | {GAP} | 待修复 |
| BUG-03 P1 | TC-03 | 受阻 | 不适用 | 阻塞 | {GAP} | 待解锁 |
""")
        report = run / "TestReport.md"
        text = re.sub(r"(?m)^\| \{\{数量\}\}.*首轮原缺陷.*", "| 1 | 1 | 0 | 1 | 3 |", report.read_text())
        text = re.sub(r"(?m)^\| \{\{数量\}\}.*独立新增.*", "| 0 | 0 | 0 | 0 | 0 |", text)
        text = text.replace("{{FAIL / INCONCLUSIVE / PASS，实测后选一项}}", "FAIL")
        report.write_text(re.sub(r"\{\{.*?\}\}", "完成", text))
        cases = run / "TestCases.md"
        cases.write_text(cases.read_text() + """
| TC-01 | 回归 | BUG-01 EXP-012 | 余额 | 对照 | 正常 | 正常 | PASS | 记录 |
| TC-02 | 回归 | BUG-02 EXP-012 | 余额 | 对照 | 正常 | 异常 | FAIL | 记录 |
| TC-03 | 回归 | BUG-03 | 余额 | 对照 | 正常 | 受阻 | BLOCKED | 补验 |
""")
        (run / "FeatureList.md").unlink()
        self.delivery(run)
        for label in ("新增缺陷 0", "已验证修复 1", "BUG-02 仍复现", "BUG-03 阻塞"):
            self.assertIn(label, self.block(run))
        self.assertNotIn("未引用", self.block(run))
        cases.write_text(cases.read_text().replace("PASS | 记录", "PASS | 待取证"))
        self.retro(run)
        self.assertIn("BUG-01 修复结论待核对关联用例 TC-01", self.block(run))
        self.assertIn("完整首轮", self.retro(run, "--feedback", error=True))
        self.assertEqual(before, self.cli("stats", "--json"))
