"""Compatibility entry. Implementation lives in skills/fb-prebuild/FB-Prebuild/."""
from importlib import import_module
from pathlib import Path
import sys

if not __package__:
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

tool = import_module('skills.fb-prebuild.FB-Prebuild.build_prebuild_report')
if __name__ == '__main__':
    sys.exit(tool.main())
sys.modules[__name__] = tool
