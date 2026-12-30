"""Compatibility entry. Implementation lives in skills/fb-prebuild/."""
from importlib import import_module
from pathlib import Path
import sys

if not __package__:
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

if __name__ == '__main__':
    from runpy import run_module
    run_module('skills.fb-prebuild.check_refs', run_name='__main__')
else:
    sys.modules[__name__] = import_module('skills.fb-prebuild.check_refs')
