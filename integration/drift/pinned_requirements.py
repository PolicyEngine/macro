"""Print the pip requirement of each model at the commit this package pins.

    python integration/drift/pinned_requirements.py obr-macro boe-svar > pins.txt
    pip install -r pins.txt

The lines are copied from the ``models`` extra in integration/pyproject.toml,
so a workflow that installs some of the models has no pin of its own. A model
with no pin, two pins or anything but a full commit is an error: nothing is
printed and the exit code is 1. Write to a file as above: a failure inside
``pip install $(...)`` does not stop a shell step. Needs Python 3.11, no
packages and no network.
"""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_installed_commits import PYPROJECT, REPOSITORIES, pinned_commits  # noqa: E402


def requirements(models: list[str], text: str | None = None) -> list[str]:
    """The ``models`` extra's own line for each model id, in the order asked."""
    text = PYPROJECT.read_text() if text is None else text
    if not models:
        raise ValueError("name at least one model")
    if unknown := [m for m in models if m not in REPOSITORIES]:
        raise ValueError(f"unknown model {unknown}; known: {list(REPOSITORIES)}")
    pins = pinned_commits(text)
    extra = tomllib.loads(text)["project"]["optional-dependencies"]["models"]
    out = []
    for model in models:
        lines = [line for line in extra if f"github.com/{REPOSITORIES[model]}" in line]
        if len(lines) != 1 or not lines[0].endswith(f"/{REPOSITORIES[model]}@{pins[model]}"):
            raise ValueError(f"{model}: expected one line ending in the pinned commit, found {lines}")
        out.append(lines[0])
    return out


def main(argv=None) -> int:
    try:
        lines = requirements(sys.argv[1:] if argv is None else argv)
    except (ValueError, KeyError, OSError) as err:
        print(f"::error::Cannot read the model pins: {err}", file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
