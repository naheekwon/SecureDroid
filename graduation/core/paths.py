"""Project paths only; importing this module does not read data or create files."""

from pathlib import Path


GRADUATION_ROOT = Path(__file__).resolve().parents[1]
RESEARCH_ROOT = GRADUATION_ROOT.parent

# Existing research files are inputs, never graduation output destinations.
TRAIN_CSV = RESEARCH_ROOT / "final_train_data.csv"
TEST_CSV = RESEARCH_ROOT / "final_test_data.csv"
HISTORICAL_REPORTS = RESEARCH_ROOT / "xai_outputs_rho" / "xai_sample_reports.jsonl"

KNOWLEDGE_DIR = GRADUATION_ROOT / "knowledge"
ARTIFACTS_DIR = GRADUATION_ROOT / "artifacts"
OUTPUTS_DIR = GRADUATION_ROOT / "outputs"
