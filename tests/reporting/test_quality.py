"""Quality review integration in isolated workspaces, with actual synthetic V1.7 renderings."""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
from unittest.mock import patch
from zipfile import ZipFile

from scripts.prebuild import quality_reports as eng
from scripts.reporting import review_quality as quality
from tests.prebuild.test_prebuild_weekly import sample, report
from tests.reporting import test_review_evaluation as evaluation
from tests.reporting.test_overview import change
from tests.testing.test_review_memory import ProjectFixture, ROOT


def dev(game="private-game", mode="自检并修复", day="2026-12-15", hour=9, checks=None):
    if checks is None:
        checks = [("F11", "广告期间音乐继续", "P1", report.FIXED), ("F06", "横幅", "P2", report.FIXED)]
    return {k: v.replace("B-016", "test") for k, v in sample(game, checks, mode, day, hour).items()
            if k.startswith("PrebuildReport.")}


def confirm(path):
    data = json.loads(path.read_text())
    data.update(同包依据="构建台账 ABC-1，已核对入口及产物", 首包="是", 首包依据="上传记录 UP-1")
    first, second = data["问题"].values()
    first.update(分类="修复后复现", 检查项="F11", 研发编号="BUG-001", 依据="TC-01 同路径复现")
    second.update(分类="自检漏检", 检查项="F09", 依据="复核 Q-02", 本地复现="同账号本地实测 TC-02")
    data["修复复验"]["BUG-002"] = {"原触发":"通过｜TC-11", "正常":"通过｜TC-12", "相邻":"通过｜TC-13"}
    path.write_text(json.dumps(data, ensure_ascii=False))
    return data


