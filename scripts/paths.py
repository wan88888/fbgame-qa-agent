"""Repository paths shared by all QA commands, independent of the working directory."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "templates/testing"
REPORTS = ROOT / "templates/reports"
REFERENCES = ROOT / "references"
VALIDATION = ROOT / "validation"
RECORDS = frozenset({"TestTask.md", "FeatureList.md", "TestCases.md", "ReviewChecklist.md",
                     "BugList.md", "TestReport.md", "PromptValidation.md"})
