"""Fixed local scheduling scenarios. No account, live lock table, player or feedback."""

import json
import sys
import time
from pathlib import Path
from zipfile import ZipFile

from test_overview import change, payload
from test_review_memory import ProjectFixture
from test_review_retro import GAP
from test_review_state import CASES, CLAIM, FEATURES, HOME, PLAY

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import review_schedule as scheduler

JOURNAL = "checkpoints.json"


class ScheduleTests(ProjectFixture):
    def command(self, *args, error=False):
        return self.cli(*args, tool="review_run", error=error)

    def ready(self, *lines):
        run = self.start()
        features = run / "FeatureList.md"
        text = features.read_text().replace(
            "\n## 完整提审逐页核对", "\n".join(lines) + "\n\n## 完整提审逐页核对"
        )
        features.write_text(text + FEATURES)
        cases = run / "TestCases.md"
        cases.write_text(cases.read_text() + CASES)
        change(run, "TestTask.md", "| 未核实 |", "| 0 / 0 |")
        return run

    def save(self, run, *args, error=False):
        return self.command("checkpoint", run, *args, error=error)

    def plan(self, run):
        return json.loads(self.command("schedule", run, "--json"))

    def test_priority_conditional_revisit_and_read_only(self):
        run = self.ready(HOME, PLAY, CLAIM)
        change(run, "FeatureList.md", "初局 |", "【一次性】 |")
        (run / "PromptValidation.md").unlink()
        (run / "BugList.md").unlink()
        before = {p: p.read_bytes() for p in run.iterdir() if p.is_file()}
        report = self.plan(run)
        self.assertEqual([v["target"] for v in report["queue"][:2]], ["F-01", "F-03"])
        self.assertEqual(report["waits"][0]["status"], "回访条件已到")
        self.assertNotIn("private-", str(report))
        self.assertEqual(before, {p: p.read_bytes() for p in run.iterdir() if p.is_file()})
        change(run, "FeatureList.md", "通关>=3", "通关>=4")
        self.assertNotIn("F-03", str(self.plan(run)["queue"]))
        self.assertFalse(self.db.exists())

    def test_interrupt_resume_and_refresh_rollback(self):
        run = self.ready(HOME, PLAY)
        change(run, "TestTask.md", "| 0 / 0 |", "| 1 / 0 |")
        self.save(run, "--stage", "中断", "--tc", "TC-01")
        original = (run / JOURNAL).read_bytes()
        resumed = self.command("resume", run)
        self.assertIn("断点读数", resumed)
        self.assertNotIn("建议下一步", resumed)
        self.assertEqual(original, (run / JOURNAL).read_bytes())
        self.save(run, "--stage", "现场复核")
        self.assertTrue(self.plan(run)["queue"])
        change(run, "TestTask.md", "| 1 / 0 |", "| 0 / 0 |")
        self.assertIn("刷新累计回退", str(self.plan(run)["hold"]))
        self.assertIn("回退", self.save(run, error=True))

    def test_missing_case_changed_readings_and_swapped_run(self):
        run = self.ready(HOME)
        self.save(run, "--tc", "TC-01")
        change(run, "FeatureList.md", "金币=100", "金币=200")
        self.assertIn("读数发生变化", str(self.plan(run)["hold"]))
        change(run, "TestCases.md", "TC-01", "TC-99")
        self.assertIn("用例缺失", str(self.plan(run)["hold"]))
        other = self.start(1797600000)
        (other / JOURNAL).write_bytes((run / JOURNAL).read_bytes())
        self.assertIn("身份", self.command("resume", other, error=True))

    def test_loading_threshold_and_charged_refresh(self):
        run = self.ready(HOME)
        self.save(run, "--incident", "加载0%", "--seconds", "30")
        self.assertIn("尚未超过", str(self.plan(run)["hold"]))
        self.save(run, "--resolve", "E-001", "--result", "已恢复")
        self.save(run, "--incident", "加载0%", "--seconds", "31")
        self.assertIn("恢复刷新一次", str(self.plan(run)["hold"]))
        change(run, "TestTask.md", "| 0 / 0 |", "| 0 / 1 |")
        self.assertIn("不再刷新", str(self.plan(run)["hold"]))
        self.save(run, "--resolve", "E-003", "--result", "未恢复")
        self.assertIn("不重复尝试", str(self.plan(run)["hold"]))
        self.assertIn("禁止重复", self.save(run, "--resolve", "E-003", "--result", "未恢复", error=True))
        self.assertEqual(self.plan(run)["recovery"], {"异常": 2, "待核实": 0, "未恢复": 1, "已恢复": 1})

    def test_observation_continues_one_incident_and_resets_after_interrupt(self):
        run = self.ready(HOME)
        self.save(run, "--incident", "加载0%", "--seconds", "30", "--tc", "TC-01")
        self.save(run, "--observe", "E-001", "--seconds", "31")
        report = self.plan(run)
        self.assertIn("恢复刷新一次", str(report["hold"]))
        self.assertEqual(report["recovery"]["异常"], 1)
        self.assertEqual(report["history"][1]["tc"], "TC-01")
        self.save(run, "--stage", "中断")
        self.save(run, "--stage", "现场复核")
        self.assertNotIn("恢复刷新一次", str(self.plan(run)["hold"]))
        self.save(run, "--resolve", "E-001", "--result", "已恢复")
        self.assertIn("对应 E-001", self.command("schedule", run))
        self.assertIn("原异常", self.save(run, "--observe", "E-001", "--seconds", "31", error=True))

    def test_timer_cannot_bypass_unopened_feature(self):
        run = self.ready(HOME)
        path = run / "TestCases.md"
        path.write_text(
            path.read_text()
            + "\n| TC-03 | 专项 | F-03 | - | - | - | - | NOT TESTED | 【回访 时刻>=1600000000】 |\n"
        )
        self.assertNotIn("TC-03", str(self.plan(run)["queue"]))
        change(run, "FeatureList.md", "【待解锁】【回访 通关>=3】", "【受阻】")
        self.assertNotIn("TC-03", str(self.plan(run)["queue"]))
        change(run, "FeatureList.md", "【受阻】", "已开放")
        self.assertIn("TC-03", str(self.plan(run)["queue"]))

    def test_account_hold_overrides_all_recovery(self):
        run = self.ready(HOME, PLAY, CLAIM)
        self.save(run, "--incident", "加载0%", "--seconds", "50")
        self.save(run, "--incident", "支付未决")
        for cmd in ("progress", "resume", "schedule", "explore"):
            output = self.command(cmd, run)
            self.assertIn("人工核实订单", output)
            self.assertNotIn("恢复刷新一次", output)
            self.assertNotIn("建议下一步", output)
        args = ("--resolve", "E-002", "--result", "已恢复")
        self.assertIn("人工核实", self.save(run, *args, error=True))
        change(run, "TestTask.md", "{{已知需验证的路径、时间或环境限制}}", "【暂停广告内购】")
        self.assertIn("人工核实", self.save(run, *args, "--verified", error=True))
        self.assertFalse((self.root / "validation/.tab-sessions").exists())
        self.assertNotIn("private-", (run / JOURNAL).read_text())

    def test_unknown_requires_fresh_observation(self):
        run = self.ready(HOME)
        self.save(run, "--incident", "意外重载")
        args = ("--resolve", "E-001", "--result", "已恢复")
        self.assertIn("追加新定位", self.save(run, *args, error=True))
        change(run, "FeatureList.md", HOME, HOME + "\n" + HOME.replace("S-01", "S-02"))
        self.save(run, *args)
        self.assertIn("已结案", self.save(run, *args, error=True))
        self.assertEqual(self.plan(run)["recovery"]["已恢复"], 1)

    def test_loop_and_new_evidence(self):
        log = [f"| S-0{i} | F-01 | 首页 | 打开 | 相同 | 首页 | 金币=10 | TC-01 |" for i in range(2, 5)]
        run = self.ready(HOME, *log)
        self.assertEqual(self.plan(run)["loop"], ["S-02", "S-03", "S-04"])
        change(run, "FeatureList.md", log[-1], log[-1].replace("金币=10", "金币=11"))
        self.assertFalse(self.plan(run)["loop"])

    def test_wait_thresholds_and_continuous_observation(self):
        now = 1800000000
        for delta, phrase in [
            (0, "实际条件"),
            (30, "正常观察"),
            (31, "需留在现场"),
            (90, "需留在现场"),
            (91, "穿插"),
            (180, "穿插"),
            (181, "不专门空等"),
        ]:
            row = ["-"] * 7 + ["BLOCKED", f"【回访 时刻>={now + delta}】"]
            self.assertIn(phrase, scheduler.waiting({}, {"TC-01": row}, now)[0]["hint"])
        run = self.ready(HOME)
        when = int(time.time()) + 600
        path = run / "TestCases.md"
        path.write_text(
            path.read_text()
            + f"\n| TC-03 | 专项 | F-02 | - | - | - | - | NOT TESTED | 【回访 时刻>={when}】【连续观察】 |\n"
        )
        self.assertFalse(self.plan(run)["queue"])
        change(run, "TestCases.md", "【连续观察】", "")
        report = self.plan(run)
        self.assertTrue(report["queue"])
        self.assertNotIn("TC-03", str(report["queue"]))
        change(run, "TestCases.md", str(when), str(when - 1000))
        self.assertIn("回访条件已到", str(self.plan(run)["queue"]))

    def test_user_deadline_and_default_no_timeout(self):
        run = self.start(1700000000, "--minutes", "10")
        self.assertIn("停止实测时间", str(self.plan(run)["hold"]))
        self.assertFalse(self.plan(self.start(1700000001))["hold"])

    def test_regression_original_ids_only(self):
        first = self.finalized()
        run = self.start(1797600000, "--baseline", first)
        (run / "FeatureList.md").unlink()
        self.save(run, "--stage", "停点")
        self.assertEqual([q["target"] for q in self.plan(run)["queue"]], ["BUG-01", "BUG-02", "BUG-03"])
        cases = run / "TestCases.md"
        cases.write_text(
            cases.read_text()
            + "\n| TC-01 | 回归 | BUG-01 | - | - | - | - | BLOCKED | 【回访 时刻>=9999999999】 |\n"
        )
        self.assertNotIn("BUG-01", str(self.plan(run)["queue"]))
        change(run, "TestCases.md", "9999999999", "1600000000")
        self.assertEqual(self.plan(run)["queue"][0]["target"], "BUG-01")

    def test_report_timeline_and_exclusion_from_zip(self):
        run = self.finalized()
        change(run, "BugList.md", "| 修复建议 |", f"| 关键截图 | {GAP} |\n| 修复建议 |")
        self.save(run, "--incident", "失焦", "--tc", "TC-01")
        self.save(run, "--resolve", "E-001", "--result", "已恢复")
        self.save(run, "--stage", "整理")
        self.cli(run, "--delivery", tool="build_repair_pack")
        result = payload(run)["timeline"]
        self.assertEqual(result["stats"]["已恢复"], 1)
        self.assertEqual(result["events"][1]["parent"], "E-001")
        self.assertNotIn("private-", str(result))
        with ZipFile(next(run.glob("*.zip"))) as z:
            self.assertFalse(any(JOURNAL in name for name in z.namelist()))

    def test_invalid_journal_rejected_without_overwrite(self):
        run = self.ready(HOME)
        self.save(run)
        path = run / JOURNAL
        contents = json.loads(path.read_text())
        contents["events"][0]["kind"] = "private-secret"
        path.write_text(json.dumps(contents))
        before = path.read_bytes()
        self.assertNotIn("private-secret", self.save(run, error=True))
        self.assertEqual(before, path.read_bytes())
        path.unlink()
        path.symlink_to(run / "TestTask.md")
        self.assertIn("符号链接", self.save(run, error=True))
