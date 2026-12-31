"""Exercise the skill, old CLI paths and weekly distribution in isolation."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from scripts import build_prebuild_kit as kit
from scripts import build_prebuild_report, check_game_audio, check_game_zip, check_refs, prebuild_recheck
from tests.prebuild.test_prebuild_report import record

SKILL = kit.ROOT / kit.SKILL
CORE = SKILL / 'FB-Prebuild'
SCRIPTS = kit.ROOT / 'scripts'


class PrebuildLayoutTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def cli(self, entry, *args, code=0):
        result = subprocess.run([sys.executable, '-I', '-B', entry, *args], cwd=self.root,
                                text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        return result.stdout

    def test_legacy_imports_use_the_single_shared_source(self):
        for module in (build_prebuild_report, check_game_audio, check_game_zip, check_refs, prebuild_recheck):
            expected = SKILL if module is check_refs else CORE
            self.assertEqual(Path(module.__file__).parent, expected)
        self.assertEqual(len(kit.FILES), 12)
        self.assertEqual(kit.ROOT / kit.FILES['name_audit.py'], CORE / 'name_audit.py')
        self.assertTrue(all((kit.ROOT / v).parent in (SKILL, CORE) for v in kit.FILES.values()))

    def test_static_cli_passthrough(self):
        source = self.root / 'app.js'
        source.write_text('new Audio("missing.ogg")')
        bundle = self.root / 'Game.zip'
        with ZipFile(bundle, 'w') as archive:
            archive.writestr('index.html', '<script src="app.js"></script>')
            archive.writestr('fbapp-config.json', '{"instant_games":{"navigation_menu_version":"NAV_BAR"}}')
            archive.write(source, source.name)
        for path, arg in [(CORE / 'check_game_audio.py', '.'), (CORE / 'check_game_zip.py', bundle),
                          (SKILL / 'check_refs.py', bundle)]:
            with self.subTest(path.name):
                actual = self.cli(SCRIPTS / path.name, arg, code=2)
                self.assertEqual(json.loads(actual), json.loads(self.cli(path, arg, code=2)))

    def test_legacy_and_skill_report_to_weekly(self):
        root = self.root / 'FB-Prebuild-Reports'
        old = SCRIPTS / 'build_prebuild_report.py'
        new = CORE / old.name
        for i, (start, finish) in enumerate(((old, new), (new, old)), 1):
            path = root / '演示项目' / 'B1' / str(i) / 'PrebuildRecord.md'
            self.cli(start, path, '--start', '只自检', '--game', '演示项目', '--demo')
            self.assertIn('只自检', path.read_text(encoding='utf-8'))
            data = record(mode='只自检').replace('| 构建 | 演示项目 |', '| 构建 | B1 |')
            data = data.replace('| 首要原因 | 演示项目 |', '| 首要原因 | 模拟示例 |')
            path.write_text(data, encoding='utf-8')
            self.cli(finish, path, '--phase', '生成报告')
            self.cli(finish, path)
            for suffix in ('html', 'md'):
                self.assertTrue((root / '提交' / f'演示项目_B1_2026-12-19_第{i:02}轮.{suffix}').is_file())
        portable = self.root / 'portable'
        portable.mkdir()
        shutil.copyfile(SCRIPTS / 'prebuild/build_prebuild_weekly.py', portable / 'build_prebuild_weekly.py')
        shutil.copyfile(kit.ROOT / 'templates/reports/prebuild_weekly.html', portable / 'prebuild_weekly.html')
        shutil.copyfile(CORE / 'prebuild_recheck.py', portable / 'prebuild_recheck.py')
        for folder in (SCRIPTS, portable):
            output = self.root / folder.name
            self.cli(folder / 'build_prebuild_weekly.py', root / '提交', '--week', '2026-W51',
                     '--demo', '--out', output)
            report = output / '2026-W51-demo' / 'PrebuildWeekly.json'
            summary = json.loads(report.read_text(encoding='utf-8'))
            self.assertEqual(summary['runs'], 2)
            self.assertEqual(summary['files']['duplicates'], 2)
            self.assertTrue(report.with_suffix('.html').is_file())
