"""Exercise release cleanup entirely inside a temporary project directory."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from scripts import build_prebuild_kit as kit


class TestPrebuildSyncRules(unittest.TestCase):
    def test_qa_entries_follow_project_concurrency_requirements(self):
        skill = (kit.ROOT / kit.SKILL / 'SKILL.md').read_text(encoding='utf-8')
        standalone = kit.file_bytes('AGENTS.md').decode('utf-8')
        for name, entry in [('skill', skill), ('standalone', standalone)]:
            with self.subTest(entry=name):
                self.assertIn('冷启动', entry)
                self.assertIn('并发风险单列', entry)
                self.assertIn('只有项目明确要求互斥时，才验证末次额度只能成功使用一次', entry)
                self.assertNotIn('本包要求末次额度互斥', entry)
                self.assertNotIn('双端争用末次额度仅一次成功', entry)


class TestPrebuildKit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.output = self.root / 'prebuild-pilot'
        override = patch.object(kit, 'OUTPUT_DIR', self.output)
        override.start()
        self.addCleanup(override.stop)
        self.latest = self.output / kit.KIT_NAME
        self.old = kit.package(self.output / 'archive/FB-Prebuild-V1.4.zip')

    def test_publish_and_rebuild(self):
        for name in ('FB-Prebuild-V1.3.zip', 'FB-Prebuild-V1.6-自动命名版.zip',
                     'archive/FB-Prebuild-V1.6-c99d58f81b24.zip', 'FB-Prebuild-V1.6 (1).zip'):
            (self.output / name).write_bytes(self.old.read_bytes())
        self.latest.write_bytes(b'previous build')
        for _ in range(2):
            self.assertEqual(kit.build_latest(), self.latest)
            self.assertEqual(list(self.output.rglob('*.zip')), [self.latest])
            with ZipFile(self.latest) as archive:
                self.assertIsNone(archive.testzip())
                self.assertEqual(len(archive.namelist()), len(kit.FILES))
                for name, source in kit.FILES.items():
                    expected = (kit.ROOT / source).read_bytes()
                    if name == 'AGENTS.md':
                        expected += b'\n' + (kit.ROOT / 'scripts/PrebuildStandalone.md').read_bytes()
                    self.assertEqual(archive.read('FB-Prebuild/' + name), expected)

    def test_cleanup_scope(self):
        protected = ['FB-Prebuild-Weekly.zip', 'archive/Game_Build-2_20261217.zip',
                     'FB-Prebuild-V1.4-试用说明.md', 'FB-Prebuild-V1.4-报告.zip']
        for name in protected:
            with ZipFile(self.output / name, 'w') as archive:
                archive.writestr('report.html', 'keep')
        outside = kit.package(self.root / 'outside/FB-Prebuild-V1.2.zip')
        (self.output / 'link').symlink_to(outside.parent, target_is_directory=True)
        alias = self.output / 'FB-Prebuild-V1.1.zip'
        alias.symlink_to(outside)
        kit.build_latest()
        self.assertTrue(outside.exists())
        self.assertTrue(alias.is_symlink())
        self.assertFalse(self.old.exists())
        for name in protected:
            self.assertTrue((self.output / name).is_file(), name)

    def test_failed_build_or_verification_preserves_both_releases(self):
        self.latest.write_bytes(b'previous build')
        before = {p: p.read_bytes() for p in self.output.rglob('*.zip')}
        with patch.dict(kit.FILES, {'missing': self.root / 'missing'}):
            with self.assertRaises(FileNotFoundError):
                kit.build_latest()
        with patch.object(ZipFile, 'testzip', return_value='damaged'):
            with self.assertRaisesRegex(ValueError, '完整性'):
                kit.build_latest()
        with patch.object(ZipFile, 'read', return_value=b'wrong content'):
            with self.assertRaisesRegex(ValueError, '源码'):
                kit.build_latest()
        self.assertEqual({p: p.read_bytes() for p in self.output.rglob('*.zip')}, before)
        self.assertFalse(list(self.output.glob('.prebuild-*')))

    def test_portable_audio_suite_and_standalone_rules(self):
        import subprocess
        import sys
        with ZipFile(self.old) as archive:
            archive.extractall(self.root)
        tool = self.root / 'FB-Prebuild'
        self.assertFalse((tool / 'test_game_audio.py').exists())
        entry = (tool / 'AGENTS.md').read_text(encoding='utf-8')
        for phrase in ('regression.md', 'check_refs.py', 'check_game_audio.py'):
            self.assertIn(phrase, entry)
        (tool / 'test_game_audio.py').write_bytes((kit.ROOT / kit.SKILL / 'FB-Prebuild/test_game_audio.py').read_bytes())
        result = subprocess.run([sys.executable, '-B', '-m', 'unittest', 'test_game_audio'],
                                cwd=tool, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('Ran 0 tests', result.stderr)

    def test_resource_scan_on_packaged_tool(self):
        import json
        import subprocess
        import sys
        with ZipFile(self.old) as archive:
            archive.extractall(self.root)
        bundle = self.root / 'game.zip'
        with ZipFile(bundle, 'w') as z:
            z.writestr('index.html', '<script src="js/app.js"></script><link rel="stylesheet" href="ui.css">')
            z.writestr('js/app.js', 'import "./module.js"; new Audio("sfx.ogg")')
            z.writestr('ui.css', 'body { background:url(img/a.png) }')
        command = [sys.executable, '-I', '-B', 'FB-Prebuild/check_refs.py', bundle.name]
        result = subprocess.run(command, cwd=self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2, result.stderr)
        missing = {item[2] for item in json.loads(result.stdout)['missing']}
        self.assertEqual(missing, {'js/module.js', 'sfx.ogg', 'img/a.png'})
        with ZipFile(bundle, 'a') as z:
            for name in missing:
                z.writestr(name, b'')
        result = subprocess.run(command, cwd=self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
