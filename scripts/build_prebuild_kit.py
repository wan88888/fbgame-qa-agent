"""Compatibility entry for scripts.prebuild.build_prebuild_kit."""
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.prebuild import build_prebuild_kit as implementation

if __name__ == "__main__":
    sys.exit(implementation.main())
sys.modules[__name__] = implementation
