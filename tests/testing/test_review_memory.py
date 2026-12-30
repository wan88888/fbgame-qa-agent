"""End-to-end checks in a temporary project. No production records or browser."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class ProjectFixture(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for part in ("scripts", "references", "templates", "prompts"):
            shutil.copytree(ROOT / part, self.root / part)
        self.index = self.root / "references/experience_index.json"
        self.db = self.root / "validation/.experience/usage.sqlite3"

    def cli(self, *args, error=False, tool="review_memory"):
        result = subprocess.run([sys.executable, "-B", f"scripts/{tool}.py", *args],
                                cwd=self.root, text=True, capture_output=True)
        if error:
            self.assertNotEqual(result.returncode, 0, result.stdout)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def start(self, epoch=1797500000, *args):
        out = self.cli("start", "--start", str(epoch), "--game", "private-game", "--build", "test",
                       *args, tool="review_run")
        return self.root / out.splitlines()[0]

    def finalized(self, epoch=1797500000, *args):
        run = self.start(epoch, *args)
        bugs = run / "BugList.md"
        bugs.write_text(bugs.read_text().split("\n## BUG-")[0]+''.join(f"""
## BUG-{i:02} · 余额不足
| 严重程度 | P1 |
| 复现步骤 | 操作 |
| 预期结果 | 结果 |
| 实际结果 | 异常 |
| 实测复现率 | 1/1 |
| 修复建议 | 检查反馈 |
""" for i in (1,2,3)))
        report = run / "TestReport.md"
        text = re.sub(r"(?m)^\| \{\{数量\}\}.*独立新增.*", "| 0 | 3 | 0 | 0 | 3 |", report.read_text())
        text = text.replace("{{FAIL / INCONCLUSIVE / PASS，实测后选一项}}", "FAIL")
        report.write_text(re.sub(r"\{\{.*?\}\}", "完成", text))
        cases = run / "TestCases.md"
        cases.write_text(cases.read_text()+"""
| TC-01 | 专项 | F-01 EXP-012 | 余额 | 对照 | 正常 | 异常 | FAIL | BUG-01、BUG-02 private-proof |
| TC-02 | 现场 | F-01 EXP-012 | 余额 | 重做 | 正常 | 异常 | FAIL | BUG-01、BUG-03 |
| TC-03 | 常规 | F-02 EXP-027 | 冷却 | 对照 | 等待 | 受阻 | BLOCKED | 未验证 |
| TC-04 | 常规 | F-01 EXP-012 | 余额 | 对照 | 正常 | 正常 | PASS | 记录 |
""")
        return run


class MemoryTests(ProjectFixture):
    def test_catalog_uses_exact_source_and_read_only_queries(self):
        self.assertIn("6 类", self.cli("check"))
        hits = json.loads(self.cli("search", "激励广告 余次 冷却 private-marker", "--json"))
        self.assertEqual([h["id"] for h in hits[:2]], ["EXP-027","EXP-028"])
        for h in hits:
            self.assertNotIn("private-marker", str(h))
            source = (self.root / h["source"]).read_text()
            self.assertIn(h["trigger"], source)
            self.assertIn(h["action"], source)
            self.assertIn(h["expected"], source)
        self.assertIn("EXP-027", self.cli("search", "Ｔ１４"))
        self.assertNotIn("EXP-027", self.cli("search", "T140"))
        self.assertIn("EXP-037", self.cli("search", "Revive", "--limit", "1"))
        self.assertIn("未匹配", self.cli("search", "unrecognized"))
        self.assertEqual(json.loads(self.cli("stats", "--json")), [])
        self.assertFalse(self.db.exists())

    def test_disabled_candidates_duplicates_and_broken_references(self):
        items = json.loads(self.index.read_text())
        items[0]["status"] = "候选"
        items[1]["status"] = "停用"
        self.index.write_text(json.dumps(items))
        self.assertEqual(json.loads(self.cli("search", "三消 倒水", "--json")), [])
        self.assertIn("候选 1", self.cli("check"))
        for bad in (items[:-1],items+[items[0]],[dict(items[0], guide="../../validation"),*items[1:]],
                    [dict(items[0],signals=["三消","三消"]),*items[1:]],
                    [dict(items[0],status="unknown"),*items[1:]]):
            self.index.write_text(json.dumps(bad))
            self.cli("check", error=True)

    def test_next_game_uses_a_new_curated_method_without_raw_history(self):
        guide = self.root / "references/exploration/board.md"
        guide.write_text(guide.read_text() + "\n| 双层棋盘 | 对照两层交换 | 核对层级和下一次操作 |\n")
        row = dict(id="EXP-900",guide="board",trigger="双层棋盘",signals=["双层棋盘"],status="启用")
        self.index.write_text(json.dumps(json.loads(self.index.read_text())+[row]))
        run = self.start()
        for name in ("BugList.md","PromptValidation.md","TestReport.md"):
            (run / name).unlink()
        self.db.parent.mkdir()
        self.db.write_bytes(b"not a database")
        features = run / "FeatureList.md"
        features.write_text(features.read_text()+"""
