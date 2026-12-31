"""Audio regression tests. Run python3 -B -m unittest test_game_audio."""
import hashlib
from pathlib import Path
import tempfile
import unittest
import zipfile

from build_prebuild_report import HOLD, verify_zip
from check_game_audio import AudioScan, inspect_source
from check_game_zip import inspect_bundle


def scan_code(text, filename='game.js'):
    scan = AudioScan()
    scan.add(filename, text.encode())
    return scan.result()


class AudioTests(unittest.TestCase):
    def test_web_audio_no_explicit_session_needed(self):
        result = scan_code('const c = new AudioContext(); c.decodeAudioData(b); c.createBufferSource(); c.suspend()')
        self.assertIn('Web Audio', result['backend'])
        self.assertEqual(result['review'], [])

    def test_context_or_decoder_alone_needs_review(self):
        for code in ('new AudioContext()', 'ctx.decodeAudioData(bytes)'):
            result = scan_code(code)
            self.assertTrue(any('未定位 Web Audio API' in n for n in result['review']))

    def test_media_playback_requires_review_even_with_web_audio(self):
        for prefix in ('', 'ctx.createBufferSource();'):
            result = scan_code(prefix + 'const audio = new Audio(); audio.pause()')
            self.assertTrue(any('不符合统一使用 Web Audio API' in n for n in result['review']))

    def test_mixed_fallback(self):
        for expr in ('new Audio()', 'new window.Audio;', "document.createElement('audio')", 'new Howl({html5:!0})'):
            with self.subTest(expr=expr):
                result = scan_code('ctx.createBufferSource();\n' + expr)
                self.assertIn('混合', result['backend'])
                self.assertEqual(result['signals']['html_audio'], ['game.js:2'])
                self.assertTrue(result['review'])

    def test_media_element_in_context(self):
        result = scan_code('new AudioContext().createMediaElementSource(player)')
        self.assertIn('HTML Audio', result['backend'])
        self.assertTrue(any('F01' in n for n in result['review']))

    def test_comments_and_strings(self):
        text = """// new Audio()
        /* new AudioContext()
           new Audio() */
        let hint = "new Audio()"; const eg = 'x.createBufferSource()';"""
        self.assertFalse(scan_code(text)['signals'])

    def test_inline(self):
        page = """<!-- <audio> --><script>let msg = "<audio>"</script>
<audio src="music.mp3"/>
<script>
navigator.audioSession.type = "playback"
</script>"""
        result = scan_code(page, 'index.html')
        self.assertEqual(result['signals']['html_audio'], ['index.html:2'])
        self.assertEqual(result['signals']['playback_session'], ['index.html:4'])
        self.assertTrue(any('playback' in n for n in result['review']))
        self.assertFalse(scan_code("navigator.audioSession.type='ambient'")['review'])

    def test_ogg(self):
        scan = AudioScan()
        scan.add('a.mp3', b'OggS' + bytes(24) + b'\x01vorbis')
        scan.add('b.ogg', b'OggS' + bytes(24) + b'OpusHead')
        scan.add('c.OGG', b'')
        self.assertEqual(scan.result()['formats'], {'Ogg/Vorbis': 1, 'Ogg/Opus': 1, 'OGG': 1})
        self.assertTrue(any('Ogg' in n for n in scan.result()['review']))

    def test_pause_and_loop(self):
        for expr in ('if (sound.loop) { sound.play() }', 's.loop&&s.play()'):
            self.assertIn('loop_resume', scan_code(expr)['signals'])
        self.assertNotIn('loop_resume', scan_code('if (s.loop && !paused) s.play()')['signals'])
        self.assertTrue(any('F16' in n for n in scan_code('ctx.createBufferSource()')['review']))

    def test_android_music_hints(self):
        src = 'let ctx = new AudioContext();\nlet bgm = ctx.createBufferSource(); ctx.suspend();'
        result = scan_code(src + '// bgm.loop=true; ctx.resume();')
        self.assertEqual(result['signals']['music'], ['game.js:2'])
        self.assertTrue(any('首次允许' in msg for msg in result['review']))
        self.assertTrue(any('跨循环' in msg for msg in result['review']))
        for cue in ('bgm.loop=true;', 'bgm.onended=playMusic;', 'bgm.addEventListener("ended", next);'):
            result = scan_code(src + cue + 'ctx.resume();')
            self.assertEqual(result['review'], [])
        self.assertFalse(scan_code('/* playMusic() */ const title="bgm";')['signals'])

    def test_source_filter(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for folder in ('tmp', 'tests', 'node_modules', 'dist', 'FB-Prebuild'):
                (root / folder).mkdir()
                (root / folder / 'old.js').write_text('new Audio()')
            (root / 'main.ts').write_text('ctx.createBufferSource(); ctx.suspend()')
            result = inspect_source(root)
            self.assertEqual(result['scanned'], 1)
            self.assertFalse(result['review'])

    def test_scan_limit(self):
        scan = AudioScan()
        scan.remaining = 2
        scan.add('a.js', b'aaa')
        self.assertEqual(scan.result()['skipped'], 1)
        self.assertTrue(scan.result()['review'])

    def test_zip_and_report(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'Game.zip'
            with zipfile.ZipFile(target, 'w') as archive:
                archive.writestr('index.html', '<script src="https://connect.facebook.net/en_US/fbinstant.8.0.js"></script>')
                archive.writestr('fbapp-config.json', '{"instant_games":{"navigation_menu_version":"NAV_BAR"}}')
                archive.writestr('main.js', 'ctx.createBufferSource();ctx.suspend()')
            self.assertEqual(inspect_bundle(target)['status'], '静态检查未见异常')
            with zipfile.ZipFile(target, 'a') as archive:
                archive.writestr('asset.bin', b'OggS' + bytes(24) + b'OpusHead')
            result = inspect_bundle(target)
            self.assertEqual(result['status'], '需复核')
            self.assertEqual(result['review'], result['audio']['review'])
            meta = {'ZIP SHA-256': hashlib.sha256(target.read_bytes()).hexdigest(), '首包结论': HOLD}
            self.assertIn('Ogg/Opus', verify_zip(meta, target))
            self.assertIn('统一使用 Web Audio API', verify_zip(meta, target))
            target.write_bytes(b'broken')
            self.assertEqual(inspect_bundle(target)['status'], '校验失败')
            with self.assertRaises(ValueError):
                verify_zip(meta, target)


if __name__ == '__main__':
    unittest.main()
