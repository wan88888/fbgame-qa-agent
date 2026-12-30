"""Exercise evaluation against generated records only, without touching local QA history."""
import json
import re
import shutil

from tests.testing.test_review_memory import ProjectFixture

DAY = 86400
START = 1797500000
OLD, NEW = "V3.3.0", "V3.4.0"
COMPARE = ("--compare", OLD, NEW)
ISSUES = """
| BUG-01、BUG-02 | Q-01 | 有效 | P1 | - | 是 | private-human 【同类 EXP-027】 |
| BUG-03 | - | 误报 | - | - | - | private-proof |
| - | Q-02 | 有效 | P0 | 场景遗漏 | - | private-note 【同类 EXP-027】 |
"""


class EvaluationTests(ProjectFixture):
    def sample(self, epoch=START, *, issues=ISSUES, group="桌面真实-01", pair="-", version=NEW):
        run = self.finalized(epoch)
        path = run / "PromptValidation.md"
        text = path.read_text().replace("对照进度 | 待人工对照", "对照进度 | 完整")
        text = text.replace("QA 原编号数 | -", "QA 原编号数 | 2")
        text = text.replace("评估分组 | -", "评估分组 | " + group).replace("版本配对 | -", "版本配对 | " + pair)
        path.write_text(text.replace("\n## 样本", issues + "\n## 样本"))
        if version != NEW:
            for path in run.glob("*.md"):
                path.write_text(path.read_text().replace(NEW, version))
        return run

    @staticmethod
    def edit(run, old, new, name="PromptValidation.md"):
        path = run / name
        text = path.read_text()
        assert old in text
        path.write_text(text.replace(old, new))

    def evaluate(self, *args, error=False):
        return self.cli(*args, tool="review_evaluation", error=error)

    def data(self, *args):
        return json.loads(self.evaluate(*args, "--json"))

    def test_feedback_and_recalculation_do_not_count_retroactive_labels(self):
        run = self.sample()
        self.edit(run, "同条件功能 | -", "同条件功能 | 3/4")
        self.cli(run, "--feedback", tool="review_retro")
        block = (run / "PromptValidation.md").read_text().partition("<!-- auto-review:end -->")[0]
        for label in ("首轮自我评估", "同条件缺陷漏测率 1/2", "误报率 1/2", "功能漏测率 1/4", "严重漏报 1"):
            self.assertIn(label, block)
        before = {p: p.read_bytes() for p in run.iterdir() if p.is_file()}
        row = self.data(run, run)["groups"][0]
        self.assertEqual(row["strategies"], {"EXP-012": dict(cases=3, hits=1, false_positives=1,
                                                              hit_rate=dict(n=1, d=1, value=1))})
        self.assertEqual(row["classified"], 2)
        self.assertEqual(row["rates"]["同类重复漏测率"]["d"], 0)
        self.assertIsNone(row["mean_seconds"])
        self.assertEqual(row["blocked_cases"], 1)
        self.assertEqual(before, {p: p.read_bytes() for p in run.iterdir() if p.is_file()})
        self.edit(run, "误报 | -", "有效 | P2")
        self.assertEqual(self.data(run)["groups"][0]["rates"]["误报率"], dict(n=0, d=2, value=0))

    def test_weighted_totals_and_strategy_denominators(self):
        a = self.sample()
        b = self.sample(START+DAY, issues=ISSUES.replace("误报 | -", "有效 | P2"))
        for run, time, features in ((a, "100", "2/2"), (b, "200", "2/8")):
            self.edit(run, "首轮总秒数 | -", "首轮总秒数 | " + time)
            self.edit(run, "同条件功能 | -", "同条件功能 | " + features)
        self.edit(b, "F-01 EXP-012 | 余额", "F-01 | 余额", "TestCases.md")
        self.edit(b, "F-01 | 余额 | 对照 | 正常 | 正常", "F-01 EXP-012 | 余额 | 对照 | 正常 | 正常", "TestCases.md")
        row = self.data(b, a)["groups"][0]
        self.assertEqual(row["rates"]["检出率"], dict(n=3, d=5, value=0.6))
        self.assertEqual(row["rates"]["误报率"]["d"], 4)
        self.assertEqual(row["rates"]["功能漏测率"]["value"], 0.6)
        self.assertEqual(row["rates"]["同类重复漏测率"], dict(n=1, d=2, value=0.5))
        self.assertEqual(row["recurring"], {"EXP-027": dict(n=1, d=2, value=0.5)})
        self.assertEqual(row["strategies"]["EXP-012"]["hit_rate"], dict(n=1, d=2, value=0.5))
        self.assertEqual((row["mean_seconds"], row["mean_game_seconds"]), (150, 150))
        self.assertEqual(row["reasons"]["场景遗漏"], 2)
        for output in (self.evaluate("--all"), self.evaluate("--all", "--json")):
            for secret in ("private-", "Q-01", "BUG-01", str(self.root), a.name):
                self.assertNotIn(secret, output)
        self.assertFalse(self.db.exists())

    def test_no_implicit_pooling_and_no_same_day_history(self):
        self.sample()
        self.sample(START+3)
        self.sample(START+DAY, group="移动模拟-01")
        self.sample(START+2*DAY, group="-")
        self.sample(START+3*DAY, group="-")
        rows = self.data("--all")["groups"]
        self.assertEqual(len(rows), 4)
        self.assertTrue(all(x["rates"]["同类重复漏测率"]["value"] is None for x in rows))

    def test_only_final_independent_pairs_and_explicit_missing_denominators(self):
        pending = self.finalized()
        partial = self.sample(START+DAY)
        self.edit(partial, "进度 | 完整", "进度 | 部分")
        stage = self.sample(START+2*DAY)
        self.edit(stage, "报告进度 | 完成", "报告进度 | 阶段性", "TestReport.md")
        self.start(START+3*DAY, "--baseline", pending)
        data = self.data("--all", *COMPARE)
        self.assertEqual(data["excluded_runs"], {"专项回归": 1, "部分": 1, "待人工对照": 1, "未完成": 1})
        self.assertEqual(data["groups"], [])
        self.assertEqual(data["comparison"]["groups"], [])
        self.assertIn("无法评估", self.evaluate("--all"))
        zero = self.sample(START+4*DAY, issues="")
        self.edit(zero, "QA 原编号数 | 2", "QA 原编号数 | 0")
        bugs = zero / "BugList.md"
        bugs.write_text(bugs.read_text().partition("\n## BUG-")[0] + "\n本轮零新增\n")
        self.edit(zero, "| 0 | 3 | 0 | 0 | 3 |", "| 0 | 0 | 0 | 0 | 0 |", "TestReport.md")
        cases = zero / "TestCases.md"
        cases.write_text(re.sub(r"(?m)^.*FAIL.*$", "", cases.read_text()))
        row = self.data(zero)["groups"][0]
        self.assertTrue(all(m["value"] is None for m in row["rates"].values()))
        self.assertEqual(row["strategies"]["EXP-012"]["hit_rate"]["value"], 0)

    def test_pairing_requires_matching_conditions_and_excludes_unpaired_rounds(self):
        a = self.sample(pair="PAIR-001", version=OLD)
        b = self.sample(START+DAY, pair="PAIR-001", issues=ISSUES.replace(
            "BUG-03 | - | 误报 | - | - | - | private-proof |\n| - | Q-02 | 有效 | P0 | 场景遗漏",
            "BUG-03 | Q-02 | 有效 | P0 | -"))
        self.sample(START+2*DAY)
        self.edit(a, "首轮总秒数 | -", "首轮总秒数 | 500")
        self.assertIn("无双方计时完整", self.evaluate(a, b, *COMPARE))
        self.edit(b, "首轮总秒数 | -", "首轮总秒数 | 400")
        data = self.data("--all", *COMPARE)["comparison"]
        self.assertEqual(data["excluded_runs"], {"未登记配对": 1})
        row, = data["groups"]
        self.assertEqual(row["pairs"], 1)
        self.assertEqual(row["current"]["recurring"], {"EXP-027": dict(n=0, d=2, value=0)})
        self.assertEqual(row["baseline"]["recurring"], {})
        self.assertEqual((row["mean_delta_seconds"], row["timed_pairs"]), (-100, 1))
        self.assertEqual(row["delta_pp"], {"检出率": 50, "缺陷漏测率": -50, "误报率": -50, "P0/P1 检出率": 50})
        self.assertIn("+50.00 个百分点", self.evaluate(a, b, *COMPARE))
        self.edit(b, "默认不限时", "15 分钟（用户指定）", "TestTask.md")
        self.assertEqual(self.data(a, b, *COMPARE)["comparison"]["excluded_runs"], {"条件或问题基数不符": 2})
        self.assertIn("没有合格配对", self.evaluate(a, b, *COMPARE))
        self.sample(START+3*DAY, pair="PAIR-001")
        self.assertIn("同一版本出现多轮", self.evaluate("--all", *COMPARE, error=True))

    def test_scan_excludes_all_copies_and_skips_links(self):
        run = self.sample()
        self.assertIn("](../../../../scripts/README.md#首轮自我评估)", (run / "PromptValidation.md").read_text())
        duplicate = run.parent / "duplicate"
        shutil.copytree(run, duplicate)
        self.edit(duplicate, "误报 | -", "有效 | P1")
        (run.parent / "alias").symlink_to(run, target_is_directory=True)
        result = self.data("--all")
        self.assertEqual(result["complete"], 0)
        self.assertEqual(result["excluded_runs"], {"重复目录": 2})
        self.assertEqual(self.data(run)["complete"], 1)

    def test_unknown_legacy_groups_and_separate_game_weighting(self):
        a, b, c = [self.sample(START+i*DAY) for i in range(3)]
        for run, seconds in zip((a, b, c), (100, 300, 800)):
            self.edit(run, "首轮总秒数 | -", f"首轮总秒数 | {seconds}")
        for path in c.glob("*.md"):
            path.write_text(path.read_text().replace("private-game", "private-other"))
        row, = self.data("--all")["groups"]
        self.assertEqual((row["mean_game_seconds"], row["mean_seconds"]), (500, 400))
        self.edit(c, "| 评估分组 | 桌面真实-01 |\n| 版本配对 | - |", "")
        self.assertEqual(len(self.data("--all")["groups"]), 2)
        self.edit(a, "进度 | 完整 |", "进度 | 完整 |\n| 对照进度 | 完整 |")
        self.assertIn("字段重复", self.evaluate(a, error=True))

    def test_reject_bad_metadata_and_ambiguous_copies(self):
        run = self.sample()
        copy = self.root / "copy"
        shutil.copytree(run, copy)
        self.assertIn("重复", self.evaluate(run, copy, error=True))
        path = run / "PromptValidation.md"
        original = path.read_text()
        for old, bad in (("桌面真实-01", "private-label"), (NEW, OLD), ("EXP-027", "EXP-999"),
                         ("【同类 EXP-027】", "【同类 EXP-027】【同类 EXP-012】"), ("Q-02", "Q-01")):
            path.write_text(original.replace(old, bad))
            self.evaluate(run, error=True)
            self.assertEqual(self.data("--all")["complete"], 0)
            self.cli(run, "--feedback", tool="review_retro", error=True)
            self.assertEqual(path.read_text(), original.replace(old, bad))
        self.assertFalse(self.db.exists())
