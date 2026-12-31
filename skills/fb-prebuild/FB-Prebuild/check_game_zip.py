"""Read-only checks for a local Facebook Instant Games upload candidate (Python 3.9+)."""
import argparse
import hashlib
import json
from html.parser import HTMLParser
from pathlib import Path
import re
import stat
import sys
from urllib.parse import unquote, urljoin, urlsplit
import zipfile
import zlib


if __package__:
    from .check_game_audio import AudioScan
else:
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from check_game_audio import AudioScan


class EntryPage(HTMLParser):
    """Collect static references only. Never execute game code or fetch URLs."""

    def __init__(self):
        super().__init__()
        self.base = None
        self.scripts = []
        self.refs = []
        self.titles = []
        self.in_title = False
        self.foreign_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in ('svg', 'math', 'template'):
            self.foreign_depth += 1
        if self.foreign_depth:
            return
        if tag == 'title':
            self.in_title = True
            self.titles.append('')
        attr = dict(attrs)
        if tag == 'base' and self.base is None:
            self.base = attr.get('href')
        if tag == 'script' and attr.get('src'):
            self.scripts.append(attr['src'])
            self.refs.append(attr['src'])
        if tag == 'link' and 'stylesheet' in (attr.get('rel') or '').lower().split():
            if attr.get('href'):
                self.refs.append(attr['href'])

    def handle_endtag(self, tag):
        if tag in ('svg', 'math', 'template') and self.foreign_depth:
            self.foreign_depth -= 1
        if tag == 'title' and not self.foreign_depth:
            self.in_title = False

    def handle_data(self, data):
        if self.in_title and not self.foreign_depth:
            self.titles[-1] += data


def digest(stream, scan=None, name=None):
    result = hashlib.sha256()
    limit = scan.limit(name) if scan is not None else 0
    sample = bytearray()
    for chunk in iter(lambda: stream.read(1024 * 1024), b''):
        result.update(chunk)
        if len(sample) < limit:
            sample.extend(chunk[:limit - len(sample)])
    if scan is not None:
        scan.add(name, sample)
    return result.hexdigest()


def check_name(value, field, expected, errors, review):
    if re.search('[!！]', value):
        errors.append(f'F17 团队要求：{field}含感叹号')
    if expected is not None and value != expected:
        review.append(f'F18 {field}与指定游戏名不完全相同，核对原文及命名规则')


def validate_entry(html, names, review, errors, game_name, titles):
    page = EntryPage()
    page.feed(html)
    page.close()
    titles.extend(page.titles)
    for title in page.titles:
        check_name(title, 'index.html 标题', game_name, errors, review)
    base = urljoin('https://candidate.invalid/index.html', page.base or '')
    scripts = [urlsplit(urljoin(base, src.strip())) for src in page.scripts]
    if not any(u.scheme == 'https' and u.hostname == 'connect.facebook.net'
               and re.fullmatch(r'/(?:[^/]+/)?fbinstant(?:\.[0-9]+)*\.js', u.path)
               for u in scripts):
        review.append('未识别官方 Instant Games SDK 脚本标签，核实最终入口及加载方式')
    for ref in page.refs:
        target = urlsplit(urljoin(base, ref.strip()))
        if target.hostname == 'candidate.invalid':
            name = unquote(target.path).lstrip('/')
            if name not in names:
                review.append('入口引用在包内未找到，检查文件名大小写、路径和部署方式：' + name)


def invalid_number(value):
    raise ValueError('non-JSON number')


def validate_config(raw, errors, review):
    try:
        obj = json.loads(raw.decode('utf-8-sig'), parse_constant=invalid_number)
    except (ValueError, RecursionError):
        errors.append('fbapp-config.json 不是有效的 UTF-8 JSON')
        return
    game = obj.get('instant_games') if isinstance(obj, dict) else None
    if not isinstance(game, dict):
        errors.append('配置缺少 instant_games 对象')
        return
    if game.get('navigation_menu_version') not in ('NAV_BAR', 'NAV_FLOATING'):
        errors.append('检查 instant_games.navigation_menu_version，须为 NAV_BAR 或 NAV_FLOATING')
    for field, values in [('orientation', ('LANDSCAPE', 'PORTRAIT')),
                          ('override_web_orientation', ('LANDSCAPE', 'PORTRAIT')),
                          ('platform_version', ('RICH_GAMEPLAY',))]:
        if field in game and game[field] not in values:
            review.append('请按对应平台版本核对 instant_games.' + field)


