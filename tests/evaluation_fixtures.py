"""Made-up evaluation sources, for tests and for looking at the page.

    python3 tests/evaluation_fixtures.py DIR   write sources and MANIFEST.json to DIR

Every file carries ``"fixture": true``; ``evaluation/build.py`` refuses such a
file in ``evaluation/sources`` and refuses to write these to the live page.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMMIT = "0123456789abcdef0123456789abcdef01234567"
REPOS = {"obr-macro": "obr-macroeconomic-model", "boe-svar": "boe-var-model",
         "frb-us": "us-frb-model", "us-hank": "us-hank-model", "define-uk": "define-uk-model"}


def row(spec: dict, i: int) -> dict:
    """One row. Rows cycle through pass, fail, approx and null by position;
    the benchmark is the registry's, as a model file must repeat it."""
    state = ("pass", "fail", "approx", "null")[i % 4]
    check = {"id": spec["id"], "role": spec["role"], "value": 0.5, "unit": "", "benchmark": {"kind": "none"},
             "evidence": {"path": "results/made_up.json", "test": "tests/test_made_up.py::test_row"},
             "note": "Made-up number."}
    if spec["role"] == "held_out":
        bench = spec["benchmark"]
        check["benchmark"] = {**bench, "url": "https://example.org/made-up", "opened": "2026-12-24",
                              "quote": "a made-up quote", "approx": state == "approx"}
        target = bench.get("value", bench.get("low"))
        check.update(value=target if state != "fail" else target - 1000, unit="% of a made-up total")
        if spec["rule"]["type"] == "coverage":
            check.update(unit="share", interval=[check["value"] - 0.05, check["value"] + 0.05])
    if state == "null":
        check.update(value=None, note="Made-up reason it was not computed.")
    return check


def documents() -> dict[str, dict]:
    registry = json.loads((ROOT / "evaluation" / "registry.json").read_text())
    docs: dict[str, dict] = {}
    for i, spec in enumerate(registry["checks"]):
        doc = docs.setdefault(spec["model_id"], {
            "schema": 1, "fixture": True, "model_id": spec["model_id"],
            "generator": "tests/evaluation_fixtures.py", "data_vintage": "made up", "checks": []})
        doc["checks"].append(row(spec, i))
    return docs


def write(folder: Path, docs: dict[str, dict] | None = None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    entries = {}
    for model, doc in (docs or documents()).items():
        raw = json.dumps(doc, indent=1).encode()
        (folder / f"{model}.json").write_bytes(raw)
        entries[model] = {"repo": f"PolicyEngine/{REPOS[model]}", "path": "results/evaluation.json",
                          "commit": COMMIT, "sha256": hashlib.sha256(raw).hexdigest()}
    (folder / "MANIFEST.json").write_text(json.dumps({"schema": 1, "sources": entries}))
    return folder


if __name__ == "__main__":
    print(write(Path(sys.argv[1])))
