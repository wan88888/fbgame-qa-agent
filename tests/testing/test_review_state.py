"""Exercise the actual CLI on isolated seven-file runs, with no account or browser access."""
import json

from tests.testing.test_review_memory import ProjectFixture

HOME = "| S-01 | - | - | 定位 | - | 首页 | 金币=100 通关=2 体力=3 | - |"
PLAY = "| S-02 | F-01 | 首页 | 开局 | 首局 | 棋盘 | 金币=100(0) 体力=2(-1) | TC-01 |"
CLAIM = "| S-03 | F-02 | 棋盘 | 领奖 | 首胜 | 结算 | 金币=120(+20) 通关=3 | TC-02 |"
ROUTE = "| S-04 | F-02 | 棋盘 | 领奖 | 首胜 | 待测 | - | - |"
FEATURES = """
| F-01 | 新手引导 | 首页 | 是 | TC-01 | 初局 |
| F-02 | 奖励到账 | 结算 | 是 | TC-02 | 已核 |
| F-03 | 转盘 | 首页 | 否 | - | 【待解锁】【回访 通关>=3】 |
"""
CASES = """
| TC-01 | 专项 | F-01 | 关卡 | 开局 | 可玩 | 进入 | PASS | private-evidence |
| TC-02 | 常规 | F-02 | 结算 | 领奖 | 20 | 已领 | PASS | 记录 |
"""


