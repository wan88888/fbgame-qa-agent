"""Exercise release cleanup entirely inside a temporary project directory."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from scripts import build_prebuild_kit as kit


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
                    self.assertEqual(archive.read('FB-Prebuild/' + name), (kit.ROOT / source).read_bytes())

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