def compare_dir(root, packed, errors):
    if not root.is_dir() or root.is_symlink():
        errors.append('无法读取独立的已测发布目录')
        return
    remaining = set(packed)
    for file in sorted(root.rglob('*')):
        name = file.relative_to(root).as_posix()
        if file.is_symlink():
            errors.append('已测目录含符号链接，请使用实际产物：' + name)
        elif file.is_file():
            if name not in packed:
                errors.append('ZIP 缺少已测文件：' + name)
                continue
            remaining.remove(name)
            with file.open('rb') as stream:
                if packed[name] != digest(stream):
                    errors.append('与已测文件内容不一致：' + name)
    errors.extend('ZIP 多出未测文件：' + name for name in sorted(remaining))


def inspect_bundle(path, tested_dir=None, game_name=None):
    errors, review = [], []
    result = dict(file=path.name, bytes=None, sha256=None, files=0, compared=False,
                  errors=errors, review=review, titles=[])
    packed = {}
    audio = AudioScan()
    check_name(path.stem, 'ZIP 文件名', game_name, errors, review)
    if game_name is not None:
        check_name(game_name, '指定游戏名', None, errors, review)
    try:
        with path.open('rb') as source:
            result['sha256'] = digest(source)
            result['bytes'] = source.tell()
            with zipfile.ZipFile(source) as archive:
                seen = set()
                for item in archive.infolist():
                    name = item.filename
                    if name in seen:
                        errors.append('ZIP 重复路径：' + name)
                    seen.add(name)
                    if (item.orig_filename != name or '\\' in name or
                            re.match(r'^[A-Za-z]:', name) or
                            any(part in ('', '.', '..') for part in name.removesuffix('/').split('/'))
                            or stat.S_ISLNK(item.external_attr >> 16) or item.flag_bits & 1):
                        errors.append('包内路径、链接或加密条目无法核验：' + name)
                        continue
                    if item.is_dir():
                        continue
                    if (re.search(r'_\d{4}-\d{2}-\d{2}_第\d{2,}轮\.(?:html|md)$', name, re.I)
                            or any(p in ('.git', '__MACOSX', '.DS_Store', 'PrebuildChecklist.md',
                                 'PrebuildReport.md', 'PrebuildReport.template.md',
                                 'FB-Prebuild', 'FB-Prebuild-Reports', 'PrebuildRecord.md',
                                 'PrebuildTiming.json', 'QARegression.md', 'PrebuildReport.html', 'prebuild_report.html',
                                 'name_audit.py', 'name-review.md', 'name-result.md',
                                 'build_prebuild_report.py', 'prebuild_recheck.py', 'check_game_audio.py', 'test_game_audio.py', 'check_game_zip.py') for p in name.split('/'))):
                        review.append('检查是否混入非发布文件：' + name)
                    with archive.open(item) as stream:
                        packed[name] = digest(stream, audio, name)  # read to EOF to verify CRC
                result['files'] = len(packed)
                for key in ('index.html', 'fbapp-config.json'):
                    if key not in packed:
                        errors.append('ZIP 根目录缺少 ' + key)
                    elif archive.getinfo(key).file_size > 16 * 1024 * 1024:
                        review.append('超出本工具的解析上限，需人工核验：' + key)
                    elif key == 'fbapp-config.json':
                        validate_config(archive.read(key), errors, review)
                    else:
                        html = archive.read(key).decode('utf-8-sig')
                        if html.strip():
                            validate_entry(html, packed, review, errors, game_name, result['titles'])
                        else:
                            errors.append('index.html 为空')
            source.seek(0)
            if digest(source) != result['sha256']:
                errors.append('ZIP 在校验过程中变化，请等待构建完成后重新核验')
        if tested_dir is not None and not errors:
            compare_dir(tested_dir, packed, errors)
            result['compared'] = not errors
    except (OSError, ValueError, zipfile.BadZipFile, RuntimeError, EOFError, zlib.error) as exc:
        errors.append('读取或校验中断，请检查文件、路径及压缩格式：' + type(exc).__name__)
    result['audio'] = audio.result()
    review.extend(result['audio']['review'])
    result['status'] = '校验失败' if errors else '需复核' if review else '静态检查未见异常'
    return result


def main():
    parser = argparse.ArgumentParser(description='只读检查本地游戏 ZIP，不执行游戏或上传。')
    parser.add_argument('zip', type=Path)
    parser.add_argument('--tested-dir', type=Path, help='已经测试的完整发布文件目录，不是源码目录')
    parser.add_argument('--game-name', help='已确认的游戏名称，逐字对照 ZIP 主文件名和静态 HTML 标题')
    args = parser.parse_args()
    result = inspect_bundle(args.zip, args.tested_dir, args.game_name)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result['errors'] else 2 if result['review'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
