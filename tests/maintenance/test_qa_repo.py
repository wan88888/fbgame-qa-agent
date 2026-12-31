"""Exercise maintenance checks in disposable folders without running the full suite recursively."""
from contextlib import redirect_stdout
from datetime import datetime
from io import StringIO
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import BadZipFile, ZipFile

from scripts import qa_repo as qa


class RepositoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def write(self, path, text):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding='utf-8')
        return file

    def test_cli_help_from_outside_the_repository(self):
        for name in ("review_run", "review_memory", "review_strategy", "review_quality", "review_evaluation",
                     "review_feedback", "review_retro", "build_repair_pack", "build_test_overview",
                     "build_prebuild_weekly", "sync_prebuild", "qa_repo"):
            with self.subTest(script=name):
                script = qa.ROOT / "scripts" / (name + ".py")
                output = qa.command([sys.executable, "-I", "-B", str(script), "--help"], cwd=self.root)
                self.assertIn(script.name, output)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_missing_test_package_cannot_silently_reduce_coverage(self):
        for rel in qa.REQUIRED:
            self.write(rel, "ok")
        for name in qa.RECORDS:
            self.write(f"templates/testing/{name}.md", "ok")
        (self.root / "tests/reporting/__init__.py").unlink()
        with self.assertRaisesRegex(ValueError, "tests/reporting/__init__"):
            qa.layout(self.root)

    def test_links_anchors_and_code(self):
        self.write('说明.md', '## 1. FB 自检\n<a id="旧入口"></a>')
        page = self.write('docs/a.md', '''[正常](../说明.md#1-fb-自检)
[旧入口](../说明.md#旧入口)
[网页](https://example.org/)
`[举例](not-a-file)`
~~~md
[举例](not-a-file)
~~~''')
        self.assertIn('2 个', qa.links(self.root, ['docs/a.md']))
        page.write_text('[错误](../说明.md#过时)\n[不存在](missing.md)\n[越界](../../)')
        with self.assertRaisesRegex(ValueError, '3 处异常'):
            qa.links(self.root, ['docs/a.md'])

    def test_snapshot_mismatch_and_extra(self):
        self.write('prompts/ReviewPrompt.md', 'Prompt 版本 V2.0')
        self.write('prompts/archive/ReviewPrompt.V1.0.0.md', 'BASE')
        latest = self.write('prompts/archive/ReviewPrompt.V2.0.md', 'mismatch')
        self.write('scripts/tab_leases.mjs', "export const version = 'V2.0'")
        with self.assertRaises(ValueError):
            qa.versions(self.root)
        latest.write_text('Prompt 版本 V2.0')
        self.assertIn('V2.0', qa.versions(self.root))
        self.write('prompts/archive/ReviewPrompt.V1.1.md', 'extra')
        with self.assertRaises(ValueError):
            qa.versions(self.root)

    def test_empty_core_file_and_extra_template(self):
        for rel in qa.REQUIRED:
            self.write(rel, 'ok')
        for name in qa.RECORDS:
            self.write(f'templates/testing/{name}.md', 'ok')
        qa.layout(self.root)
        self.write('templates/testing/extra.md', 'extra')
        self.write('AGENTS.md', '')
        with self.assertRaisesRegex(ValueError, 'AGENTS.md.*templates'):
            qa.layout(self.root)

    def test_missing_invalid_stale_and_duplicate_release_never_repaired(self):
        with patch.object(qa.kit, 'OUTPUT_DIR', self.root):
            self.assertIn('使用仓库源码', qa.release())
            path = self.write(qa.kit.KIT_NAME, 'broken')
            with self.assertRaises(BadZipFile):
                qa.release()
            self.assertEqual(path.read_text(), 'broken')
            with ZipFile(path, 'w') as z:
                for key in qa.kit.FILES:
                    z.writestr('FB-Prebuild/' + key, b'old')
            with self.assertRaisesRegex(ValueError, '源码不一致'):
                qa.release()
            qa.kit.package(path)
            self.assertIn('完整', qa.release())
            old = qa.kit.package(self.root / 'FB-Prebuild-V0.5.zip')
            self.assertEqual(qa.release()[0], qa.WARN)
            self.assertTrue(old.exists())
            path.unlink()
            self.assertEqual(qa.release()[0], qa.WARN)

    def test_sensitive_names(self):
        for name in ('config/.env', '.env.local', 'private.pem', 'foo/id_rsa', 'validation/game/secret',
                     'keys/mobile.p12', 'data/FB-Prebuild-Reports/提交/demo.html'):
            self.assertTrue(qa.sensitive(name), name)
        for name in ('.env.example', '.env.sample', 'validation/ValidationSummary.md', 'scripts/review_run.py'):
            self.assertFalse(qa.sensitive(name), name)

    def test_command_failure_skip_and_empty_suite(self):
        with self.assertRaises(ValueError):
            qa.command([sys.executable, '-c', 'raise SystemExit(7)'])
        with self.assertRaises(ValueError):
            qa.command([sys.executable, '-c', "print('Ran 0 tests')"], suite='python')
        result = qa.command([sys.executable, '-c', "print('# tests 3\\n# skipped 0\\n# todo 1')"], suite='node')
        self.assertEqual(result[0], qa.WARN)

    def test_failures_are_not_suppressed_and_health_writes_no_report(self):
        def fail():
            raise ValueError('raw-error-must-not-be-saved')
        items = [('a', fail), ('b', lambda: 'ok'), ('c', lambda: (qa.WARN, 'missing'))]
        with patch.object(qa, 'ROOT', self.root), patch.object(qa, 'checks', return_value=items), \
                redirect_stdout(StringIO()), patch.object(sys, 'argv', ['qa_repo.py', 'health']):
            self.assertEqual(qa.main(), 1)
            self.assertFalse(list(self.root.iterdir()))
            sys.argv[1] = 'regression'
            self.assertEqual(qa.main(), 1)
            result, = (self.root / 'validation/maintenance').glob('*.md')
            text = result.read_text(encoding='utf-8')
            self.assertIn('通过 1 组 · 提醒 1 组 · 失败 1 组', text)
            self.assertNotIn('raw-error-must-not-be-saved', text)

    def test_report_rejects_link(self):
        target = self.root / 'other'
        target.mkdir()
        (self.root / 'validation').symlink_to(target, target_is_directory=True)
        with patch.object(qa, 'ROOT', self.root), self.assertRaises(ValueError):
            qa.report([], datetime.now(), 'no')
        self.assertFalse(list(target.iterdir()))

    def test_help_only_for_maintenance(self):
        for phrase in ('检查QA仓库健康状态', '对 QA 仓库执行完整回归验证'):
            out = subprocess.check_output([sys.executable, '-B', qa.ROOT / 'scripts/review_run.py', 'help', phrase],
                                          cwd=self.root, text=True)
            self.assertIn('未执行任务', out)
            self.assertIn('qa_repo.py', out)
