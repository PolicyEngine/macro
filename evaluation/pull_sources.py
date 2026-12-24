#!/usr/bin/env python3
"""Copy each model repository's evaluation file at a fixed commit.

    python3 evaluation/pull_sources.py                        every model
    python3 evaluation/pull_sources.py us-hank                one model
    python3 evaluation/pull_sources.py --commit define-uk=SHA use this commit
    python3 evaluation/pull_sources.py --check                compare, write nothing

The commit is the one given with --commit, else the pin in
``integration/pyproject.toml``. DEFINE-UK has no pin there, so its commit is
the one already in the manifest and the first copy needs --commit. Files are
stored byte for byte in ``sources/``; ``sources/MANIFEST.json`` records the
repository, path, commit and sha256. Then run ``evaluation/build.py``.
Reads public GitHub files only; needs the network. Stdlib only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
PYPROJECT = HERE.parent / "integration" / "pyproject.toml"
FILES = {
    "obr-macro": ("PolicyEngine/obr-macroeconomic-model", "results/evaluation.json"),
    "boe-svar": ("PolicyEngine/boe-var-model", "results/evaluation.json"),
    "frb-us": ("PolicyEngine/us-frb-model", "results/evaluation.json"),
    "us-hank": ("PolicyEngine/us-hank-model", "results/evaluation.json"),
    "define-uk": ("PolicyEngine/define-uk-model", "validation/evaluation.json"),
}


def pins(text: str | None = None) -> dict[str, str]:
    """model id -> commit pinned in integration/pyproject.toml."""
    text = PYPROJECT.read_text() if text is None else text
    out = {}
    for model, (repo, _) in FILES.items():
        hit = re.search(re.escape(f"github.com/{repo}@") + r"([0-9a-f]{40})", text)
        if hit:
            out[model] = hit.group(1)
    return out


def fetch(repo: str, commit: str, path: str) -> bytes:
    url = f"https://raw.githubusercontent.com/{repo}/{commit}/{path}"
    with urllib.request.urlopen(url, timeout=30) as response:
        return response.read()


def pull(models, given: dict[str, str], sources: Path, get=fetch, check: bool = False) -> list[str]:
    """Copy (or compare) the files; return the problems. Writes only if every
    file asked for was fetched, so a failure never leaves a half-updated set."""
    manifest_path = sources / "MANIFEST.json"
    old = json.loads(manifest_path.read_text())["sources"] if manifest_path.exists() else {}
    pinned, found, new = pins(), [], {}
    for model in models:
        repo, path = FILES[model]
        recorded = old.get(model, {}).get("commit")
        commit = recorded if check else given.get(model) or pinned.get(model) or recorded
        if not commit:
            found.append(f"{model}: no commit known; pass --commit {model}=SHA")
            continue
        try:
            raw = get(repo, commit, path)
        except (urllib.error.URLError, OSError) as err:
            found.append(f"{model}: {repo}/{path} at {commit[:7]}: {err}")
            continue
        try:
            model_id = json.loads(raw).get("model_id")
        except (ValueError, AttributeError):
            model_id = None
        if model_id != model:
            found.append(f"{model}: the file at {commit[:7]} is not this model's evaluation file")
            continue
        if check and (sources / f"{model}.json").read_bytes() != raw:
            found.append(f"{model}: the copy differs from {repo} at {commit[:7]}")
        new[model] = (raw, {"repo": repo, "path": path, "commit": commit,
                            "sha256": hashlib.sha256(raw).hexdigest()})
    if found or check:
        return found
    sources.mkdir(exist_ok=True)
    for model, (raw, _) in new.items():
        (sources / f"{model}.json").write_bytes(raw)
    merged = {**old, **{m: entry for m, (_, entry) in new.items()}}
    manifest_path.write_text(json.dumps(
        {"schema": 1, "generator": "evaluation/pull_sources.py",
         "sources": {m: merged[m] for m in FILES if m in merged}}, indent=1) + "\n")
    return []


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("models", nargs="*", metavar="model", help=", ".join(FILES))
    parser.add_argument("--commit", action="append", default=[], metavar="MODEL=SHA")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    given = dict(item.partition("=")[::2] for item in args.commit)
    for model in [*args.models, *given]:
        if model not in FILES:
            parser.error(f"unknown model {model}")
    for model, commit in given.items():
        if not re.fullmatch(r"[0-9a-f]{40}", commit):
            parser.error(f"{model}: give the full 40-character commit")
    found = pull(args.models or list(FILES), given, HERE / "sources", check=args.check)
    for line in found:
        print(f"FAIL {line}", file=sys.stderr)
    if not found:
        print("OK — sources " + ("match their commits" if args.check else "copied; now run evaluation/build.py"))
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
