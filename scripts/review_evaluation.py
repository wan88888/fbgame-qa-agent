"""Compatibility entry for scripts.reporting.review_evaluation."""
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.reporting import review_evaluation as implementation

if __name__ == "__main__":
    sys.exit(implementation.main())
sys.modules[__name__] = implementation
