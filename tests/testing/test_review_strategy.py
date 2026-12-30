"""End-to-end local ranking experiments. No Chrome, live QA records or account state."""
import json

from tests.testing.test_review_memory import ProjectFixture

START = 1797500000
MISS = """
| BUG-01、BUG-02 | Q-01 | 有效 | P1 | - | 是 | private-proof |
| BUG-03 | - | 忽略 | - | - | - | private-proof |
| - | Q-02 | 有效 | P2 | 场景遗漏 | - | private-proof 【同类 EXP-027】 |
"""
HIT = """
| BUG-01、BUG-02 | Q-01 | 有效 | P1 | - | 是 | private-proof |
| BUG-03 | Q-02 | 有效 | P2 | - | 是 | private-proof 【同类 EXP-027】 |
"""


class StrategyTests(ProjectFixture):
    def strategy(self, *args, error=False):
        return self.cli(*args, tool="review_strategy", error=error)

    def explore(self, run):
        return self.cli("explore", run, tool="review_run")

    def feedback(self, run):
        return self.cli(run, "--feedback", tool="review_retro")

    def edit(self, run, old, new, file="PromptValidation.md"):
        path = run / file
        text = path.read_text()
        self.assertIn(old, text)
        path.write_text(text.replace(old, new))

    def sample(self, n=0, *, game="private-game", pair="-", hit=False, control=False):
        options = (["--control"] if control else ["--trial"]) if pair != "-" else []
        run = self.finalized(START+n*100, *options)
        if game != "private-game":
            for path in run.glob("*.md"):
                self.edit(run, "private-game", game, path.name)
        self.edit(run, "对照进度 | 待人工对照", "对照进度 | 完整")
        self.edit(run, "QA 原编号数 | -", "QA 原编号数 | 2")
        self.edit(run, "评估分组 | -", "评估分组 | 桌面真实-01")
        self.edit(run, "版本配对 | -", "版本配对 | " + pair)
        self.edit(run, "\n## 样本", (HIT if hit else MISS) + "\n## 样本")
        if hit:
            self.edit(run, "F-01 EXP-012 | 余额 | 重做", "F-01 EXP-027 | 余额 | 重做", "TestCases.md")
            self.edit(run, "BUG-01、BUG-03", "BUG-03 private-proof 【提前 EXP-027】", "TestCases.md")
        return run

    def begin(self):
        origin = self.sample()
        self.assertIn("EXP-027", self.strategy("candidates"))
        self.assertIn("试用 EXP-027", self.strategy("trial", "EXP-027"))
        return origin

    def pair(self, n):
        options = dict(game=f"private-other-{n}", pair=f"PAIR-{n:03d}")
        return self.sample(n*2, control=True, **options), self.sample(n*2+1, hit=True, **options)

    def test_blind_plan_changes_on_progress_and_respects_unavailable_and_regression(self):
        run = self.start()
        features = run / "FeatureList.md"
        features.write_text(features.read_text()+"""
| F-01 | 冷却 | private-signal | 是 | - | 【一次性】【受阻】 |
| F-02 | 末步 | 结算 | 是 | - | 【一次性】 |
| F-03 | 领取 | 结算 | 是 | - | 【可回访】 |
| F-04 | 道具 | 商店 | 是 | TC-01 | 已记录 |
""")
        cases = run / "TestCases.md"
        cases.write_text(cases.read_text()+"\n| TC-01 | 常规 | F-04 | 原局 | 操作 | 正常 | 无资格 | BLOCKED | 停点 |\n")
        for name in ("TestReport.md", "PromptValidation.md", "BugList.md"):
            (run / name).unlink()
        self.assertIn("建议下一步 · F-02 · 一次性", self.explore(run))
        self.edit(run, "【一次性】 |", "已核对 |", "FeatureList.md")
        cases.write_text(cases.read_text()+"| TC-02 | 常规 | F-02 EXP-004 | 原局 | 操作 | 正常 | 正常 | PASS | 待补 |\n")
        self.assertIn("建议下一步 · TC-02", self.explore(run))
        self.edit(run, "待补", "证据", "TestCases.md")
        out = self.explore(run)
        self.assertIn("建议下一步 · F-03", out)
        for token in ("private-signal", "EXP-004", "EXP-027", "EXP-025"):
            self.assertNotIn(token, out)
        first = self.finalized(START+300)
        regression = self.start(START+400, "--baseline", first)
        self.assertNotIn("建议下一步", self.explore(regression))
        self.assertIn("探索策略 | 专项回归", (regression / "TestTask.md").read_text())

    def test_feedback_proposals_are_read_only_and_recomputed_after_correction(self):
        run = self.sample()
        self.feedback(run)
        self.assertIn("排序候选 EXP-027", (run / "PromptValidation.md").read_text())
        self.assertIn("策略 默认", self.strategy("status"))
        self.strategy("trial", "EXP-012", error=True)
        self.edit(run, "场景遗漏", "取证不足")
        self.feedback(run)
        self.assertNotIn("排序候选", (run / "PromptValidation.md").read_text())
        self.strategy("trial", "EXP-027", error=True)
        self.edit(run, "取证不足", "场景遗漏")
        self.edit(run, "进度 | 完整", "进度 | 部分")
        self.strategy("trial", "EXP-027", error=True)
        self.edit(run, "进度 | 部分", "进度 | 完整")
        self.edit(run, "F-01 EXP-012", "F-01 EXP-027", "TestCases.md")
        self.strategy("trial", "EXP-027", error=True)
        self.assertFalse((self.root / "validation/.strategy").exists())

    def test_trial_is_frozen_and_only_changes_tied_matches(self):
        self.begin()
        self.strategy("trial", "EXP-027", error=True)
        trial = self.start(START+10, "--trial")
        self.assertIn("探索策略 | 默认", (self.start(START+12) / "TestTask.md").read_text())
        control = self.start(START+20, "--control")
        for run in (trial, control):
            file = run / "FeatureList.md"
            file.write_text(file.read_text()+"""
| F-01 | 三消 | 入口 | 是 | - | 【一次性】 |
| F-02 | 冷却 | 原局 | 是 | - | 正常 |
| F-03 | 余额不足 | 原局 | 是 | - | 正常 |
""")
        base, out = self.explore(control), self.explore(trial)
        self.assertNotIn("同级建议提前", base)
        self.assertLess(base.index("EXP-012 F-03"), base.index("EXP-027 F-02"))
        self.assertIn("同级建议提前 EXP-027", out)
        self.assertLess(out.index("EXP-001 F-01"), out.index("EXP-027 F-02"))
        self.assertLess(out.index("EXP-027 F-02"), out.index("EXP-012 F-03"))
        self.assertIn("默认", self.strategy("rollback"))
        self.assertEqual(self.explore(trial), out)
        self.assertIn("探索策略 | 默认", (self.start(START+30) / "TestTask.md").read_text())
        self.index.write_text(self.index.read_text().replace('"启用"', '"停用"'))
        self.assertNotIn("同级建议提前", self.explore(trial))
        for token in (b"private-", str(self.root).encode(), b"BUG-"):
            self.assertNotIn(token, (self.root / "validation/.strategy/policy.sqlite3").read_bytes())

    def test_matched_trials_require_independent_evidence_and_support_rollback(self):
        self.begin()
        self.pair(1)
        self.strategy("adopt", "EXP-027", error=True)
        self.assertIn("不足两款", self.strategy("verify"))
        a, b = self.pair(2)
        self.feedback(b)
        self.assertIn("提前采用并确认同类命中 1 项", (b / "PromptValidation.md").read_text())
        self.edit(a, "首轮总秒数 | -", "首轮总秒数 | 100")
        self.edit(b, "首轮总秒数 | -", "首轮总秒数 | 120")
        verified = self.strategy("verify")
        self.assertIn("达到试用验证条件", verified)
        self.assertIn("用时变化 +20 秒", verified)
        self.assertNotIn("private-", verified)
        for run in (a, b):
            self.edit(run, "桌面真实-01", "移动模拟-02")
        self.strategy("adopt", "EXP-027", error=True)
        for run in (a, b):
            self.edit(run, "移动模拟-02", "桌面真实-01")
        self.edit(b, "private-proof 【提前", "【提前", "TestCases.md")
        self.strategy("adopt", "EXP-027", error=True)
        self.edit(b, "【提前", "private-proof 【提前", "TestCases.md")
        self.edit(b, "【提前 EXP-027】", "无提前", "TestCases.md")
        self.strategy("adopt", "EXP-027", error=True)
        self.edit(b, "无提前", "【提前 EXP-027】", "TestCases.md")
        self.edit(a, "进度 | 完整", "进度 | 部分")
        self.assertIn("完整对照 3 轮", self.strategy("verify"))
        self.strategy("adopt", "EXP-027", error=True)
        self.edit(a, "进度 | 部分", "进度 | 完整")
        self.assertIn("采用 EXP-027", self.strategy("adopt", "EXP-027"))
        adopted = self.sample(10, game="private-later")
        self.assertIn("采用后仍有同类漏测", self.strategy("verify"))
        data = json.loads(self.cli("--all", "--json", tool="review_evaluation"))
        self.assertEqual(len(data["groups"]), 4)
        self.strategy("rollback")
        self.assertIn("探索策略 | 采用", (adopted / "TestTask.md").read_text())
        self.assertIn("策略 默认", self.strategy("status"))

    def test_source_leakage_changed_catalog_and_worse_outcome_block_adoption(self):
        origin = self.begin()
        a, b = self.pair(1)
        self.pair(2)
        self.edit(b, "正常 | PASS | 记录", "正常 | BLOCKED | 记录", "TestCases.md")
        self.assertIn("出现退步", self.strategy("verify"))
        self.strategy("adopt", "EXP-027", error=True)
        self.edit(origin, "场景遗漏", "时间不足")
        self.assertIn("来源已更正", self.strategy("verify"))
        self.edit(origin, "时间不足", "场景遗漏")
        for path in origin.glob("*.md"):
            self.edit(origin, "private-game", "private-other-1", path.name)
        self.assertIn("使用了来源游戏", self.strategy("verify"))
        self.index.write_text(self.index.read_text().replace('"冷却"', '"延迟冷却"'))
        self.assertIn("来源已变化", self.strategy("verify", error=True))
        self.assertIn("探索策略 | 默认", (self.start(START+5000) / "TestTask.md").read_text())
        out = self.cli("start", "--start", str(START+6000), "--game", "demo", "--build", "1", "--trial",
                       tool="review_run", error=True)
        self.assertIn("策略配置不可用", out)
        self.strategy("rollback")
