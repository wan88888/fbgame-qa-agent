"""Local scheduling and release status, exercised only in disposable QA repositories."""
from datetime import date, datetime, timedelta
import json
import subprocess
import sys
import time
from unittest import TestCase

from scripts.scheduling import plans
from tests.reporting.test_overview import change
from tests.testing.test_review_memory import ProjectFixture

LINK = "https://example.invalid/play/123"
ROW = "private-game | " + LINK + " | Build test | 今天"
DAY = date(2027, 1, 1)


class PlanningTests(ProjectFixture):
    def setUp(self):
        super().setUp()
        self.output = self.root / "validation/dashboard/index.html"

    def call(self, *args, text="", error=False):
        p = subprocess.run([sys.executable, "-B", "scripts/review_run.py", "plan", *args],
                           cwd=self.root, capture_output=True, text=True, input=text)
        self.assertEqual(p.returncode, 2 if error else 0, p.stderr or p.stdout)
        return p.stderr if error else p.stdout

    def listing(self, view="all"):
        return json.loads(self.call("list", "--json", "--view", view))["items"]

    def test_empty_queries_and_help_never_create_directories(self):
        self.assertEqual(self.listing(), [])
        self.assertIn("0 项", self.call("weekly"))
        for phrase in ("查看今日待办", "登记本周测试任务", "更新提审状态", "下一款测哪个游戏", "生成本周测试周报"):
            self.assertIn("plan ", self.cli("help", phrase, tool="review_run"))
        self.assertFalse((self.root / "validation").exists())

    def test_batch_is_private_atomic_and_does_not_register_games(self):
        output = self.call("add", text=ROW+"\nB | - | - | 下周一 | 低")
        a, b = self.listing()
        self.assertEqual((a["id"], a["state"], a["build"]), ("QA-0001", "待测试", "test"))
        self.assertEqual((b["state"], b["ready"]), ("待研发提测", False))
        self.assertNotIn(LINK, output + self.output.read_text() + self.call("list", "--json"))
        self.assertEqual(json.loads(self.call("inputs", a["id"]))["entry"], LINK)
        self.assertEqual(self.listing("next")[0]["id"], a["id"])
        self.assertEqual(len(self.listing("week")), 1)
        self.assertFalse(list((self.root / "validation").rglob("TestTask.md")))
        self.assertEqual(json.loads(self.cli("tasks", "--json", tool="review_run"))["tasks"], [])
        self.assertIn("整批未写入", self.call("add", text="C|-|-|今天\n"+ROW, error=True))
        self.assertEqual(self.listing(), [a, b])
        self.call("update", b["id"], "--build", "007", "--entry", "--status", "待测试", text=LINK)
        self.assertEqual(self.listing()[1]["build"], "007")

    def test_rejects_invalid_or_sensitive_input_without_partial_import(self):
        for bad in ("A|-", "A|-|-|2026-02-29", "A|-|secret=abc|明天", "A|-|-|今天|P9",
                    "A|https://example.invalid/?access_token=private|-|今天", "A|file:///bad|-|今天"):
            err = self.call("add", text=ROW+"\n"+bad, error=True)
            self.assertIn("第 2 行", err)
            self.assertNotIn("private", err)
        self.assertEqual(self.listing(), [])
        self.assertFalse(self.output.exists())

    def test_status_history_rejection_resubmission_and_terminal_states(self):
        self.call("add", text=ROW)
        for state in ("待人工确认", "待提审", "审核中", "拒审待处理", "待研发修复", "暂停", "待提审", "审核中", "已上线"):
            self.call("update", "QA-0001", "--status", state)
            p = self.listing()[0]
            self.assertEqual((p["state"], p["history"][-1]["status"]), (state, state))
            self.assertEqual("submit" in p["views"], state == "待提审")
            self.assertNotIn("next", p["views"])
            if state in ("审核中", "已上线"):
                self.assertNotIn("risk", p["views"])
        self.assertEqual(len(p["history"]), 10)
        self.assertEqual(self.listing("today"), [])
        self.assertIn("未找到", self.call("update", "QA-1234", "--status", "暂停", error=True))

    def test_manual_binding_and_new_build_keep_the_baseline(self):
        first = self.finalized()
        self.call("add", text=ROW)
        self.assertIsNone(self.listing()[0]["number"])
        number = first.name[:15]
        self.call("update", "QA-0001", "--run", number)
        self.assertEqual(self.listing()[0]["state"], "待研发修复")
        self.call("update", "QA-0001", "--build", "102", error=True)
        self.call("update", "QA-0001", "--build", "102", "--status", "待回归")
        p = self.listing("regression")[0]
        self.assertEqual((p["baseline"], p["number"], p["mode"]), (number, None, "专项回归"))
        self.call("update", "QA-0001", "--run", number, error=True)
        second = self.start(int(time.time()) + 1, "--baseline", str(first))
        change(second, "TestTask.md", "test（用户提供）", "102（用户提供）")
        change(second, "TestReport.md", " / test / ", " / 102 / ")
        p = self.listing("regression")[0]
        self.assertEqual((p["number"], p["state"]), (second.name[:15], "已登记"))
        change(second, "TestTask.md", number, "20260101-111111")
        self.assertIsNone(self.listing()[0]["number"])

    def test_multiple_matches_require_identity_and_explicit_state_wins(self):
        self.call("add", text=ROW)
        one = self.finalized(int(time.time()) + 2)
        before = (one / "TestReport.md").read_bytes()
        self.assertEqual(self.listing()[0]["state"], "待研发修复")
        self.start(int(time.time()) + 10)
        self.assertEqual(self.listing()[0]["state"], "待核对")
        self.assertEqual(self.listing("next"), [])
        self.call("update", "QA-0001", "--run", one.name[:15])
        self.assertEqual(self.listing()[0]["state"], "待研发修复")
        self.call("update", "QA-0001", "--status", "审核中", "--priority", "高")
        self.assertEqual(self.listing()[0]["state"], "审核中")
        self.assertEqual((one / "TestReport.md").read_bytes(), before)

    def test_account_stop_suppresses_other_game_recommendation(self):
        self.call("add", text=ROW+"\nB|"+LINK+"|2|明天")
        r = self.start(int(time.time()) + 2)
        change(r, "TestTask.md", "本轮重点与限制 |", "本轮重点与限制 | 【停止实测】")
        data = json.loads(self.call("list", "--view", "next", "--json"))
        self.assertEqual(data, {"holds": ["QA-0001"], "items": []})
        self.assertEqual(self.listing()[0]["state"], "测试受阻")
        change(r, "TestTask.md", "【停止实测】", "【等待条件】")
        self.assertEqual(self.listing("next")[0]["game"], "B")
        self.assertIn("本周登记测试 1 款、1 轮", self.call("weekly"))

    def test_database_link_and_manual_output_protection(self):
        path = self.root / "validation/.planning"
        path.parent.mkdir()
        path.symlink_to(self.root)
        self.assertIn("链接", self.call("add", text=ROW, error=True))
        path.unlink()
        self.output.parent.mkdir()
        self.output.write_text("manual")
        self.assertIn("任务已保存", self.call("add", text=ROW, error=True))
        self.assertEqual(len(self.listing()), 1)
        self.assertEqual(self.output.read_text(), "manual")

    def test_v1_snapshot_can_be_upgraded_and_rounds_are_unchanged(self):
        self.output.parent.mkdir(parents=True)
        self.output.write_text('<!doctype html>\n<!-- fbgame-qa:dashboard-v1 -->')
        self.call("add", text=ROW)
        self.assertIn("fbgame-qa:dashboard-v2", self.output.read_text())
        board = json.loads(self.cli("dashboard", "--json", tool="review_run"))
        self.assertEqual((board["games"], board["rounds"], board["version"]), (0, [], "2.0"))
        self.assertEqual(len(board["plan"]["items"]), 1)


