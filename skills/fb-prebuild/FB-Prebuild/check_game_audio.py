"""Read-only audio evidence for FB-Prebuild. No imports from the scanned game."""
import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import re
import stat

CODE = {'.js', '.mjs', '.cjs', '.ts', '.jsx', '.tsx', '.html', '.htm', '.vue'}
AUDIO = {'.ogg', '.oga', '.opus', '.mp3', '.m4a', '.aac', '.wav', '.flac', '.webm'}
EXCLUDE = {'.git', 'FB-Prebuild', 'FB-Prebuild-Reports', 'node_modules', 'tests',
           'tmp', 'temp', 'test', 'test-results', 'coverage', 'dist', 'dist-facebook', 'dist-release',
           'build', 'output', 'outputs', '__pycache__', '.venv'}
FILE_LIMIT = 8 * 1024 * 1024
TOTAL_LIMIT = 64 * 1024 * 1024
# Ignore comments and sample code in strings, keeping the few literal arguments
# that identify audio APIs. This is a heuristic, not a JS parser.
LITERALS = re.compile(r"""//[^\r\n]*|/\*[\s\S]*?\*/|"[^"\\\r\n]*(?:\\.[^"\\\r\n]*)*"|'[^'\\\r\n]*(?:\\.[^'\\\r\n]*)*'|`[^`\\]*(?:\\[\s\S][^`\\]*)*`""")
RULES = {
    'html_audio': r"""\bnew\s+(?:(?:window|globalThis|self)\s*\.\s*)?Audio\b(?=\s*(?:\(|[;,)}]|$))|\bcreateElement\s*\(\s*["'`]audio["'`]|\bhtml5\s*:\s*(?:true|!0)\b""",
    'media_source': r'\b(?:createMediaElementSource|MediaElementAudioSourceNode)\s*\(',
    'context': r'\b(?:webkit)?AudioContext\b',
    'buffer_source': r'\b(?:createBufferSource|AudioBufferSourceNode|createOscillator|OscillatorNode)\s*\(',
    'decode': r'\bdecodeAudioData\s*\(',
    'playback_session': r"""\baudioSession\s*\.\s*type\s*=\s*["'`]playback["'`]""",
    'ambient_session': r"""\baudioSession\s*\.\s*type\s*=\s*["'`]ambient["'`]""",
    'session_resume': r'\b(?:platformresume|onResume|visibilitychange|pageshow)\b',
    'pause': r'\.(?:suspend|pause|stop)\s*\(',
    'music': r'(?i)\b(?:play|start|load|resume|init|set)?_?(?:bgm|background_?music|music)(?:_?(?:source|track|player|audio|buffer))?\b',
    'resume_call': r'\.resume\s*\(',
    'loop_enabled': r'(?:\.loop\s*=(?!=)|\bloop\s*:)\s*(?:true|!0)\b',
    'loop_boundary': r'\b(?:loopStart|loopEnd|onended)\b|["\x27`]ended["\x27`]',
    'loop_resume': r'\bif\s*\(\s*([\w$]+)\.loop\s*\)\s*\{?\s*\1\.play\s*\(|\b([\w$]+)\.loop\s*&&\s*\2\.play\s*\(',
}
PATTERNS = {key: re.compile(pattern) for key, pattern in RULES.items()}
HTML_AUDIO = re.compile(r'<audio(?=[\s/>])', re.I)
HTML_PART = re.compile(r'<!--.*?-->|<script\b[^>]*>(.*?)</script\s*>', re.I | re.S)


def mask(match):
    value = match.group()
    if value[1:-1] in ('audio', 'ambient', 'playback', 'platformresume', 'visibilitychange', 'pageshow', 'ended') and value[0] in "'\"`":
        return value
    return ' ' + '\n' * value.count('\n')


