"""Exercise task discovery, progress, guidance and diagnostics in a temporary project."""
import json
import re
import shutil
from datetime import datetime, timedelta

from tests.testing.test_review_memory import ProjectFixture
from tests.testing.test_review_state import CASES, CLAIM, FEATURES, HOME, PLAY


class TaskTests(ProjectFixture):
    def command(self, *args, error=False):
        return self.cli(*args, tool="review_run", error=error)

    def listing(self, *args):
        return json.loads(self.command("tasks", "--json", *args))

    def files(self):
        return {p: p.read_bytes() for p in (self.root / "validation").rglob("*") if p.is_file()}

    def test_aliases_are_help_only(self):
        for key, label in (("测到哪了？", "进度"), ("继续测", "续测"), ("给研发打个包", "打包"),
                           ("帮我验收修复结果", "回归"), ("帮我测一下这个游戏", "首轮")):
            self.assertIn(label, self.command("help", key))
        self.assertIn("常用指令", self.command("help"))
        for bad in ("不要继续测", "给研发打个包并继续测", "自动解除账号保护"):
            self.assertIn("意图不明确", self.command("help", bad, error=True))
        self.assertFalse((self.root / "validation").exists())

    def test_doctor_does_not_register_or_change_templates(self):
        # A missing decoder or Node is a useful diagnosis on minimal CI systems.
        kit = self.root / "templates/reports/repair_pack.html"
        kit.unlink()
        self.index.write_text("[]")
        out = self.command("doctor", error=True)
        self.assertIn("修复包 HTML", out)
        self.assertIn("经验索引", out)
        self.assertFalse((self.root / "validation").exists())

    def test_listing_uses_registration_only_and_filters(self):
        closed = self.finalized()
        (closed / "BugList.md").unlink()
        (closed / "PromptValidation.md").unlink()
        run = self.start(1797600000)
        report = run / "TestReport.md"
        report.write_text(re.sub(r"\{\{完成 / 阶段性.*?\}\}", "阶段性，private-note", report.read_text()))
        before = self.files()
        items = self.listing("--game", "private-game", "--build", "test", "--mode", "完整提审")["tasks"]
        self.assertEqual([t["phase"] for t in items], ["阶段性", "完成"])
        self.assertEqual(self.listing("--open")["tasks"], items[:1])
        self.assertEqual(self.listing("--day", items[1]["day"])["tasks"], items[1:])
        self.assertEqual(self.listing("--build", "tes")["tasks"], [])
        self.assertEqual(self.listing("--mode", "专项回归")["tasks"], [])
        self.assertNotIn("private-note", str(items))
        self.assertNotIn(str(self.root), str(items))
        self.assertIn(items[0]["number"], self.command("resume"))
        self.assertNotIn(items[1]["number"], self.command("resume"))
        self.assertIn("无法唯一定位", self.command("progress", error=True))
        self.assertEqual(before, self.files())

    def test_date_filters_and_ambiguity(self):
        today = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
        for day in (today, today - timedelta(days=1)):
            self.start(int(day.timestamp()))
        for day in ("今天", "昨天"):
            items = self.listing("--day", day)["tasks"]
            self.assertEqual(len(items), 1)
            self.assertIn(items[0]["number"], self.command("resume", "--day", day))
            self.assertIn(items[0]["number"], self.command("progress", "--number", items[0]["number"]))
        self.assertIn("无法唯一定位", self.command("resume", error=True))
        self.assertIn("无法唯一定位", self.command("resume", "--build", "missing", error=True))

    def test_conflicting_and_symlinked_records_do_not_select_the_other_round(self):
        r = self.start()
        other = self.start(1797600000)
        (r.parent / "link").symlink_to(r, target_is_directory=True)
        self.assertEqual(len(self.listing()["tasks"]), 2)
        path = other / "TestReport.md"
        path.write_text(path.read_text().replace(" / test / ", " / wrong / "))
        self.assertEqual(self.listing()["skipped"], 1)
        self.assertIn("无法唯一定位", self.command("resume", error=True))
        self.assertIn("不符", self.command("resume", other, error=True))
        self.assertIn("已用刷新", self.command("resume", r))
        path.unlink()
        path.symlink_to(r / "TestReport.md")
        self.assertEqual(self.listing()["skipped"], 1)

    def test_legacy_compatible_header_no_automatic_resume(self):
        r = self.start()
        for file in r.glob("*.md"):
            file.write_text(file.read_text().replace("V3.4.0", "V3.0.0"))
        old = r.parents[2] / "V3.0.0" / r.parent.name / r.name
        old.parent.mkdir(parents=True)
        shutil.move(r, old)
        self.assertEqual(self.listing()["tasks"][0]["version"], "V3.0.0")
        self.assertIn("无法唯一定位", self.command("resume", error=True))

    def test_card_counts_and_unknown_stop(self):
        run = self.start()
        self.assertIn("团队必检有判定 0/15", self.command("progress"))
        features = run / "FeatureList.md"
        text = features.read_text().replace("\n## 完整提审逐页核对",
                                            "\n".join((HOME, PLAY, CLAIM)) + "\n\n## 完整提审逐页核对")
        features.write_text(text + FEATURES + "| F-04 | 入口 | 其他 | 否 | - | 【历史】 |\n")
        tc = run / "TestCases.md"
        tc.write_text(tc.read_text() + CASES + "| TC-03 | 常规 | F-03 | - | - | - | - | BLOCKED | private |\n")
        bugs = run / "BugList.md"
        bugs.write_text(bugs.read_text()+"\n## BUG-001 · private-title\n| 严重程度 | P0 |\n## BUG-002 · 未定\n")
        before = self.files()
        card = self.command("progress", run)
        for term in ("TC 有判定 2/3", "P0 1", "待定级 1", "现场功能关联有依据用例 2/3",
                     "最近记录 结算", "回访条件已到 F-03", "BLOCKED TC-03"):
            self.assertIn(term, card)
        self.assertNotIn("private-title", card)
        self.assertNotIn("private-evidence", card)
        self.assertEqual(self.files(), before)
        features.write_text(features.read_text().replace("结算 | 金币=120(+20) 通关=3", "未知 | -"))
        card = self.command("progress")
        self.assertIn("必须停止输入", card)
        self.assertNotIn("建议下一步", card)

    def test_restrictions_take_precedence_and_do_not_leak_details(self):
        run = self.start()
        task = run / "TestTask.md"
        original = task.read_text()
        for tag in ("需协助", "等待条件", "暂停广告内购", "停止实测"):
            task.write_text(original.replace("{{已知需验证的路径、时间或环境限制}}", f"【{tag}】private-report"))
            for action in ("progress", "resume"):
                output = self.command(action)
                self.assertIn(tag, output)
                self.assertNotIn("private-report", output)
                self.assertNotIn("建议下一步", output)

    def test_regression_keeps_original_scope(self):
        first = self.finalized()
        run = self.start(1797600000, "--baseline", first)
        (run / "FeatureList.md").unlink()
        bugs = run / "BugList.md"
        bugs.write_text(bugs.read_text()+"\n| BUG-01 P1 | TC-01 | 步骤 | 不适用 | 阻塞 | 说明 | 未解锁 |\n")
        card = self.command("progress", "--mode", "专项回归")
        for key in ("首轮原缺陷 3", "阻塞待回访 BUG-01", "待验收 BUG-02", "阻塞 1", "本轮新增已登记 0"):
            self.assertIn(key, card)
        self.assertNotIn("团队必检", card)
        self.assertNotIn("余额不足", card)

    def test_scope_unknown_missing_identity_and_completed_resume(self):
        run = self.finalized()
        self.assertEqual(self.listing("--open")["tasks"], [])
        self.assertIn("无法唯一定位", self.command("resume", error=True))
        self.assertIn("报告已完成", self.command("progress"))
        report = run / "TestReport.md"
        report.write_text(report.read_text().replace("| 报告进度 | 完成", "| 报告进度 | private-status"))
        self.assertIn("进度待核实", self.command("resume", error=True))
        self.assertNotIn("private-status", self.command("tasks"))
        task = run / "TestTask.md"
        task.write_text(task.read_text().replace("| 测试类型 | 完整提审", "| 测试类型 | 专项回归"))
        self.assertEqual(self.listing()["skipped"], 1)
        self.assertIn("类型不符", self.command("progress", run, error=True))

    def test_31_resume_and_mixed_checklist_rejected(self):
        run = self.start()
        for file in run.glob("*.md"):
            file.write_text(file.read_text().replace("V3.4.0", "V3.1.0"))
        path = run.parents[2] / "V3.1.0" / run.parent.name / run.name
        path.parent.mkdir(parents=True)
        shutil.move(run, path)
        self.assertIn("V3.1.0", self.command("resume"))
        check = path / "ReviewChecklist.md"
        check.write_text(check.read_text().replace("V3.1.0", "V3.4.0"))
        self.assertIn("提审审核检查表与本轮登记不符", self.command("progress", error=True))

    def test_bad_date_empty_index_and_non_disclosure(self):
        self.assertEqual(self.listing(), {"tasks": [], "skipped": 0})
        self.assertIn("登记日期", self.command("tasks", "--day", "2030-02-30", error=True))
        run = self.start()
        for name in ("TestTask.md", "TestReport.md"):
            p = run / name
            p.write_text(p.read_text().replace("private-game", "https://private.invalid"))
        self.assertEqual(self.listing(), {"tasks": [], "skipped": 1})
        self.assertNotIn("private.invalid", self.command("progress", run, error=True))