class PlanRules(TestCase):
    def test_week_preserves_past_deadlines_and_year_rollover(self):
        self.assertEqual(plans.due_date("周二提审", DAY), "2026-12-29")
        self.assertEqual(plans.due_date("下周一", DAY), "2027-01-04")
        self.assertEqual(plans.due_date("明天", DAY), "2027-01-02")
        self.assertEqual(plans.due_date("周天", DAY), "2027-01-03")

    def test_risk_distinguishes_today_overdue_cancelled_and_planned(self):
        p = plans.parse_batch(ROW, datetime.combine(DAY, datetime.min.time()))[0]
        p.update(id="QA-0001", history=[])
        for day, label in [(-1,"已逾期"), (0,"今日到期"), (1,"临近提审"), (2,"")]:
            p["due"] = (DAY + timedelta(days=day)).isoformat()
            self.assertEqual(plans.project(p, [], DAY)["risk"], label)
        p.update(status="取消", due="2026-12-20")
        item = plans.project(p, [], DAY)
        self.assertEqual(item["risk"], "")
        self.assertNotIn("today", item["views"])

    def test_completed_pass_is_only_ready_for_human_confirmation(self):
        r = dict(verdict="PASS", phase="完成", mode="完整提审", limit=None, regression=None,
                 cases={"PASS":3,"FAIL":0,"BLOCKED":0,"NOT TESTED":0},issues={"P0":0,"P1":0})
        p = dict(status="待测试")
        self.assertEqual(plans.effective(p, r, False), "待人工确认")
        self.assertEqual(plans.effective(p, dict(r, phase="阶段性"), False), "待补测")
        self.assertEqual(plans.effective(p, dict(r, issues=None), False), "待核对")
        self.assertEqual(plans.effective(p, dict(r, verdict="FAIL"), False), "待研发修复")
        self.assertEqual(plans.effective(p, dict(r, verdict="INCONCLUSIVE"), False), "待补测")
        self.assertEqual(plans.effective(p, dict(r, mode="专项回归", regression={"仍复现":1}), False), "待研发修复")
        self.assertEqual(plans.effective(p, dict(r, mode="专项回归", regression={"本轮未复现":1}), False), "待补测")