class StateTests(ProjectFixture):
    def command(self, action, run, *args, error=False):
        return self.cli(action, run, *args, tool="review_run", error=error)

    def data(self, run):
        return json.loads(self.command("state", run, "--json"))

    def add(self, run, *lines):
        path = run / "FeatureList.md"
        path.write_text(path.read_text().replace("\n## 完整提审逐页核对", "\n".join(lines)+"\n\n## 完整提审逐页核对"))

    def change(self, run, old, new, name="FeatureList.md"):
        path = run / name
        text = path.read_text()
        self.assertIn(old, text)
        path.write_text(text.replace(old, new))

    def ready(self, *lines):
        run = self.start()
        for name, text in (("FeatureList.md", FEATURES), ("TestCases.md", CASES)):
            path = run / name
            path.write_text(path.read_text() + text)
        self.add(run, *lines)
        return run

    def test_blind_read_only_graph_and_threshold_not_proof(self):
        run = self.ready(HOME)
        before = self.data(run)
        self.assertEqual(before["gaps"], {"回访条件未到": ["F-03"]})
        self.add(run, PLAY)
        self.assertEqual(self.data(run)["gaps"]["回访缺读数"], ["F-03"])
        self.add(run, CLAIM)
        for name in ("BugList.md", "TestReport.md", "PromptValidation.md", "ReviewChecklist.md"):
            (run / name).unlink()
        origin = {p: p.read_bytes() for p in run.rglob("*") if p.is_file()}
        data = self.data(run)
        self.assertEqual(data["pages"], ["棋盘", "结算", "首页"])
        self.assertEqual((data["event"], data["page"], data["counts"]), ("S-03", "结算", {"PASS": 2}))
        self.assertEqual(data["values"], {"通关": "3", "金币": "120"})
        self.assertEqual([c["actual"] for c in data["changes"]], ["0", "-1", "20"])
        self.assertEqual(data["gaps"], {"回访条件已到": ["F-03"]})
        self.assertEqual(data["revisits"][0]["conditions"][0]["value"], "3")
        self.assertNotIn("private-", str(data))
        out = self.command("explore", run)
        self.assertIn("建议下一步 · F-03 · 回访条件已到", out)
        self.assertIn("核实入口是否已开放", out)
        self.assertNotIn("EXP-0", out.split("建议下一步")[1].splitlines()[0])
        self.assertEqual(origin, {p: p.read_bytes() for p in run.rglob("*") if p.is_file()})
        self.change(run, "【待解锁】【回访 通关>=3】", "【可回访】")
        self.assertIn("建议下一步 · F-03 · 可回访", self.command("explore", run))

    def test_multiple_gates_time_boundary_and_protection(self):
        run = self.ready(HOME)
        self.change(run, "【回访 通关>=3】", "【回访 通关>=2】【回访 体力<=3】【回访 时刻>=4102444800】")
        self.assertIn("回访条件未到", self.data(run)["gaps"])
        self.change(run, "4102444800", "1000000000")
        self.assertIn("回访条件已到", self.data(run)["gaps"])
        self.change(run, "【待解锁】", "【受阻】【待解锁】")
        self.assertNotIn("回访条件已到", self.data(run)["gaps"])
        self.change(run, "【受阻】", "【历史】")
        self.assertNotIn("回访条件已到", self.command("explore", run))

    def test_dedup_by_start_action_condition_and_current_page(self):
        run = self.ready(HOME, PLAY, CLAIM, ROUTE,
                         "| S-05 | F-02 | 棋盘 | 领奖 | 重玩 | 待测 | - | - |",
                         "| S-06 | F-02 | 结算 | 领奖 | 首胜 | 待测 | - | - |")
        self.change(run, "通关>=3", "通关>=5")
        data = self.data(run)
        self.assertEqual(data["counts"], {"PASS": 2, "待测": 2})
        self.assertEqual(data["gaps"]["同条件已测"], ["S-04"])
        self.assertEqual(data["gaps"]["待测路径"], ["S-06", "S-05"])
        self.assertIn("建议下一步 · S-06 · 待测路径", self.command("explore", run))
        graph = self.command("state", run, "--mermaid")
        self.assertEqual(graph.count("-->"), 2)
        self.assertIn("S-03 · F-02 · 领奖 · 首胜 · TC-02 · PASS", graph)
        self.assertNotIn("S-06", graph)
        self.add(run, "| S-07 | F-02 | 结算 | 领奖 | 首胜 | 首页 | 金币=120(0) | TC-02 |")
        self.assertEqual(self.data(run)["gaps"]["待测路径"], ["S-05"])
        self.change(run, "NOT TESTED | | |", "NOT TESTED | | 样本仅验证路径 |", "ReviewChecklist.md")
        self.assertIn("路径有结果与依据 3/4", self.command("summary", run))
        self.assertIn("合计 2", self.command("summary", run))

    def test_decimal_discrepancy_review_and_missing_baseline(self):
        run = self.ready(HOME, PLAY, CLAIM.replace("120(+20)", "119.75(+20)"))
        data = self.data(run)
        self.assertEqual(data["changes"][-1]["actual"], "19.75")
        self.assertIn("建议下一步 · S-03 · 收支不符", self.command("explore", run))
        self.change(run, "已核 |", "【一次性】 |")
        self.assertIn("建议下一步 · F-02 · 一次性", self.command("explore", run))
        self.change(run, "【一次性】 |", "已复核 |")
        self.change(run, "| PASS | 记录", "| FAIL | BUG-01 证据 【已核 S-03】", "TestCases.md")
        data = self.data(run)
        self.assertIn("收支已复核", data["gaps"])
        self.assertEqual(data["counts"]["FAIL"], 1)
        self.assertIn("建议下一步 · F-03", self.command("explore", run))
        self.change(run, "【已核 S-03】", "", "TestCases.md")
        self.change(run, "金币=100(0)", "金币=?")
        self.assertIn("收支缺基数", self.data(run)["gaps"])
        self.change(run, "金币=?", "金币=100")
        self.change(run, "F-02 | 棋盘", "F-02 | 商店")
        data = self.data(run)
        self.assertIn("页面不连续", data["gaps"])
        self.assertIsNone(data["changes"][-1]["actual"])

    def test_unknown_outcome_blocks_plan_until_relocated(self):
        run = self.ready(HOME, "| S-02 | F-02 | 首页 | 领取 | 首次 | 未知 | - | - |")
        self.change(run, "初局 |", "【一次性】 |")
        out = self.command("explore", run)
        self.assertIn("建议下一步 · S-02 · 结果未知", out)
        self.assertNotIn("通用经验提示", out)
        self.assertIsNone(self.data(run)["page"])
        self.add(run, "| S-03 | - | - | 定位 | - | 首页 | 金币=110 | - |")
        self.assertIn("建议下一步 · F-01 · 一次性", self.command("explore", run))
        self.assertEqual(self.data(run)["changes"], [])
        self.assertEqual(self.data(run)["gaps"]["路径缺证"], ["S-02"])

    def test_incomplete_and_blocked_paths_cannot_suppress_evidence_or_launch(self):
        run = self.ready(HOME, PLAY, CLAIM, ROUTE, "| S-05 | F-03 | 首页 | 打开 | 首次 | 待测 | - | - |")
        self.change(run, "PASS | 记录", "PASS | 待补", "TestCases.md")
        data = self.data(run)
        self.assertNotIn("同条件已测", data["gaps"])
        self.assertEqual(data["gaps"]["路径缺证"], ["S-03"])
        self.assertEqual(data["gaps"]["路径受阻"], ["S-05"])
        self.assertIn("建议下一步 · TC-02", self.command("explore", run))
        self.change(run, "待测 | - | - |", "受阻 | - | - |")
        self.assertNotIn("待测路径", self.data(run)["gaps"])

    def test_resume_checks_identity_and_never_touches_account_or_changes_refresh(self):
        run = self.ready(HOME, PLAY)
        self.change(run, "已用刷新（测试 / 恢复） | 未核实", "已用刷新（测试 / 恢复） | 1 / 0", "TestTask.md")
        before = {p: p.read_bytes() for p in run.iterdir() if p.is_file()}
        out = self.command("resume", run, "--game", "private-game", "--build", "test")
        self.assertIn("最近记录 S-02 棋盘", out)
        self.assertIn("1 / 0", out)
        self.assertIn("不得开页", out)
        self.assertFalse((self.root / "validation/.tab-sessions").exists())
        self.assertEqual(before, {p:p.read_bytes() for p in run.iterdir() if p.is_file()})
        for k in ("--game", "--build"):
            self.assertIn("构建不符", self.command("resume", run, k, "wrong", error=True))
        other = self.start(1797600000)
        (run / "TestCases.md").write_bytes((other / "TestCases.md").read_bytes())
        self.assertIn("不符", self.command("resume", run, error=True))

    def test_regression_resume_uses_only_original_bug_scope(self):
        first = self.finalized()
        run = self.start(1797600000, "--baseline", first)
        (run / "FeatureList.md").unlink()
        self.assertIn("仅用于完整首轮", self.command("state", run, error=True))
        out = self.command("resume", run)
        self.assertIn("BUG-01", out)
        self.assertNotIn("待测路径", out)

    def test_invalid_or_sensitive_data_never_enter_output(self):
        run = self.ready(HOME, PLAY)
        path = run / "FeatureList.md"
        original = path.read_text()
        for bad in (PLAY.replace("S-02", "S-01"), PLAY.replace("TC-01", "TC-99"),
                    PLAY.replace("TC-01", "TC-02"), PLAY.replace("棋盘", "https://private.invalid"),
                    PLAY.replace("金币=100(0)", "金币=1 金币=2"), PLAY.replace("体力=2(-1)", "体力=NaN"),
                    PLAY.replace("F-01", "F-99"), PLAY.rstrip("|")):
            path.write_text(original.replace(PLAY, bad))
            self.assertNotIn("private.invalid", self.command("state", run, error=True))
        path.write_text(original.replace("通关>=3", "通关>bad"))
        self.assertIn("回访条件", self.command("explore", run, error=True))

    def test_retro_reports_only_counts_and_gaps(self):
        run = self.finalized()
        path = run / "FeatureList.md"
        path.write_text(path.read_text()+FEATURES)
        self.add(run, HOME, PLAY, CLAIM.replace("结算", "私密页面").replace("120(+20)", "115(+20)"))
        self.change(run, "NOT TESTED | | |", "NOT TESTED | | 样本仅验证复盘 |", "ReviewChecklist.md")
        self.command("summary", run)
        self.cli(run, tool="review_retro")
        block = (run / "PromptValidation.md").read_text().partition("<!-- auto-review:start -->")[2].partition("<!-- auto-review:end -->")[0]
        self.assertIn("收支不符 · S-03", block)
        self.assertIn("回访条件已到 · F-03", block)
        self.assertNotIn("私密页面", block)
        self.assertNotIn("115", block)
