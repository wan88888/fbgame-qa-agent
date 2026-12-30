"""Compare or copy shared FB-Prebuild sources between two local working trees."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from tempfile import NamedTemporaryFile

if __package__:
    from .build_prebuild_kit import FILES, ROOT
else:
    from build_prebuild_kit import FILES, ROOT

DEV = ROOT.parent / 'game-producer-agent'
SKILL = 'skills/fb-prebuild'
BASE = 'scripts/prebuild_baseline.json'
OUTER = {'regression.md', 'check_refs.py'}
SHARED = {name if name in OUTER else 'FB-Prebuild/' + name: path for name, path in FILES.items()}
SHARED['FB-Prebuild/test_game_audio.py'] = 'templates/prebuild/test_game_audio.py'
DEV_ONLY = {'SKILL.md', 'agents/openai.yaml'}
FROM_DEV, TO_DEV = 'from-dev', 'to-dev'
LABEL = {FROM_DEV: '研发 → QA', TO_DEV: 'QA → 研发', 'same': '双方同改且相同', 'conflict': '双方改动冲突'}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    if path.resolve() != path or not path.is_file():
        raise ValueError(f'缺失、非普通文件或符号链接，停止同步 {path}')
    return path.read_bytes()


def snapshot(qa, dev):
    folder = dev / SKILL
    if folder.resolve() != folder or not folder.is_dir():
        raise ValueError(f'请核对研发仓库目录 {folder}')
    pairs = {}
    for key, local in SHARED.items():
        paths = qa / local, folder / key
        for path, root in zip(paths, (qa, folder)):
            if '..' in path.parts or root not in path.parents:
                raise ValueError(f'越界路径 {path}')
        pairs[key] = {p: read(p) for p in paths}
    unknown = sorted(str(p.relative_to(folder)) for p in folder.rglob('*')
                     if (p.is_symlink() or p.is_file()) and p.name != '.DS_Store'
                     and '__pycache__' not in p.parts
                     and str(p.relative_to(folder)) not in DEV_ONLY | SHARED.keys())
    if unknown:
        raise ValueError('发现未映射文件，需先核对用途和依赖 ' + '、'.join(unknown))
    return pairs


def encode(base):
    return (json.dumps(base, indent=2, sort_keys=True) + '\n').encode()


def replace(path, old, data):
    """Write only over the exact file that we inspected."""
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        staged = Path(tmp.name)
    try:
        staged.write_bytes(data)
        staged.chmod(stat.S_IMODE(path.stat().st_mode))
        if read(path) != old:
            raise ValueError(f'预检后文件已被修改 {path}')
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def apply_changes(changes, expected, qa, dev, baseline, before, after):
    done = []
    try:
        for path, (old, new) in changes.items():
            replace(path, old, new)
            done.append(path)
        if snapshot(qa, dev) != expected:
            raise ValueError('写入后复核不一致')
        replace(baseline, before, after)
    except (OSError, ValueError) as error:
        failed = []
        for path in reversed(done):
            old, new = changes[path]
            try:
                replace(path, new, old)
            except (OSError, ValueError):
                failed.append(str(path))
        if failed:
            raise ValueError('未覆盖并发修改，请复核 ' + '、'.join(failed)) from error
        raise


def sync(qa, dev, mode='status', apply=False):
    if mode not in (FROM_DEV, TO_DEV, 'status') or (apply and mode == 'status'):
        raise ValueError('写入须明确指定 from-dev 或 to-dev')
    baseline = qa / BASE
    before = read(baseline)
    base = json.loads(before)
    if (not isinstance(base, dict) or base.keys() != SHARED.keys() or
            not all(re.fullmatch('[0-9a-f]{64}', str(v)) for v in base.values())):
        raise ValueError('基线与文件映射不一致，请复核，禁止自动重置')
    pairs = snapshot(qa, dev)
    changes = {}
    conflicts = updates = pending = 0
    for key, files in pairs.items():
        local, remote = files
        a, b = digest(files[local]), digest(files[remote])
        if a == b == base[key]:
            continue
        if a == b:
            kind = 'same'
        elif a == base[key]:
            kind = FROM_DEV
        elif b == base[key]:
            kind = TO_DEV
        else:
            kind = 'conflict'
        print(f'{LABEL[kind]}  {key}  ↔  {SHARED[key]}')
        if kind == 'conflict':
            conflicts += 1
        elif kind == mode or kind == 'same':
            updates += 1
            src, dst = (remote, local) if kind == FROM_DEV else (local, remote)
            if kind != 'same':
                changes[dst] = (files[dst], files[src])
                files[dst] = files[src]
            base[key] = digest(files[src])
        else:
            pending += 1
    print(f'共享 {len(pairs)} 项，拟复制 {len(changes)} 项，拟更新基线 {updates} 项，'
          f'其他待同步 {pending} 项，冲突 {conflicts} 项')
    if conflicts:
        raise ValueError('整批停止，请逐项核对冲突，未写入')
    if not apply or not updates:
        print('未写入。' if updates or pending else '两端共享文件和基线一致。')
        return
    apply_changes(changes, pairs, qa, dev, baseline, before, encode(base))
    print('已核对本地写入。未暂存、提交或推送。')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['status', FROM_DEV, TO_DEV], nargs='?', default='status')
    parser.add_argument('--apply', action='store_true', help='按指定方向复制，默认仅预览')
    args = parser.parse_args()
    try:
        if DEV.is_symlink() or not (DEV / '.git').exists():
            raise ValueError(f'请核对同级研发仓库 {DEV}')
        origin = subprocess.check_output(['git', '-C', str(DEV), 'remote', 'get-url', 'origin'], text=True).strip()
        if not re.fullmatch(r'(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)'
                            r'Atlasv-gz-webgame/game-producer-agent(?:\.git)?/?', origin, re.I):
            raise ValueError('研发仓库 origin 与预期不符')
        sync(ROOT, DEV, args.mode, args.apply)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f'同步检查失败　{exc}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
