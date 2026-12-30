"""Compatibility entry for scripts.prebuild.sync_prebuild."""
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.prebuild import sync_prebuild as implementation

if __name__ == "__main__":
    sys.exit(implementation.main())
sys.modules[__name__] = implementation
