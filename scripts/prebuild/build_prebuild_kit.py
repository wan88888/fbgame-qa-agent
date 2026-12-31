#!/usr/bin/env python3
"""Publish the verified FB-Prebuild kit and retire previous releases."""
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED

from scripts.paths import ROOT

OUTPUT_DIR = ROOT / 'validation/prebuild-pilot'
KIT_NAME = 'FB-Prebuild-V1.7.zip'
KIT_ZIP = re.compile(r'FB-Prebuild-V\d+(?:\.\d+)+(?P<suffix>[-_ (（].*)?\.zip', re.IGNORECASE)
SKILL = 'skills/fb-prebuild'
# Relative paths are identical in the two repositories. The portable ZIP is flat.
SHARED = (
    'FB-Prebuild/README.md', 'FB-Prebuild/AGENTS.md', 'FB-Prebuild/PrebuildChecklist.md',
    'FB-Prebuild/PrebuildReport.template.md', 'FB-Prebuild/build_prebuild_report.py',
    'FB-Prebuild/prebuild_recheck.py', 'FB-Prebuild/prebuild_report.html',
    'FB-Prebuild/check_game_audio.py', 'check_refs.py', 'regression.md',
    'FB-Prebuild/check_game_zip.py', 'FB-Prebuild/name_audit.py', 'FB-Prebuild/test_game_audio.py',
)
FILES = {Path(rel).name: f'{SKILL}/{rel}' for rel in SHARED if not Path(rel).name.startswith('test_')}


def file_bytes(name):
    """Keep the shared entry identical to the skill, append QA rules only for distribution."""
    data = (ROOT / FILES[name]).read_bytes()
    if name == 'AGENTS.md':
        data += b'\n' + (ROOT / 'scripts/PrebuildStandalone.md').read_bytes()
    return data


def package(path):
    """Build one ZIP without touching the previous copy until verification passes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    sources = {'FB-Prebuild/' + target: target for target in FILES}
    with TemporaryDirectory(dir=path.parent, prefix='.prebuild-') as stage:
        candidate = Path(stage) / 'candidate.zip'
        with ZipFile(candidate, 'w', ZIP_DEFLATED) as archive:
            for name, source in sources.items():
                archive.writestr(name, file_bytes(source))
        with ZipFile(candidate) as archive:
            if archive.testzip() or sorted(archive.namelist()) != sorted(sources):
                raise ValueError('压缩包完整性校验失败')
            for name, source in sources.items():
                if archive.read(name) != file_bytes(source):
                    raise ValueError(f'压缩包内容与源码不一致：{name}')
        candidate.replace(path)
    return path


def is_kit(path):
    match = KIT_ZIP.fullmatch(path.name)
    if not match or path.is_symlink() or not path.is_file():
        return False
    if not match['suffix']:
        return True
    # A version-prefixed report or game ZIP can also have a suffix.
    try:
        with ZipFile(path) as archive:
            names = {Path(name).name for name in archive.namelist()}
            return {'AGENTS.md', 'PrebuildChecklist.md'} <= names
    except BadZipFile:
        return False


def build_latest():
    """Restrict automatic cleanup to the project's release directory."""
    if OUTPUT_DIR.resolve() != OUTPUT_DIR:
        raise ValueError('自检工具包输出目录不能经过符号链接')
    latest = package(OUTPUT_DIR / KIT_NAME)
    for old in OUTPUT_DIR.rglob('*'):
        if old != latest and is_kit(old):
            old.unlink()
    return latest


def main():
    print(build_latest())


if __name__ == '__main__':
    main()
