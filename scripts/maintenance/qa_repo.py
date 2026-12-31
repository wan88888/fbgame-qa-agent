"""Offline QA repository checks. Never start a game, apply sync or publish a kit."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from time import monotonic
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile, BadZipFile

from scripts.paths import ROOT, RECORDS as RECORD_FILES, TEMPLATES
from scripts.prebuild import build_prebuild_kit as kit

PY = [sys.executable, '-B']
RECORDS = {Path(name).stem for name in RECORD_FILES}
REQUIRED = (
    *(f'scripts/{group}/__init__.py' for group in
      ('testing', 'scheduling', 'reporting', 'memory', 'prebuild', 'maintenance')),
    'scripts/__init__.py', 'scripts/testing/cases.py', 'scripts/reporting/evidence.py',
    'tests/fixtures/lease_fixture.mjs', 'templates/ReviewChecklist.md', 'templates/TestCases.md',
    'references/FacebookReviewGuidelines.md',
    'scripts/paths.py', 'scripts/testing/records.py', 'scripts/testing/registration.py',
    'scripts/testing/preflight.py', 'scripts/testing/review_run.py', 'scripts/maintenance/qa_repo.py',
    'scripts/maintenance/check_team_checks.py', 'scripts/reporting/build_repair_pack.py',
    'scripts/scheduling/plans.py', 'tests/testing/test_plans.py',
    'scripts/reporting/dashboard.py', 'templates/reports/dashboard.html',
    'scripts/review_quality.py', 'scripts/Quality.md', 'scripts/prebuild/quality_reports.py',
    'scripts/reporting/quality_review.py', 'scripts/reporting/review_quality.py',
    'templates/reports/quality.html', 'tests/reporting/test_quality.py', 'tests/test_quality.mjs',
    'tests/reporting/test_dashboard.py', 'tests/test_dashboard.mjs',
    'scripts/reporting/build_test_overview.py', 'scripts/reporting/review_feedback.py',
    'scripts/reporting/review_retro.py', 'scripts/reporting/review_evaluation.py',
    'scripts/memory/review_memory.py', 'scripts/memory/review_strategy.py',
    'scripts/prebuild/build_prebuild_kit.py', 'scripts/prebuild/build_prebuild_weekly.py',
    'scripts/prebuild/sync_prebuild.py', 'scripts/qa_repo.py', 'tests/__init__.py',
    *(f'tests/{group}/__init__.py' for group in ('testing', 'reporting', 'prebuild', 'maintenance')),
    'references/checklists/StageAcceptance.md', 'references/checklists/BlindTestQA.template.md',
    'references/policies/FacebookReviewGuidelines.md', 'references/rejection/RejectionCases.md',
    'AGENTS.md', 'README.md', 'CHANGELOG.md', '.gitignore', 'docs/testing/README.md',
    'docs/prebuild/README.md', 'docs/maintenance/README.md', 'prompts/ReviewPrompt.md',
    'prompts/GameTestSession.md', 'prompts/ValidationSummarySession.md',
    'references/GameTestingChecklist.md', 'references/experience_index.json',
    'scripts/review_run.py', 'scripts/build_repair_pack.py', 'templates/reports/repair_pack.html',
    'scripts/build_test_overview.py', 'templates/reports/test_overview.html', 'scripts/tab_leases.mjs',
    'scripts/build_prebuild_weekly.py', 'templates/reports/prebuild_weekly.html', 'scripts/sync_prebuild.py',
    'scripts/prebuild/prebuild_baseline.json', 'scripts/PrebuildStandalone.md',
    'scripts/testing/review_tasks.py', 'scripts/testing/review_state.py', 'scripts/scheduling/review_schedule.py',
    'scripts/review_retro.py', 'scripts/review_evaluation.py', 'scripts/review_strategy.py',
    'scripts/review_feedback.py', 'scripts/check_team_checks.py', 'scripts/review_memory.py',
    'scripts/build_prebuild_report.py', 'scripts/check_game_zip.py', 'scripts/prebuild_recheck.py',
    'scripts/check_game_audio.py', 'scripts/check_refs.py', 'scripts/build_prebuild_kit.py',
    'tests/test_tabs.mjs', 'tests/test_leases.mjs', 'tests/prebuild/test_prebuild_sync.py',
    *(f'{kit.SKILL}/{name}' for name in (*kit.SHARED, 'SKILL.md', 'agents/openai.yaml')),
)
PASS, WARN, FAIL = '通过', '提醒', '失败'


def layout(root):
    bad = []
    for rel in REQUIRED:
        path = root / rel
        if path.resolve() != path or not path.is_file() or not path.stat().st_size:
            bad.append(rel)
    templates = {p.stem for p in (root / TEMPLATES.relative_to(ROOT)).glob('*.md') if p.is_file() and not p.is_symlink() and p.stat().st_size}
    if templates != RECORDS:
        bad.append('templates/testing/ 七份测试记录')
    if bad:
        raise ValueError('检查缺失、空文件或链接 ' + '、'.join(bad))
    return '核心入口、七份模板及 Skill 完整'


def versions(root):
    prompt = (root / 'prompts/ReviewPrompt.md').read_bytes()
    version = re.search(r'Prompt 版本 (V[\w.-]+)', prompt.decode())
    if not version:
        raise ValueError('缺少 Prompt 版本')
    archive = root / 'prompts/archive'
    current = archive / f'ReviewPrompt.{version[1]}.md'
    first = archive / 'ReviewPrompt.V1.0.0.md'
    if ({p for p in archive.glob('*.md')} != {current, first} or not first.stat().st_size
            or current.read_bytes() != prompt
            or f"export const version = '{version[1]}'" not in (root / 'scripts/tab_leases.mjs').read_text('utf-8')):
        raise ValueError('请核对归档、主规范和 tab_leases.mjs 版本')
    return version[1] + ' 与快照、协调模块一致'


def markdown_lines(text):
    fence = ''
    for number, line in enumerate(text.splitlines(), 1):
        marker = re.match(r'^\s*(`{3,}|~{3,})', line)
        if marker:
            if not fence:
                fence = marker[1]
            elif marker[1].startswith(fence):
                fence = ''
        elif not fence:
            yield number, re.sub(r'`([^`]*)`', lambda m: m[1] if line.startswith('#') else '', line)


def anchors(text):
    ids = set()
    for _, line in markdown_lines(text):
        ids.update(re.findall(r'<a\s+(?:name|id)="([^"]+)"', line))
        header = re.match(r'^#{1,6}\s+(.+)', line)
        if header:
            title = re.sub(r'\[([^]]+)\]\([^)]+\)', r'\1', header[1])
            ids.add(re.sub(r'[^\w\s-]', '', title.strip().lower()).replace(' ', '-'))
    return ids


def links(root, paths):
    issues, cache, count = [], {}, 0
    for rel in paths:
        if not rel.endswith('.md') or rel.startswith(('prompts/archive/', 'validation/')):
            continue
        src = root / rel
        if not src.is_file() or src.resolve() != src:
            continue
        for n, line in markdown_lines(src.read_text('utf-8')):
            refs = re.findall(r'\[[^\]]*\]\(([^)]+)\)', line)
            definition = re.match(r'^\s*\[[^\]]+\]:\s*(\S+)', line)
            if definition:
                refs.append(definition[1])
            for ref in refs:
                uri = urlsplit(ref.strip('<>').split(' "', 1)[0])
                if uri.scheme or uri.netloc:
                    continue
                count += 1
                target = (src.parent / unquote(uri.path)).resolve() if uri.path else src
                if not target.is_relative_to(root) or not target.exists():
                    issues.append(f'{rel}:{n} 目标不存在或越界')
                elif uri.fragment and target.suffix == '.md':
                    if target not in cache:
                        cache[target] = anchors(target.read_text('utf-8'))
                    if unquote(uri.fragment).lower() not in cache[target]:
                        issues.append(f'{rel}:{n} 章节不存在')
    if issues:
        raise ValueError(f'{len(issues)} 处异常 · ' + '、'.join(issues[:12]))
    return f'已核对 {count} 个仓库内路径和章节引用'


def git(*args):
    return subprocess.check_output(['git', '--no-optional-locks', *args], cwd=ROOT,
                                   stderr=subprocess.DEVNULL, timeout=20).decode('utf-8', 'replace')


def files():
    return sorted(set(git('ls-files', '-coz', '--exclude-standard').split('\0')) - {''})


def sensitive(name):
    p = Path(name.lower())
    return (p.suffix in {'.pem', '.key', '.p12', '.pfx', '.jks', '.keystore', '.mobileprovision', '.sqlite3'}
            or p.name in {'.env', 'id_rsa', 'id_ed25519', 'credentials.json', 'cookies.txt'}
            or (p.name.startswith('.env.') and p.name not in {'.env.sample', '.env.example'})
            or 'fb-prebuild-reports' in p.parts
            or ('validation' == p.parts[0] and name != 'validation/ValidationSummary.md'))


def git_state():
    status = git('status', '--porcelain=v1', '--no-renames', '-z', '--untracked-files=all').rstrip('\0')
    changes = len(status.split('\0')) if status else 0
    risks = [p for p in files() if sensitive(p)]
    if risks:
        raise ValueError(f'{len(risks)} 个有泄露风险的路径，检查跟踪和忽略规则 · ' + '、'.join(risks[:5]))
    return f"{git('rev-parse', '--short', 'HEAD').strip()} · 工作区变更 {changes} 项 · 未发现高风险文件名"


def verify_zip(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError('请核对分发包路径')
    with ZipFile(path) as z:
        if sorted(z.namelist()) != sorted('FB-Prebuild/' + name for name in kit.FILES):
            raise ValueError('分发包目录或文件集合有变动')
        for name in kit.FILES:
            data = kit.file_bytes(name)
            member = 'FB-Prebuild/' + name
            if z.getinfo(member).file_size != len(data) or z.read(member) != data:
                raise ValueError(f'{name} 与源码不一致，请核对过期分发包')
    return f'{len(kit.FILES)} 个文件完整且与当前源码一致'


def release():
    path = kit.OUTPUT_DIR / kit.KIT_NAME
    if path.resolve() != path:
        raise ValueError('分发目录或 ZIP 指向符号链接')
    if not path.exists():
        if any(kit.is_kit(p) for p in kit.OUTPUT_DIR.rglob('*.zip')):
            return WARN, '仅发现其他版本的分发包，请核对是否过期'
        return '使用仓库源码，无需本地分发包'
    summary = verify_zip(path)
    if any(p != path and kit.is_kit(p) for p in kit.OUTPUT_DIR.rglob('*.zip')):
        return WARN, '存在额外版本或重复分发包，请核对后再分发'
    return summary


def temp_package():
    with tempfile.TemporaryDirectory() as folder:
        return verify_zip(kit.package(Path(folder) / kit.KIT_NAME))


def command(args, cwd=ROOT, suite='', timeout=120):
    done = subprocess.run(args, cwd=cwd, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, timeout=timeout)
    output = done.stdout.strip()
    if done.returncode:
        raise ValueError(output[-1100:] or f'退出码 {done.returncode}')
    if suite:
        match = re.search(r'Ran (\d+) tests?' if suite == 'python' else r'(?:#|ℹ) tests (\d+)', output)
        if not match or int(match[1]) == 0:
            raise ValueError('未检测到有效测试结果')
        skipped = sum(int(n) for n in re.findall(r'(?:skipped[= ]|todo )(\d+)', output))
        if skipped:
            return WARN, f'{match[1]} 项中有 {skipped} 项未执行'
        return match[1] + ' 项通过'
    return output


def sync_status():
    if not (ROOT.parent / 'game-producer-agent').is_dir():
        return WARN, '缺少同级研发仓库，无法核对本地同步状态'
    output = command(PY + ['scripts/sync_prebuild.py', 'status'])
    if '两端共享文件和基线一致' not in output:
        return WARN, output
    return output.splitlines()[0]


def node_suite():
    tests = sorted(str(p) for p in ROOT.glob('tests/test_*.mjs'))
    if not tests:
        raise ValueError('未找到 Node 测试')
    return command(['node', '--test', '--test-reporter=tap', *tests], suite='node')


def checks(full):
    yield '目录与文件', lambda: layout(ROOT)
    yield '文档链接', lambda: links(ROOT, files())
    yield '版本与快照', lambda: versions(ROOT)
    yield '必检项保护', lambda: command(PY + ['scripts/check_team_checks.py'])
    yield '经验索引', lambda: command(PY + ['scripts/review_memory.py', 'check'])
    yield 'Git 状态', git_state
    yield '本地同步', sync_status
    yield '现有自检包', release
    if full:
        yield '测试环境', lambda: command(PY + ['scripts/review_run.py', 'doctor'])
        yield '隔离打包', temp_package
        yield 'Python 全量', lambda: command(PY + ['-m', 'unittest', 'discover', '-s', 'tests',
                                                '-p', 'test_*.py'], suite='python', timeout=900)
        yield 'Node 全量', node_suite
        yield '音频专项', lambda: command(PY + ['-m', 'unittest', 'test_game_audio'],
                                       ROOT / kit.SKILL / 'FB-Prebuild', 'python')


def run(items):
    rows = []
    for label, check in items:
        start = monotonic()
        try:
            result = check()
            status, note = result if isinstance(result, tuple) else (PASS, result)
        except (OSError, ValueError, RuntimeError, BadZipFile, subprocess.SubprocessError) as exc:
            status, note = FAIL, str(exc)
        rows.append((label, status, monotonic() - start, note))
        print(f'[{status}] {label} · {rows[-1][2]:.2f}s · {note}', flush=True)
    return rows


def report(rows, started, summary):
    folder = ROOT / 'validation/maintenance'
    if folder.resolve() != folder:
        raise ValueError('维护输出目录不能经过符号链接')
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / started.strftime('Regression-%Y%m%d-%H%M%S-%f.md')
    with path.open('x', encoding='utf-8') as out:
        print('# QA 仓库完整回归验证\n', started.isoformat(timespec='seconds'), '\n\n**'+summary+'**\n', file=out)
        print('| 检查 | 结果 | 用时 | 说明 |\n|---|---|---:|---|', file=out)
        for label, status, seconds, detail in rows:
            note = detail.replace('|', r'\|').replace('\n', ' · ') if status != FAIL else '详见本次终端输出'
            print(f'| {label} | {status} | {seconds:.2f} s | {note} |', file=out)
        print('\n各组独立列示，音频与打包用例存在交叉。未连接真实游戏、广告或支付。', file=out)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['health', 'regression'])
    full = parser.parse_args().mode == 'regression'
    started = datetime.now().astimezone()
    rows = run(checks(full))
    counts = Counter(row[1] for row in rows)
    summary = f"通过 {counts[PASS]} 组 · 提醒 {counts[WARN]} 组 · 失败 {counts[FAIL]} 组 · 合计 {sum(row[2] for row in rows):.2f} s"
    print(summary)
    if full:
        print(report(rows, started, summary))
    return 1 if counts[FAIL] else 0


if __name__ == '__main__':
    sys.exit(main())
