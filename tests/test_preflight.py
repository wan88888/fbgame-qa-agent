"""CLI checks for local diagnostics and their separation from live tab evidence."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class PreflightTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for directory in ("scripts", "templates", "prompts"):
            shutil.copytree(ROOT / directory, self.root / directory)
        self.start = ["start", "--start", str(int(time.time())), "--game", "测试", "--build", "1"]

    def cli(self, *args, no_node=False):
        env = os.environ.copy()
        if no_node:
            env["PATH"] = str(self.root / "no-programs")
        result = subprocess.run([sys.executable, "-B", "scripts/review_run.py", *args],
                                cwd=self.root, text=True, env=env, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_start_no_node_or_queue(self):
        (self.root / "scripts/tab_leases.mjs").unlink()
        output = self.cli(*self.start, no_node=True)
        run = self.root / output.splitlines()[0]
        self.assertIn("安全降级", output)
        self.assertIn("终端 Node 未找到", output)
        data = json.loads((run / "preflight.json").read_text())
        self.assertEqual(data["辅助模块"], "缺失或不可读")
        self.assertEqual(data["Evidence"], "可写")
        self.assertEqual(len(list(run.glob("*.md"))), 7)
        self.assertEqual(list((run / "Evidence").iterdir()), [])
        self.assertFalse((run / "tab-events.jsonl").exists())
        self.assertNotIn(str(self.root), str(data))
        self.assertIn("默认不限时", (run / "TestTask.md").read_text())

    def test_three_games_register_without_launching_in_the_same_second(self):
        def start(name):
            output = self.cli("start", "--start", self.start[2], "--game", name, "--build", "1")
            self.assertIn("未取得开测资格", output)
            path, _, sample, timing = output.splitlines()[:4]
            run = self.root / path
            self.assertIn(f"| 游戏名、运行编号 | {name} / ", (run / "TestTask.md").read_text())
            checks = json.loads((run / "preflight.json").read_text())
            self.assertEqual(checks["Evidence"], "可写")
            self.assertEqual(checks["辅助模块"], "可读")
            self.assertIn("默认不限时", timing)
            self.assertFalse((run / "tab-events.jsonl").exists())
            return run.resolve(), sample, timing

        with ThreadPoolExecutor(max_workers=3) as pool:
            runs, samples, timings = zip(*pool.map(start, ["Demo A", "Demo B", "Demo C"]))
        self.assertEqual(len(set(runs)), 3)
        self.assertEqual(len(set(samples)), 3)
        self.assertEqual(len(set(timings)), 1)
        self.assertFalse((self.root / "validation/.tab-sessions").exists())

    @unittest.skipUnless(shutil.which("node"), "requires Node with built-in SQLite")
    def test_new_run_integrates_with_serial_gate_and_account_summary(self):
        run = self.root / self.cli(*self.start).splitlines()[0]
        self.assertIn("账号保护", (run / "TestTask.md").read_text())
        self.assertIn("串行与取证", (run / "TestReport.md").read_text())
        program = """
            import { version, queueGame } from './scripts/tab_leases.mjs'
            if (version !== process.argv[2]) throw Error('prompt version mismatch')
            const lease = queueGame({run:process.argv[1]})
            if (lease.poll().busy) throw Error('unexpected owner')
            lease.bind({id:'one', title:'fixture', url:'fixture'})
            lease.enter(true)
            const id = lease.check('ad')
            lease.leave()
            lease.finish(id, 'no-fill')
            lease.close({gameExited:true})
        """
        subprocess.run(["node", "--input-type=module", "-e", program, str(run), run.parents[1].name],
                       cwd=self.root, check=True)
        state = json.loads(subprocess.check_output(
            ["node", "scripts/tab_leases.mjs", "status", str(run)], cwd=self.root))
        self.assertEqual(state["game"], "idle")
        self.assertEqual(state["limits"]["ad"]["round"], 1)
        self.assertEqual(state["streak"], 1)
        self.assertFalse(list((run / "Evidence").iterdir()))

    def test_summary_separates_modes_and_untrusted_records(self):
        run = self.root / self.cli(*self.start).splitlines()[0]
        cases = run / "TestCases.md"
        cases.write_text(cases.read_text() +
                         "| TC-01 | 现场 | T07 | 续局 | 返回 | 原进度 | 无存档 | BLOCKED | 补验 |\n")
        review = run / "ReviewChecklist.md"
        review.write_text(review.read_text().replace("NOT TESTED | | |", "NOT TESTED | | 待补验 |"))
        args = ("summary", run)
        self.assertIn("以本轮报告为准", self.cli(*args))
        log = run / "tab-events.jsonl"
        log.write_text("")
        self.assertIn("无桌面自检记录", self.cli(*args))
        entries = [{"event": "preflight", "mode": mode, "reason": "private-do-not-print"}
                   for mode in ["enhanced", "observe-only", "blocked", "single"]]
        entries.extend([{"event": "reserve", "handoff": True}, {"event": "verified"},
                        {"event": "interrupted", "pending": True}])
        entries.append({"event": "sample", "mode": "single", "parallel": True, "frames": [{}],
                        "active": True, "hints": []})
        log.write_text("\n".join(json.dumps(e) for e in entries))
        summary = self.cli(*args)
        self.assertIn("本地自检", summary)
        self.assertIn("桌面自检最近为单帧", summary)
        self.assertIn("增强 1 次 · 单帧 1 次 · 只观察 1 次 · 阻塞 1 次", summary)
        self.assertIn("单帧降级采样 1 批", summary)
        self.assertIn("前台独占 1 次，其中需交接 1 次，操作前核对 1 次，核对后中断 1 次", summary)
        self.assertIn("不据此计算实际操作或刷新次数", summary)
        self.assertNotIn("private-do-not-print", summary)
        (run / "preflight.json").write_text('{"Python":"private-do-not-print"}')
        log.write_text('{"event":"preflight","mode":"private-do-not-print"}')
        summary = self.cli(*args)
        self.assertIn("自检记录不完整", summary)
        self.assertIn("采样记录不完整", summary)
        self.assertNotIn("private-do-not-print", summary)
        self.assertIn("TC BLOCKED TC-01", summary)
