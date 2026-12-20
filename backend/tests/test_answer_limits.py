"""Regression guards ensuring answer-length prompt discipline does not silently disappear."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "app" / "ai" / "orchestration"


def test_executive_answer_prompt_keeps_concise_limits():
    src = (ROOT / "answering.py").read_text(encoding="utf-8")
    assert "at most 2 short bullets" in src
    assert "under 60 words" in src
    assert "under 15 words" in src


def test_overview_prompt_keeps_concise_limits():
    src = (ROOT / "handlers" / "data_inspection.py").read_text(encoding="utf-8")
    assert "under 90 words" in src
    assert "At most 3 bullets" in src
