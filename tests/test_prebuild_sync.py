"""Two disposable working trees. No network or Git mutations."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import sync_prebuild as s


class TestSync(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.qa = root / 'qa'
        self.dev = root / 'dev'
        self.skill = self.dev / s.SKILL
        self.base = self.qa / s.BASE
        base = {}
        for name, local in s.SHARED.items():
            data = name.encode()
            base[name] = s.digest(data)
            for path in (self.qa / local, self.skill / name):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
        self.base.write_bytes(s.encode(base))
        self.local = self.qa / 'scripts/check_game_audio.py'
        self.remote = self.skill / 'FB-Prebuild/check_game_audio.py'
        self.original = self.local.read_bytes()
        self.wrapper = self.skill / 'SKILL.md'
        self.wrapper.write_bytes(b'dev only')

    def run_sync(self, *args):
        with redirect_stdout(StringIO()) as log:
            s.sync(self.qa, self.dev, *args)
        return log.getvalue()

    def test_preview_and_directions(self):
        before = self.base.read_bytes()
        self.remote.write_bytes(b'audio')
        local = self.qa / 'references/PrebuildRegression.md'
        local.write_bytes(b'qa change')
        self.assertIn('研发 → QA', self.run_sync())
        self.assertIn('QA → 研发', self.run_sync(s.TO_DEV))
        self.run_sync(s.FROM_DEV)
        self.assertEqual(self.local.read_bytes(), self.original)
        self.assertEqual(self.base.read_bytes(), before)
        self.assertEqual((self.skill / 'regression.md').read_bytes(), b'regression.md')
        self.run_sync(s.FROM_DEV, True)
        self.assertEqual(self.local.read_bytes(), b'audio')
        self.assertEqual(local.read_bytes(), b'qa change')
        self.assertEqual((self.skill / 'regression.md').read_bytes(), b'regression.md')
        self.run_sync(s.TO_DEV, True)
        self.assertEqual((self.skill / 'regression.md').read_bytes(), b'qa change')
        self.assertIn('基线一致', self.run_sync())
        self.assertEqual(self.wrapper.read_bytes(), b'dev only')
        self.assertIn('基线一致', self.run_sync(s.FROM_DEV, True))

    def test_conflict_blocks_all_until_manually_resolved(self):
        self.remote.write_bytes(b'dev')
        self.local.write_bytes(b'qa')
        (self.skill / 'check_refs.py').write_bytes(b'also new')
        before = self.base.read_bytes()
        for mode in (s.TO_DEV, s.FROM_DEV):
            with self.assertRaisesRegex(ValueError, '冲突'):
                self.run_sync(mode, True)
        self.assertEqual(self.base.read_bytes(), before)
        self.assertEqual(self.local.read_bytes(), b'qa')
        self.assertEqual(self.remote.read_bytes(), b'dev')
        self.assertEqual((self.qa / 'scripts/check_refs.py').read_bytes(), b'check_refs.py')
        self.remote.write_bytes(b'resolved')
        self.local.write_bytes(b'resolved')
        self.run_sync(s.FROM_DEV, True)
        self.assertIn('基线一致', self.run_sync())

    def test_deleted_symlink_unknown_and_invalid_baseline(self):
        self.remote.unlink()
        with self.assertRaises(ValueError):
            self.run_sync(s.TO_DEV, True)
        self.remote.symlink_to(self.wrapper)
        with self.assertRaises(ValueError):
            self.run_sync(s.TO_DEV, True)
        self.remote.unlink()
        self.remote.write_bytes(self.original)
        unknown = self.skill / 'FB-Prebuild/new_dependency.py'
        unknown.write_bytes(b'new')
        with self.assertRaisesRegex(ValueError, '未映射'):
            self.run_sync(s.FROM_DEV, True)
        unknown.unlink()
        self.base.write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError, '基线'):
            self.run_sync(s.FROM_DEV, True)

    def test_failed_baseline_write_rolls_back(self):
        before = self.base.read_bytes()
        self.remote.write_bytes(b'new')
        replace = s.replace
        def fail(path, old, new):
            if path == self.base:
                raise OSError('write failed')
            replace(path, old, new)
        with patch.object(s, 'replace', fail), self.assertRaises(OSError):
            self.run_sync(s.FROM_DEV, True)
        self.assertEqual(self.base.read_bytes(), before)
        self.assertEqual(self.local.read_bytes(), self.original)
        self.assertEqual(self.remote.read_bytes(), b'new')

    def test_status_is_read_only(self):
        with self.assertRaises(ValueError):
            self.run_sync('status', True)
