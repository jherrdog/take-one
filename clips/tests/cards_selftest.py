"""Self-test: title cards never crash on what a plan can hold (found by the full pipeline test 2026-12-18:
a one-line title_lines crashed the cold open)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from clipengine import episode  # noqa: E402

for t in (["One line only"], ["A", "B", "C"], ["Two", "lines here"], "Single", "", "Plain title text", []):
    assert "Dialogue" in episode.card_ass("title", t, 4.0), t
print("cards selftest ok")