class QualityTests(ProjectFixture):
    sample = evaluation.EvaluationTests.sample

    def setUp(self):
        super().setUp()
        shutil.copytree(ROOT / "skills/fb-prebuild", self.root / "skills/fb-prebuild")
        self.folder = self.root.resolve() / "validation/quality"
        self.inbox = self.folder / "inbox"
        self.inbox.mkdir(parents=True)

    def put(self, data=None, prefix=""):
        for name, text in (data or dev()).items():
            (self.inbox / (prefix + name)).write_text(text, encoding="utf-8")

    def generate(self, *args):
        out = self.cli(*args, tool="review_quality")
        html, path = [Path(l.split(" ", 1)[1]) for l in out.splitlines() if l.startswith(("HTML ", "JSON "))]
        text = html.read_text()
        self.html = text
        raw = text.split('<script id="data" type="application/json">')[1].split('</script>')[0]
        data = json.loads(path.read_text())
        self.assertEqual(data, json.loads(raw))
        return data

    def form(self, data, i=0):
        return self.folder / "reviews" / data["rows"][0]["choices"][i]["file"]

    def test_no_finished_independent_comparison_does_not_open_developer_material(self):
        run = self.sample()
        self.put()
        change(run, "PromptValidation.md", "对照进度 | 完整", "对照进度 | 部分")
        data = self.generate()
        self.assertEqual(data["gaps"], {"人工对照未完整":1})
        self.assertIsNone(data["summary"]["firstPass"]["value"])
        self.assertEqual(data["reports"], 0)
        self.assertFalse((self.folder / "reviews").exists())
        with patch.object(eng.weekly, "inputs", side_effect=AssertionError):
            self.assertFalse(eng.collect([self.inbox], set())[0])
        change(run, "TestReport.md", "报告进度 | 完成", "报告进度 | 阶段性")
        self.assertEqual(self.generate()["gaps"], {"首轮未完成":1})

    def test_readonly_sources_dedup_corrected_review_and_privacy(self):
        run = self.sample()
        self.put()
        with ZipFile(self.inbox / "copies.zip", "w") as archive:
            archive.writestr("../unsafe.html", dev()["PrebuildReport.html"])
        before = {p:p.read_bytes() for p in run.glob("*.md")}
        original = self.generate("--week", "2026-W51")
        self.assertEqual(original["inputs"], {"重复副本":2})
        self.assertEqual(original["rows"][0]["status"], "待核同包")
        self.assertEqual(original["summary"]["pairs"], 0)
        path = self.form(original)
        form = confirm(path)
        data = self.generate("--run", str(run))
        s = data["summary"]
        self.assertEqual((s["games"], s["pairs"], s["issues"], s["severeMisses"]), (1,1,2,1))
        self.assertEqual(s["firstPass"], {"n":0,"d":1,"value":0})
        self.assertEqual(s["fixRate"], {"n":1,"d":2,"value":0.5})
        self.assertEqual(s["regressions"], {"n":0,"d":1,"value":0})
        self.assertEqual(data["rows"][0]["findings"][1]["source"], "仅QA")
        self.assertIn("BUG-01、BUG-02", self.html)
        for secret in ("private-human", "private-proof", "private-note", "ABC-1", "演示项目", str(self.root)):
            self.assertNotIn(secret, self.html)
        form["修复复验"]["BUG-002"]["相邻"] = "失败｜TC-13"
        path.write_text(json.dumps(form))
        s = self.generate()["summary"]
        self.assertEqual((s["pendingFixes"], s["fixRate"]["d"], s["fixRate"]["n"]), (1,1,0))
        self.assertFalse((self.inbox / "unsafe.html").exists())
        self.assertEqual(before, {p:p.read_bytes() for p in run.glob("*.md")})
        self.assertFalse(self.db.exists())

    def test_no_late_wrong_build_or_simulated_reports(self):
        self.sample()
        self.put(dev(day="2026-12-19"), "after")
        self.put(dev(day="2026-12-17", hour=22), "later")
        self.put({k:v.replace("test", "new") for k,v in dev().items()}, "new")
        self.put({k:v.replace("演示项目", "模拟示例") for k,v in dev().items()}, "demo")
        data=self.generate()
        self.assertEqual(data["rows"][0]["status"], "缺同构建前置报告")
        self.assertEqual(data["inputs"]["模拟或仅查包"], 2)
        self.assertEqual(data["inputs"]["无同构建定稿"], 2)
        self.assertEqual(self.generate("--week", "2026-W50")["selected"], 0)

    def test_unknown_and_conflicting_report_never_fall_back(self):
        self.sample()
        self.put()
        self.put({k:v.replace("广告期间音乐继续", "同轮发生冲突") for k,v in dev().items()}, "other")
        data=self.generate()
        self.assertEqual((data["inputs"]["同轮冲突"], data["reports"]), (1,0))
        self.put({"broken.md":dev()["PrebuildReport.md"].replace("| F11 |", "| F12 |")})
        self.assertEqual(self.generate()["inputs"]["格式或统计异常"], 1)

    def test_manual_links_compete_and_prior_confirmation_is_not_reused(self):
        run = self.sample()
        self.put()
        self.put(dev(hour=8), "old")
        data = self.generate()
        self.assertEqual(len(data["rows"][0]["choices"]), 2)
        confirm(self.form(data))
        self.assertEqual(self.generate()["summary"]["pairs"], 1)
        confirm(self.form(data,1))
        self.assertEqual(self.generate()["gaps"]["多份同包确认冲突"], 1)
        change(run, "PromptValidation.md", "private-note", "corrected-note")
        updated = self.generate()
        self.assertEqual(updated["summary"]["pairs"], 0)
        self.assertNotEqual(self.form(data), self.form(updated))
        self.assertTrue(self.form(data).exists())

    def test_qa_recheck_cannot_invent_missing_or_ai_regressions(self):
        self.sample()
        self.put()
        path = self.form(self.generate())
        form = confirm(path)
        miss = list(form["问题"].values())[1]
        for field, value in (("本地复现",""), ("检查项","D99"), ("研发编号","BUG-001")):
            old = miss[field]
            miss[field] = value
            path.write_text(json.dumps(form))
            self.assertEqual(self.generate()["summary"]["pairs"],0)
            miss[field] = old
        miss.update(分类="AI修复引入", 研发编号="BUG-002")
        path.write_text(json.dumps(form))
        self.assertEqual(self.generate()["summary"]["pairs"],0)
        miss["变更对照"]="已确认变更前正常，AI 修改后复现"
        path.write_text(json.dumps(form))
        s = self.generate()["summary"]
        self.assertEqual((s["categories"]["AI修复引入"],s["devNew"]),(1,0))
        form["修复复验"]["BUG-001"]=form["修复复验"]["BUG-002"]
        path.write_text(json.dumps(form))
        self.assertEqual(self.generate()["summary"]["pairs"],0)

    def test_hints_never_imply_confirmation_and_gaps_are_actionable(self):
        run = self.sample()
        change(run,"BugList.md","BUG-01 · 余额不足","BUG-01 · 广告期间音乐继续")
        self.put()
        path=self.form(self.generate())
        form=json.loads(path.read_text())
        row=list(form["问题"].values())[0]
        self.assertEqual(row["候选编号"],["BUG-001"])
        self.assertEqual(row["候选项"],{"F11":"通过"})
        self.assertEqual(row["分类"],"待核")
        form["同包依据"]="同构建已确认 UP1"
        list(form["问题"].values())[1].update(分类="清单缺口",依据="TC-001 证据",缺口主题="复合入口冲突")
        path.write_text(json.dumps(form))
        data=self.generate()
        self.assertEqual(data["summary"]["ranking"][0]["key"],"复合入口冲突")
        self.assertEqual(data["summary"]["categories"]["待核"],1)
        self.assertIsNone(data["summary"]["firstPass"]["value"])

    def test_external_check_not_a_local_miss(self):
        self.sample()
        self.put(dev(mode="只自检",checks=[("F09","未限制次数","P1",report.OPEN)]))
        path=self.form(self.generate())
        form=json.loads(path.read_text())
        form["同包依据"]="上传台账已对齐"
        one,two=form["问题"].values()
        one.update(分类="已报未关闭",检查项="F09",研发编号="BUG-001",依据="TC-001")
        two.update(分类="自检漏检",检查项="F09",依据="QA-002",本地复现="TC-002")
        path.write_text(json.dumps(form))
        self.assertEqual(self.generate()["summary"]["pairs"],0)
        two.update(分类="外部待验",检查项="T01")
        path.write_text(json.dumps(form))
        self.assertEqual(self.generate()["summary"]["categories"], {"已报未关闭":1,"外部待验":1})

    def test_completed_regression_only_and_repeated_game_ranking(self):
        first=self.sample()
        self.put()
        confirm(self.form(self.generate()))
        second=self.start(evaluation.START+300,"--baseline",str(first))
        self.assertEqual(self.generate()["summary"]["incompleteRetests"],1)
        path=second/"BugList.md"
        path.write_text(path.read_text().split("\n## BUG-")[0]+"\n零新增\n## 历史缺陷回归\n"+
                        "".join(f"| BUG-0{i} P1 | TC-01 | 同前 | 1/1 | 仍复现 | 证据 | 待修 |\n" for i in (1,2,3)))
        path=second/"TestReport.md"
        text=re.sub(r"(?m)^\| \{\{数量\}\}.*首轮原缺陷.*", "| 0 | 3 | 0 | 0 | 3 |", path.read_text())
        text=re.sub(r"(?m)^\| \{\{数量\}\}.*独立新增.*", "| 0 | 0 | 0 | 0 | 0 |", text)
        path.write_text(re.sub(r"\{\{.*?\}\}", "完成", text.replace("{{FAIL / INCONCLUSIVE / PASS，实测后选一项}}","FAIL")))
        data=self.generate()
        self.assertEqual(data["summary"]["regressions"]["n"],1)
        paired=data["rows"][0]
        combined=quality.summarize([paired,dict(paired,game="Second")])
        self.assertEqual(len(combined["ranking"][0]["games"]),2)
        self.assertEqual(combined["fixRate"]["d"],4)

    def test_symlinks_and_corrupted_form_cannot_be_followed(self):
        self.sample()
        self.put()
        form=self.form(self.generate())
        text=form.read_bytes()
        elsewhere=self.root/"untouched.json"
        form.rename(elsewhere)
        form.symlink_to(elsewhere)
        self.assertEqual(self.generate()["summary"]["pairs"],0)
        self.assertEqual(elsewhere.read_bytes(),text)
        form.unlink()
        form.write_text('{"重复":1,"重复":2}')
        self.assertEqual(self.generate()["summary"]["pairs"],0)
        self.assertEqual(form.read_text(),'{"重复":1,"重复":2}')

    def test_only_selected_fixes_do_not_support_a_full_self_check_miss(self):
        self.sample()
        self.put(dev(mode="只修复"))
        path = self.form(self.generate())
        form = confirm(path)
        row = self.generate()["rows"][0]
        self.assertEqual(row["status"], "复核单需要更正")
        self.assertIn("局部复验", row["reason"])
        list(form["问题"].values())[1]["分类"] = "待核"
        path.write_text(json.dumps(form))
        row = self.generate()["rows"][0]
        self.assertEqual(row["engineering"][0]["linked"], ["BUG-01、BUG-02 / Q-01"])
        self.assertEqual(row["engineering"][1]["review"], "有效")

    def test_zero_defects_duplicate_pair_and_pending_upload(self):
        self.sample()
        self.put(dev(mode="只自检", checks=[]))
        path = self.form(self.generate())
        form = json.loads(path.read_text())
        form.update(同包依据="台账 UP-6")
        path.write_text(json.dumps(form))
        data = self.generate()
        self.assertEqual(data["summary"]["pendingFirst"], 1)
        self.assertEqual(data["summary"]["categories"], {"待核": 2})
        self.assertIsNone(data["summary"]["fixRate"]["value"])
        self.sample(evaluation.START + 600)
        data = self.generate()
        other = self.form(data, 0)
        self.assertNotEqual(other, path)
        form = json.loads(other.read_text())
        form.update(同包依据="台账 UP-6")
        other.write_text(json.dumps(form))
        data = self.generate()
        self.assertEqual(data["summary"]["pairs"], 0)
        self.assertEqual(data["gaps"], {"同构建重复配对": 2})

    def test_first_pass_denominators_and_developer_only_issues(self):
        self.sample()
        self.put(dev(mode="只自检", checks=[("F09", "未限制次数", "P1", report.OPEN)]))
        path = self.form(self.generate())
        form = json.loads(path.read_text())
        form.update(同包依据="台账 UP-6", 首包="是", 首包依据="UP-6 首个包")
        path.write_text(json.dumps(form))
        data = self.generate()
        self.assertEqual(data["summary"]["unlinked"], 1)
        pair = data["rows"][0]
        ok = dict(pair, verdict="PASS", findings=[])
        stats = quality.summarize([ok, dict(pair, verdict="PASS"), dict(ok, verdict="INCONCLUSIVE"),
                                   dict(ok, first="否"), dict(ok, first="待核")])
        self.assertEqual(stats["firstPass"], {"n": 1, "d": 3, "value": 1/3})
        self.assertEqual(stats["inconclusive"], 1)
        self.assertEqual(stats["pendingFirst"], 1)
