"""CI installs the models at the commits in pyproject.toml, or fails."""

import re
import subprocess
import sys
from pathlib import Path

import pytest

INTEGRATION = Path(__file__).resolve().parents[1]
SCRIPT = INTEGRATION / "drift" / "pinned_requirements.py"
sys.path.insert(0, str(SCRIPT.parent))
import pinned_requirements as pr  # noqa: E402

TEXT = (INTEGRATION / "pyproject.toml").read_text()
OBR = re.search(r"obr-macroeconomic-model@([0-9a-f]{40})", TEXT)[1]


def test_the_lines_are_the_ones_in_pyproject():
    lines = pr.requirements(["boe-svar", "obr-macro"])
    assert [line.split(" @ ")[0] for line in lines] == ["boe_var", "obr-macro-model"]
    assert all(f'"{line}"' in TEXT for line in lines)
    assert all(re.search(r"@[0-9a-f]{40}$", line) for line in lines)


@pytest.mark.parametrize("old, new", [
    (f"@{OBR}", ""),
    (f"@{OBR}", "@main"),
    (OBR, OBR[:7]),
    (OBR, OBR + "0"),
    (OBR, OBR.upper()),
    (OBR, OBR + "#egg=other"),
    ("obr-macroeconomic-model@", "another-model@"),
])
def test_a_missing_or_malformed_pin_is_an_error(old, new):
    changed = TEXT.replace(old, new)
    assert changed != TEXT
    with pytest.raises(ValueError, match="obr-macro"):
        pr.requirements(["obr-macro"], changed)


def test_two_pins_are_an_error():
    line = next(l for l in TEXT.splitlines() if OBR in l)
    for second in (line, line.replace(OBR, "a" * 40)):
        with pytest.raises(ValueError, match="obr-macro"):
            pr.requirements(["obr-macro"], TEXT.replace(line, f"{line}\n{second}"))


@pytest.mark.parametrize("args", [[], ["obr"]])
def test_a_failure_prints_no_requirement_and_exits_1(args):
    run = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True)
    assert (run.returncode, run.stdout) == (1, "")
    assert "::error::" in run.stderr
