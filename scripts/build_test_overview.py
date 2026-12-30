"""Compatibility entry for scripts.reporting.build_test_overview."""
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.reporting import build_test_overview as implementation

if __name__ == "__main__":
    sys.exit(implementation.main())
sys.modules[__name__] = implementation
