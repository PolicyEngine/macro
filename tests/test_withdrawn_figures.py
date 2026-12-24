"""Figures the model repositories withdrew must not come back to the site."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = [*ROOT.glob("define/**/*.html"), ROOT / "reports/define-uk-replication/index.html",
         ROOT / "models/compare/results.json", ROOT / "models/compare/index.html",
         *ROOT.glob("papers/define-uk/**/*.tex"),
         ROOT / "integration/src/policyengine_macro/capabilities.py"]


def test_the_withdrawn_low_ends_of_the_define_multiplier_are_gone():
    """define-uk-model #45: 2.08 and 1.73 are not lower limits, because the
    parameter effect they held at its 2026 level grows."""
    pattern = re.compile(r"\b2\.08\b|1\.73\s*(?:&ndash;|–|--|-)\s*1\.75")
    assert len(FILES) > 8
    for path in FILES:
        text = re.sub(r'\sd="[^"]*"', "", path.read_text())
        assert not pattern.search(text), path
