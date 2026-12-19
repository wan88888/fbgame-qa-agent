"""Offline fixtures. No real bundle, SDK calls, user data or game sessions."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import warnings
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts' / 'check_game_zip.py'


class CheckGameZip(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / '本地.zip'
        self.dist = self.root / '已测目录'
        self.assets = {
            'index.html': b'<script src="https://connect.facebook.net/en_US/fbinstant.8.0.js"></script>'
                          b'<script src="js/game.js?v=42"></script><link rel="stylesheet" href="style.css">',
            'fbapp-config.json': b'{"instant_games":{"navigation_menu_version":"NAV_BAR"}}',
            'js/game.js': b'/* fixture */',
            'style.css': b'body{}',
        }
        for name, content in self.assets.items():
            file = self.dist / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(content)

    def pack(self):
        with zipfile.ZipFile(self.path, 'w') as archive:
            for name, content in self.assets.items():
                archive.writestr(name, content)

    def check(self, code, compare=False, game_name=None):
        before = self.path.read_bytes()
        command = [sys.executable, str(SCRIPT), str(self.path)]
        if compare:
            command += ['--tested-dir', str(self.dist)]
        if game_name is not None:
            command += ['--game-name', game_name]
        run = subprocess.run(command, cwd=self.root, capture_output=True, encoding='utf-8')
        self.assertEqual(run.returncode, code, run.stdout + run.stderr)
        self.assertEqual(self.path.read_bytes(), before)
        data = json.loads(run.stdout)
        self.assertEqual(data['sha256'], hashlib.sha256(before).hexdigest())
        return data

    def test_same_contents_and_no_directory(self):
        self.pack()
        self.assertTrue(self.check(0, True)['compared'])
        self.assertFalse(self.check(0)['compared'])

    def test_forbidden_marks_even_if_names_match(self):
        entry = self.assets['index.html']
        for mark in ('!', '！'):
            with self.subTest(mark=mark):
                name = 'Game' + mark
                self.path = self.root / (name + '.zip')
                self.assets['index.html'] = f'<title>{name}</title>'.encode() + entry
                self.pack()
                result = self.check(1, game_name=name)
                self.assertEqual(len(result['errors']), 3)
                self.assertFalse(result['review'])

    def test_static_title_entities_and_unrelated_text(self):
        self.assets['index.html'] += b'<title>Game&#33;</title>'
        self.pack()
        self.assertIn('F17', self.check(1)['errors'][0])
        self.path = self.root / 'A & B.zip'
        self.assets['index.html'] = self.assets['index.html'].replace(
            b'Game&#33;', b'A &amp; B') + b'<svg><title>Icon!</title></svg><button>Play!</button>'
        self.pack()
        self.check(0, game_name='A & B')

    def test_name_comparison_case_spaces_and_filename(self):
        self.path = self.root / 'Blue Sky.zip'
        self.assets['index.html'] += b'<title>BlueSky</title>'
        self.pack()
        self.assertIn('F18', self.check(2, game_name='Blue Sky')['review'][0])
        self.assertEqual(len(self.check(2, game_name='Blue sky')['review']), 2)

    def test_stale_missing_and_extra_assets(self):
        del self.assets['style.css']
        self.assets['js/game.js'] = b'old'
        self.assets['test.js'] = b'leftover'
        self.pack()
        result = self.check(1, True)
        self.assertFalse(result['compared'])
        self.assertEqual(len(result['errors']), 3)

    def test_wrapper_folder(self):
        self.assets = {'app/' + k: v for k, v in self.assets.items()}
        self.pack()
        self.assertEqual(len(self.check(1)['errors']), 2)

    def test_config(self):
        for raw in (b'{', b'[]', b'{"instant_games":{}}',
                    b'{"instant_games":{"navigation_menu_version":"nav_bar"}}'):
            with self.subTest(raw=raw):
                self.assets['fbapp-config.json'] = raw
                self.pack()
                self.assertTrue(self.check(1)['errors'])

    def test_review_instead_of_false_success(self):
        self.assets['index.html'] = b'<!--<script src="https://connect.facebook.net/en_US/fbinstant.8.0.js"></script>--><script src="js/GAME.js?token=secret"></script>'
        self.assets['PrebuildReport.md'] = b''
        self.pack()
        result = self.check(2)
        self.assertEqual(len(result['review']), 3)
        self.assertNotIn('secret', str(result))

    def test_prebuild_reports_and_tools_require_review(self):
        for name in ('FB-Prebuild/README.md', 'FB-Prebuild-Reports/demo.txt',
                     'QARegression.md', 'PrebuildReport.html', 'PrebuildRecord.md', 'PrebuildTiming.json',
                     'build_prebuild_report.py', 'prebuild_report.html'):
            self.assets[name] = b''
        self.pack()
        self.assertEqual(len(self.check(2)['review']), 8)

    def test_submission_copies_require_review(self):
        for suffix in ('.html', '.md'):
            self.assets['reports/星港拼图_1.2.3_2026-12-19_第01轮' + suffix] = b''
        self.pack()
        self.assertEqual(len(self.check(2)['review']), 2)

    def test_duplicate_entry_and_ambiguous_paths(self):
        self.assets['../outside.txt'] = b''
        self.pack()
        with warnings.catch_warnings(), zipfile.ZipFile(self.path, 'a') as archive:
            warnings.simplefilter('ignore', UserWarning)
            archive.writestr('index.html', self.assets['index.html'])
        self.assertEqual(len(self.check(1)['errors']), 2)
        self.assertFalse((self.root / 'outside.txt').exists())

    def test_damaged_data(self):
        self.pack()
        self.path.write_bytes(self.path.read_bytes().replace(b'/* fixture */', b'/* changed */'))
        self.assertTrue(self.check(1)['errors'])
        self.path.write_bytes(b'not a zip')
        self.assertTrue(self.check(1)['errors'])


if __name__ == '__main__':
    unittest.main()