| F-01 | 激励广告 | 首页 | 是 | TC-01 | 可见 |
| F-02 | 双层棋盘 private-secret | 局内 | 是 | - | 【一次性】 |
| F-03 | 倒水 | 首页 | 是 | - | 【受阻】 |
| F-04 | 三消 | 首页 | 是 | - | 【待解锁】 |
| F-05 | 拖动 | 首页 | 是 | - | 【历史】 |
| F-06 | 滑动 | 首页 | 是 | TC-02 | 未提供 |
""")
        cases = run / "TestCases.md"
        cases.write_text(cases.read_text()+"""
| TC-01 | 专项 | F-01 EXP-027 | 初始 | 对照 | 通过 | 达标 | PASS | 截图 |
| TC-02 | 常规 | F-06 | 未开放 | 观察 | 无 | 未提供 | N/A | 未提供 |
""")
        before = {p:p.read_bytes() for p in run.rglob("*") if p.is_file()}
        out = self.cli("explore",run,tool="review_run")
        self.assertLess(out.index("EXP-900 F-02"),out.index("EXP-028 F-01"))
        self.assertIn("核对层级和下一次操作",out)
        for fragment in ("private-secret","EXP-027","EXP-001","EXP-002","EXP-031"):
            self.assertNotIn(fragment,out)
        self.assertEqual(before,{p:p.read_bytes() for p in run.rglob("*") if p.is_file()})
        self.index.unlink()
        out = self.cli("explore",run,tool="review_run")
        self.assertIn("索引不可用",out)
        self.assertIn("受阻 F-03",out)

    def test_sync_deduplicates_reviews_and_replaces_only_one_round(self):
        run = self.finalized()
        self.assertIn("待核编号 3",self.cli("sync",run))
        validation = run / "PromptValidation.md"
        text = validation.read_text().replace("对照进度 | 待人工对照", "对照进度 | 部分")
        text = text.replace("\n## 样本","""
| BUG-01、BUG-02 | Q-01 | 有效 | P1 | - | 是 | 已复核 |
| BUG-03 | - | 误报 | - | - | - | 误报依据 |

## 样本""")
        validation.write_text(text)
        for _ in range(2):
            self.cli("sync",run)
        def stats():
            data = json.loads(self.cli("stats","--json"))
            self.assertEqual([r["id"] for r in data],["EXP-012"])
            row = data[0]
            return [row[k] for k in ("runs","cases","confirmed","false_positives","pending")]
        self.assertEqual(stats(),[1,3,1,1,0])
        self.cli("sync",self.finalized(1797600000))
        self.assertEqual(stats(),[2,6,1,1,3])
        validation.write_text(text.replace("误报 | -","有效 | P1"))
        self.cli("sync",run)
        self.assertEqual(stats(),[2,6,2,0,3])
        for value in ("private-game","private-proof","BUG-01",str(run)):
            self.assertNotIn(value.encode(),self.db.read_bytes())
        cases = run / "TestCases.md"
        for bad in ("EXP-999","EXP-01"):
            body = cases.read_text()
            cases.write_text(body.replace("EXP-012",bad))
            self.cli("sync",run,error=True)
            self.assertEqual(stats(),[2,6,2,0,3])
            cases.write_text(body)
        validation.write_text(text.replace("BUG-03","BUG-04"))
        self.cli("sync",run,error=True)
        self.assertEqual(stats(),[2,6,2,0,3])

    def test_regression_limited_to_original_defects(self):
        first = self.finalized()
        second = self.start(1797600000,"--baseline",first)
        (second / "FeatureList.md").write_text("| F-01 | 三消 | 首页 | 是 | - | 可见 |")
        out = self.cli("explore",second,tool="review_run")
        self.assertIn("EXP-012 BUG-",out)
        self.assertNotIn("EXP-001",out)
        self.cli("sync",second,error=True)
        self.assertFalse(self.db.exists())

    def test_wrong_round_and_empty_case_table_do_not_replace_history(self):
        run = self.finalized()
        other = self.finalized(1797600000)
        self.cli("sync",run)
        before = self.cli("stats","--json")
        for name in ("TestCases.md","PromptValidation.md"):
            path = run / name
            original = path.read_text()
            path.write_text((other / name).read_text())
            self.assertIn("不符",self.cli("sync",run,error=True))
            path.write_text(original)
        cases = run / "TestCases.md"
        cases.write_text(cases.read_text().partition("\n| TC-01 ")[0])
        self.assertIn("用例表为空",self.cli("sync",run,error=True))
        self.assertEqual(self.cli("stats","--json"),before)

    def test_sensitive_source_rejected_without_echo(self):
        guide = self.root / "references/exploration/board.md"
        guide.write_text(guide.read_text().replace("| 三消或连锁反应 |", "| 三消或连锁反应 | 账号=private-secret "))
        error = self.cli("check",error=True)
        self.assertIn("脱敏",error)
        self.assertNotIn("private-secret",error)
