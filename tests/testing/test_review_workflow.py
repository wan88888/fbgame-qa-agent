"""Run the real CLI against isolated copies of the current templates."""
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EPOCH = 1797500000


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        for folder in ("scripts", "templates", "prompts"):
            shutil.copytree(ROOT / folder, self.root / folder)

    def command(self, *args, error=""):
        result = subprocess.run([sys.executable, "-B", *args], cwd=self.root,
                                text=True, capture_output=True)
        if error:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(error, result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def start(self, *extra, epoch=EPOCH, build="1", error=""):
        out = self.command("scripts/review_run.py", "start", "--game", "测试 game",
                           "--build", build, "--start", str(epoch), *extra, error=error)
        if not error:
            return self.root / out.splitlines()[0]

    def assert_times(self, run, start, stop=None, end=None):
        task = (run / "TestTask.md").read_text()
        stamps = re.findall(r"\d{4}-\d\d-\d\dT\S+", task)
        self.assertEqual([datetime.fromisoformat(x).timestamp() for x in stamps],
                         [start] if stop is None else [start, start + stop, start + end])
        if stop is None:
            self.assertIn("默认不限时", task)
            self.assertNotIn("停止实测", task)
            self.assertNotIn("交付截止", task)
            self.assertIn("时限 默认不限时", (run / "TestReport.md").read_text())

    def test_round_links_use_the_archive_depth_and_local_records(self):
        first = self.start()
        self.finish_zero(first)
        regression = self.start("--baseline", str(first), epoch=EPOCH + 1, build="2")
        for run in (first, regression):
            self.assertEqual({p.name for p in run.glob("*.md")},
                             {p.name for p in (self.root / "templates/testing").glob("*.md")})
            links = set()
            for doc in run.glob("*.md"):
                for link in re.findall(r"\]\(([^)#]+\.md)(?:#[^)]*)?\)", doc.read_text()):
                    target = (run / link).resolve()
                    self.assertTrue(target.is_file(), (doc.name, link))
                    links.add(target)
            self.assertTrue({self.root / "scripts/README.md", self.root / "prompts/ReviewPrompt.md",
                             run / "TestReport.md"}.issubset(links))

    def test_start_and_deadlines(self):
        run = self.start("--sample", "ABC")
        self.assert_times(run, EPOCH)
        self.assertEqual(len(list(run.glob("*.md"))), 7)
        self.assertTrue((run / "Evidence").is_dir())
        self.assertIn("测试-game/", (run / "TestReport.md").read_text())
        self.assertNotIn("## 历史缺陷回归", (run / "BugList.md").read_text())
        self.assertIn("ABC / 完整提审", (run / "TestTask.md").read_text())
        self.assertIn("样本 ABC", (run / "PromptValidation.md").read_text())
        self.start("--sample", "abc", epoch=EPOCH + 1, error="已有同编号")
        self.start(error=run.name)
        self.start("--minutes", "0", error="时限")
        short = self.start("--minutes", "12", epoch=EPOCH + 1)
        self.assert_times(short, EPOCH + 1, 480, 720)

    def test_team_and_exploration_links(self):
        check = subprocess.run([sys.executable, "-B", "scripts/check_team_checks.py"],
                               cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(check.returncode, 0, check.stderr)
        guides = ROOT / "references/exploration"
        self.assertIn("../references/exploration/README.md", (ROOT / "prompts/ReviewPrompt.md").read_text())
        index = (guides / "README.md").read_text()
        for path in guides.glob("*.md"):
            if path.name != "README.md":
                self.assertIn(f"({path.name})", index)
            for target in re.findall(r"\]\(([^)]+)\)", path.read_text()):
                self.assertTrue((guides / target.split("#")[0]).is_file(), target)

    def test_v13_method_index_distinguishes_player_scenarios_from_evidence_limits(self):
        guides = ROOT / "references/exploration"
        index = (guides / "README.md").read_text()
        routed = []
        for line in index.splitlines():
            if not line.startswith("|"):
                continue
            codes = re.findall(r"D[0-9]{2}", line)
            if not codes:
                continue
            guide = re.search(r"\]\(([^)]+\.md)\)", line)
            self.assertIsNotNone(guide, line)
            scenario = (guides / guide[1]).read_text()
            for code in codes:
                self.assertIn(code, scenario)
                routed.append(code)
        self.assertCountEqual(routed, [f"D{i:02}" for i in range(1, 28)])
        self.assertEqual(set(re.findall(r"D[0-9]{2}", index)) - set(routed), {"D28", "D29", "D30"})

    def test_method_references_do_not_change_coverage_or_require_prebuild_material(self):
        run = self.start()
        self.assertFalse((run / "prebuild").exists())
        self.assertEqual(len(list(run.rglob("*.md"))), 7)
        cases, review = run / "TestCases.md", run / "ReviewChecklist.md"
        review.write_text(review.read_text().replace("NOT TESTED | | |", "NOT TESTED | | 待核 |"))
        cases.write_text(cases.read_text() + """
| TC-01 | 常规 | T14 H06 | 尚有余次 | 到期再领 | 到账 | 库存增加一次 | PASS | 两张读数图 |
| TC-02 | 现场 | T15 H06 TC-01 | 满额 | 回访 | 仍受限 | 未到期 | BLOCKED | 待回访 |
""")
        def diagnostic(command):
            return self.command("scripts/review_run.py", command, run)
        before = [diagnostic(cmd) for cmd in ("summary", "explore")]
        self.assertIn("1/2（50.00%）", before[0])
        self.assertIn("BLOCKED TC-02", before[1])
        cases.write_text(cases.read_text().replace("T14 H06", "T14 H06 D09")
                         .replace("T15 H06", "T15 H06 D09 D10"))
        self.assertEqual(before, [diagnostic(cmd) for cmd in ("summary", "explore")])

    def test_current_archive(self):
        body = (ROOT / "prompts/ReviewPrompt.md").read_bytes()
        version = re.search(r"Prompt 版本 (V[\w.-]+)", body.decode())[1]
        archive = ROOT / "prompts/archive"
        latest = archive / f"ReviewPrompt.{version}.md"
        self.assertEqual(set(archive.glob("*.md")), {archive / "ReviewPrompt.V1.0.0.md", latest})
        self.assertEqual(body, latest.read_bytes())
        self.assertIn("validation/" + version + "/", body.decode())

    def test_explore_is_blind_read_only_and_distinguishes_controls(self):
        run = self.start()
        features = run / "FeatureList.md"
        features.write_text(features.read_text() + """
| F-01 | private-marker | 结算 | 是 | TC-01 | 【一次性】 |
| F-02 | 任务 | 首页 | 是 | TC-02 | 【待复核】 |
| F-03 | 道具 | 商店 | 否 | TC-03 | 【可回访】 |
| F-04 | 新功能 | 无 | 否 | 无 | 【待解锁】 |
| F-05 | 成就 | 无 | 否 | TC-99 | 【受阻】 |
""")
        cases = run / "TestCases.md"
        cases.write_text(cases.read_text() + """
| TC-01 | 常规 | F-01 | 结算 | 领取 | +5 | +5 | PASS | 前后余额 |
| TC-02 | 现场 | F-02 TC-01 | 结算 | 重试 | +0 | +5 | FAIL | 待复核 |
| TC-03 | 专项 | F-03 | 道具 | 使用 | 减少 | 未及 | NOT TESTED | 重进 |
| TC-04 | 现场 | F-09 | 资源 | 使用 | -1 | -2 | FAIL | BUG-001 |
| TC-05 | 常规 | F-05 | 成就 | 打开 | 可用 | 无资格 | BLOCKED | 达成 |
""")
        (run / "BugList.md").unlink()
        (run / "PromptValidation.md").unlink()
        snapshot = {p: p.read_bytes() for p in run.rglob("*") if p.is_file()}
        out = self.command("scripts/review_run.py", "explore", run)
        self.assertEqual(snapshot, {p: p.read_bytes() for p in run.rglob("*") if p.is_file()})
        self.assertNotIn("private-marker", out)
        self.assertLess(out.index("一次性 F-01"), out.index("可回访 F-03"))
        for line in ("待复核 F-02", "未见可判定用例 F-03", "核对同行是否已有正常对照 TC-04",
                     "失败待核对归因或关联 TC-02", "检查是否还需边界或冲突对照 F-01",
                     "待解锁 F-04", "受阻 F-05", "BLOCKED TC-05", "关联 TC 缺失 F-05", "功能清单缺编号 F-09"):
            self.assertIn(line, out.splitlines())
        task = run / "TestTask.md"
        task.write_text(task.read_text().replace("完整提审", "专项回归"))
        features.unlink()
        out = self.command("scripts/review_run.py", "explore", run)
        self.assertIn("专项回归", out)
        self.assertIn("BLOCKED TC-05", out)
        self.assertNotIn("F-", out)

    def test_explore_rechecks_empty_pass_and_failed_control_without_rewriting(self):
        run = self.start()
        cases = run / "TestCases.md"
        cases.write_text(cases.read_text() + """
| TC-01 | 常规 | F-01 | 结算 | 领取 | +10 | +20 | FAIL | BUG-001 |
| TC-02 | 现场 | F-01 TC-01 | 余额 | 重进 | 不变 | 不变 | PASS | 核对读数 |
| TC-03 | 常规 | F-01 | 结算 | 领取 | +10 | +10 | PASS | |
| TC-04 | 常规 | F-01 | 结算 | 领取 | +10 | {{实际结果}} | PASS | 读数 |
| TC-05 | 常规 | F-01 | 结算 | 领取 | +10 | +10 | PASS | 前后读数 |
| TC-06 | 现场 | F-01 TC-05 | 余额 | 重进 | 不变 | 不变 | PASS | 已核对 |
""")
        before = cases.read_bytes()
        out = self.command("scripts/review_run.py", "explore", run)
        self.assertIn("PASS 待补实际结果或证据 TC-03、TC-04", out.splitlines())
        self.assertIn("核对同行是否已有正常对照 TC-02", out.splitlines())
        self.assertEqual(before, cases.read_bytes())

    def finish_zero(self, run, reg=False):
        bugs = run / "BugList.md"
        text = bugs.read_text().split("\n## BUG-")[0] + "\n本轮零新增\n"
        if reg:
            text += "\n## 历史缺陷回归\n首轮无待回归缺陷\n"
        bugs.write_text(text)
        report = run / "TestReport.md"
        text = report.read_text()
        text = re.sub(r"(?m)^\| \{\{数量\}\}.*(独立新增|首轮原缺陷).*", "| 0 | 0 | 0 | 0 | 0 |", text)
        text = text.replace("{{FAIL / INCONCLUSIVE / PASS，实测后选一项}}", "INCONCLUSIVE")
        report.write_text(re.sub(r"\{\{.*?\}\}", "待补验", text))
        self.command("scripts/build_repair_pack.py", run)
        with zipfile.ZipFile(next(run.glob("*.zip"))) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(len(z.namelist()), 1)
            self.assertIn("INCONCLUSIVE", z.read(z.namelist()[0]).decode())
        self.assertIn("[ZIP 下载]", report.read_text())

    def test_regression_progress_preserves_original_ids_and_revisits_blocks(self):
        first = self.start()
        self.finish_zero(first)
        bugs = first / "BugList.md"
        issue = """
## BUG-{} · 示例

| 严重程度 | P1 |
| 复现步骤 | 进入 |
| 预期结果 | 正常 |
| 实际结果 | 异常 |
| 实测复现率 | 1/1 |
| 修复建议 | 检查反馈 |
"""
        bugs.write_text(bugs.read_text().partition("本轮零新增")[0] +
                        "".join(issue.format(code) for code in ("001", "02", "03", "04")))
        report = first / "TestReport.md"
        report.write_text(report.read_text().replace("| 0 | 0 | 0 | 0 | 0 |", "| 0 | 4 | 0 | 0 | 4 |"))
        second = self.start("--baseline", first, epoch=EPOCH + 3600, build="2")
        current = second / "BugList.md"
        row = "| BUG-{} P1 进入 | TC-01 | 返回 | 不适用 | 阻塞 | 缺图 | 补验 |\n"
        current.write_text(current.read_text() + row.format("02") + row.format("03") * 2
                           + row.format("04").replace("缺图", "") + row.format("05"))
        before = current.read_bytes()
        out = self.command("scripts/review_run.py", "explore", second)
        for line in ("待验收 BUG-001", "阻塞待回访 BUG-02", "重复原编号 BUG-03",
                     "待补全或核对 BUG-04", "非首轮原编号 BUG-05"):
            self.assertIn(line, out.splitlines())
        self.assertEqual(before, current.read_bytes())
        # Historical steps may mention TC-99. Only this round's explicit links count.
        casefile = second / "TestCases.md"
        casefile.write_text(casefile.read_text() + """
| TC-01 | 回归 | BUG-001 | 进入 | 返回 | 正常 | 正常 | PASS | 当前入口 |
| TC-02 | 回归 | BUG-03 | 进入 | 退出 | 正常 | 缺前置 | BLOCKED | 补验 |
""")
        fixed = "| BUG-{} P1 原 TC-99 | {} | 对照正常 | 0/1 | 已验证修复（原路径） | 本轮图 | 通过 |\n"
        current.write_text(current.read_text().partition(row.format("02"))[0]
                           + fixed.format("001", "TC-01") + fixed.format("02", "同条件")
                           + fixed.format("03", "TC-01 TC-02") + fixed.format("04", "TC-77"))
        before = current.read_bytes()
        out = self.command("scripts/review_run.py", "explore", second)
        self.assertNotIn("BUG-001", out)
        self.assertIn("修复结论缺本轮 TC BUG-02", out.splitlines())
        self.assertIn("修复结论待核对关联用例 BUG-03 TC-02", out.splitlines())
        self.assertIn("修复结论待核对关联用例 BUG-04 TC-77", out.splitlines())
        self.assertEqual(before, current.read_bytes())
        limited = self.start("--baseline", first, "--minutes", "12", epoch=EPOCH + 7200)
        self.assert_times(limited, EPOCH + 7200, 480, 720)

    def test_generated_records_pack_and_regress(self):
        first = self.start("--sample", "original")
        self.finish_zero(first)
        original = (first / "TestReport.md").read_bytes()
        second = self.start("--baseline", first, epoch=EPOCH + 3600, build="2")
        self.assert_times(second, EPOCH + 3600)
        task = (second / "TestTask.md").read_text()
        self.assertIn("original / 专项回归", task)
        self.assertIn("| 原构建 | 1 |", task)
        self.assertIn("## 历史缺陷回归", (second / "BugList.md").read_text())
        # Only involved T items belong in a targeted regression.
        review = second / "ReviewChecklist.md"
        review.write_text(re.sub(r"(?m)^\| T(?!07).*", "", review.read_text()).replace(
            "NOT TESTED | | |", "BLOCKED | 无存档 | 待准备进度 |"))
        cases = second / "TestCases.md"
        cases.write_text(cases.read_text() +
                         "| TC-01 | 回归 | T07 H03 | 续局 | 返回 | 原进度 | 无存档 | BLOCKED | 补验 |\n")
        summary = self.command("scripts/review_run.py", "summary", second)
        self.assertIn("T BLOCKED T07", summary)
        self.assertIn("回归 0/1", summary)
        self.finish_zero(second, reg=True)
        self.assertEqual(original, (first / "TestReport.md").read_bytes())
        self.command("scripts/review_feedback.py", second, error="仅核算完整首轮")
        self.start("--baseline", second, epoch=EPOCH + 7200, error="须指定同名游戏")

    def test_summary_and_missing_rows(self):
        run = self.start()
        cases = run / "TestCases.md"
        review = run / "ReviewChecklist.md"
        status = ["PASS", "FAIL", "NOT TESTED", "BLOCKED", "N/A"]
        lines = [rf"| TC-0{i} | 现场 | H03 T07 | 局中 | 操作 | 依据 | 前\|后 | {s} | 证据或缺口 |"
                 for i, s in enumerate(status)]
        cases.write_text(cases.read_text() + "\n".join(lines) + "\n")
        review.write_text(review.read_text().replace("NOT TESTED | | |", "NOT TESTED | | 未及验证，需补测 |"))
        (run / "Evidence/a.PNG").touch()
        (run / "Evidence/log.txt").touch()
        (run / "copy.png").touch()
        args = ("scripts/review_run.py", "summary", run)
        timeline = run / "tab-events.jsonl"
        timeline.write_text('{"event":"busy"}\n{"event":"interrupted"}\n'
                            '{"event":"sample","frames":[{},{}],"parallel":true,'
                            '"active":false,"hints":["sampling-gap"]}\n')
        out = self.command(*args)
        self.assertIn("并行 1 批，后台或焦点未核 1 批，采样受限 1 批，争用 1 次，中断 1 次", out)
        timeline.write_text('{"event":')
        self.assertIn("采样记录不完整", self.command(*args))
        self.assertIn("2/4（50.00%）", out)
        self.assertIn("NOT TESTED 15", out)
        self.assertIn("现场 2/5", out)
        self.assertIn("归档截图 1", out)
        self.assertNotIn("H03", out)
        self.assertIn("H13", out)
        original = cases.read_text()
        cases.write_text(original + lines[0])
        self.command(*args, error="重复用例")
        cases.write_text(original.replace("H03", "H14"))
        self.command(*args, error="未知历史编号")
        cases.write_text(original.rstrip().rstrip("|"))
        self.command(*args, error="请核对首尾竖线")
        cases.write_text(original)
        review.write_text(re.sub(r"(?m)^\| T13 .*", "", review.read_text()))
        self.command(*args, error="缺必检行")

    def test_feedback(self):
        run = self.start()
        args = ("scripts/review_feedback.py", run)
        self.assertIn("待人工对照", self.command(*args))
        bugs = run / "BugList.md"
        body = bugs.read_text().split("\n## BUG-")[0]
        for n in range(1, 5):
            body += f"""## BUG-0{n} · 用例
| 严重程度 | P1 |
| 复现步骤 | 操作 |
| 预期结果 | 结果 |
| 实际结果 | 异常 |
| 实测复现率 | 1/1 |
| 修复建议 | 建议 |
"""
        bugs.write_text(body)
        data = run / "PromptValidation.md"
        original = data.read_text().replace("首轮总秒数 | -", "首轮总秒数 | 1800")
        original = original.replace("同条件功能 | -", "同条件功能 | 7/10")

        def record(detail, progress="完整", qa_count=3):
            text = original.replace("对照进度 | 待人工对照", "对照进度 | " + progress)
            text = text.replace("QA 原编号数 | -", f"QA 原编号数 | {qa_count}")
            data.write_text(text.replace("\n## 样本", detail + "\n## 样本"))
        details = """| BUG-01、BUG-02 | Q-1 | 有效 | P1 | - | 是 | 1 |
| - | Q-2 | 有效 | P0 | 取证不足 | - | 2 |
| - | Q-3 | 条件不同 | P1 | - | - | 3 |
| BUG-03 | - | 误报 | - | - | - | 4 |
"""
        record(details, "部分")
        self.assertIn("暂不计算整体检出率", self.command(*args))
        record(details)
        self.command(*args, error="首轮编号未列齐")
        record(details + "| BUG-04 | - | 忽略 | - | - | - | 5 |\n")
        out = self.command(*args)
        for value in ("有效率 1/2", "同条件检出率 1/2", "P0/P1 检出率 1/2",
                      "取证不足 1", "每小时有效 BUG 2.00", "覆盖率 7/10", "忽略 1"):
            self.assertIn(value, out)
        record(details + details)
        self.command(*args, error="重复")
        bugs.write_text("本轮零新增\n")
        record("")
        self.command(*args, error="QA 原编号数")
        record("", qa_count=0)
        self.assertIn("同条件检出率 不适用", self.command(*args))