class AudioScan:
    """Bound code scans and retain only relative locations, never game source."""
    def __init__(self):
        self.formats = Counter()
        self.signals = defaultdict(list)
        self.scanned = self.skipped = 0
        self.remaining = TOTAL_LIMIT

    def limit(self, name):
        return min(self.remaining, FILE_LIMIT) + 1 if Path(name).suffix.lower() in CODE else 128

    def add(self, name, data):
        suffix = Path(name).suffix.lower()
        if data.startswith(b'OggS'):
            head = data[:128]
            codec = 'Vorbis' if b'\x01vorbis' in head else 'Opus' if b'OpusHead' in head else '未知编码'
            self.formats['Ogg/' + codec] += 1
            self.record('ogg', name)
        elif suffix in AUDIO:
            self.formats[suffix[1:].upper()] += 1
            if suffix in {'.ogg', '.oga', '.opus'}:
                self.record('ogg', name)
        elif suffix in CODE:
            if len(data) > min(FILE_LIMIT, self.remaining):
                self.skipped += 1
                return
            self.remaining -= len(data)
            self.scanned += 1
            text = data.decode('utf-8-sig', errors='replace')
            if suffix in {'.html', '.htm', '.vue'}:
                markup = HTML_PART.sub(lambda m: '\n' * m[0].count('\n'), text)
                tag = HTML_AUDIO.search(markup)
                if tag:
                    self.record('html_audio', name, markup.count('\n', 0, tag.start()) + 1)
                offset = last = 0
                for script in HTML_PART.finditer(text):
                    if script[1] and script[1].strip():
                        offset += text.count('\n', last, script.start(1))
                        last = script.start(1)
                        self.script(name, script[1], offset)
            else:
                self.script(name, text, 0)

    def script(self, name, text, offset):
        code = LITERALS.sub(mask, text)
        for key, pattern in PATTERNS.items():
            hit = pattern.search(code)
            if hit:
                self.record(key, name, offset + 1 + code.count('\n', 0, hit.start()))

    def record(self, key, name, line=None):
        if len(self.signals[key]) < 5:
            self.signals[key].append(name + (f':{line}' if line else ''))

    def result(self):
        s = self.signals
        media = 'html_audio' in s or 'media_source' in s
        web = 'buffer_source' in s
        backend = ('混合播放线索' if web else 'HTML Audio 线索') if media else (
            'Web Audio 音源线索' if web else '未定位播放源')
        notes = []
        if media:
            notes.append('F01/D12 检出 HTML Audio 线索。若游戏实际可用媒体元素播放音乐或音效，则不符合统一使用 Web Audio API 的要求')
        if 'playback_session' in s:
            notes.append('F01/T01 检出 playback 会话，核实是否绕过 iOS 系统静音')
        if 'ogg' in s:
            notes.append('F01/D12 检出 Ogg 或相关扩展名，若覆盖 iOS 18.4 之前版本，核对兼容音源及实际解码')
        if 'loop_resume' in s:
            notes.append('F11/F16/D12 检出按 loop 恢复播放，核实仍在暂停菜单时是否会提前恢复')
        if not (media or web) and (self.formats or 'context' in s or 'decode' in s):
            notes.append('D12 未定位 Web Audio API 音源，需核实引擎、分包或动态加载的实际播放方式')
        if (media or web) and 'pause' not in s:
            notes.append('F11/F16/D12 未匹配 pause、suspend 或 stop，请复核暂停与静音处理')
        if 'music' in s and (media or web or 'context' in s):
            if not ('loop_enabled' in s or 'loop_boundary' in s):
                notes.append('D12 音乐代码未匹配循环或接续线索，核实曲目是否应连续及跨循环听测')
            if 'context' in s and 'resume_call' not in s:
                notes.append('D12 未匹配 resume 调用，核实 Android 冷启动、首次允许的手势及恢复时声音')
        if self.skipped:
            notes.append('D12 代码扫描不完整，请复核超限或不可读文件')
        formats = '、'.join(f'{k} × {v}' for k, v in sorted(self.formats.items())) or '未识别独立音频'
        summary = f'F01 / D12 音频静态检查　游戏音乐和音效须统一使用 Web Audio API。{backend}。{formats}。已扫代码文件 {self.scanned} 个，跳过 {self.skipped} 个。'
        return dict(backend=backend, formats=dict(self.formats), signals=dict(s),
                    scanned=self.scanned, skipped=self.skipped, review=notes, summary=summary)


def inspect_source(root):
    scan = AudioScan()
    def unreadable(_):
        scan.skipped += 1
    for folder, dirs, files in os.walk(root, onerror=unreadable):
        dirs[:] = sorted(d for d in dirs if d not in EXCLUDE and not d.startswith('.'))
        for file in sorted(files):
            path = Path(folder) / file
            if path.suffix.lower() not in CODE | AUDIO or file.endswith('.d.ts'):
                continue
            try:
                if not stat.S_ISREG(path.lstat().st_mode):
                    continue
                with path.open('rb') as stream:
                    scan.add(path.relative_to(root).as_posix(), stream.read(scan.limit(file)))
            except OSError:
                scan.skipped += 1
    return scan.result()


def main():
    parser = argparse.ArgumentParser(description='只读扫描游戏源码音频线索，不运行游戏。')
    parser.add_argument('source', type=Path, help='游戏源码根目录')
    root = parser.parse_args().source
    if not root.is_dir() or root.is_symlink():
        parser.error('请指定真实的游戏源码目录')
    result = inspect_source(root)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if result['review'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
