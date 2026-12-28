#!/usr/bin/env python3
"""Generate /evaluation from the registry and the model repositories' files.

    python3 evaluation/build.py           write evaluation/index.html
    python3 evaluation/build.py --check   fail if the committed page is stale

``registry.json`` fixes the checks, their roles and the pass rules (see
README.md). ``sources/<model_id>.json`` are byte copies of each model
repository's evaluation file, made by ``pull_sources.py``, which records the
commit and sha256 of each in ``sources/MANIFEST.json``. This script works out
every verdict; the model repositories supply values, intervals, evidence and
notes. Benchmarks are the registry's.

It stops, and writes nothing, when a source is missing, does not match its
checksum, holds an id the registry does not know, leaves one out, or gives a
check a different role or benchmark number. The page is an index: model pages, /models/compare and
/forecasts keep their own evidence, and rows link to it. Stdlib only.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
import site_nav  # noqa: E402

PAGE = HERE / "index.html"
REGISTRY = HERE / "registry.json"
SOURCES = HERE / "sources"
SCORECARD = ROOT / "forecasts" / "scorecard.json"
ORIGIN = "https://policyengine-macro.vercel.app"
REPO_BLOB = "https://github.com/PolicyEngine/macro/blob/main/evaluation"

TITLE = "Evaluation"
DESCRIPTION = (
    "How each PolicyEngine Macro model compares with its source paper, published responses to "
    "standard shocks and later outturns."
)

ROLES = ("held_out", "calibration_target", "by_construction", "regression_pin",
         "internal_check", "figure_read")
SECTIONS = ("replication", "shock_response", "forecast", "uncertainty", "calibration")
RULES = ("range", "point", "printed_precision", "coverage", "at_least")

# What each model is fitted to, in one line. Facts, not results: no number
# belongs here (numbers come from the source files).
MODELS = {
    "obr-macro": ("OBR emulator", "/obr", "Anchored to the OBR’s own forecast. The equations "
                  "come from the OBR’s published listing."),
    "boe-svar": ("BoE SVAR", "/svar", "Estimated on past data for the UK and the rest of the "
                 "world. The corrected bands are fitted to its own past forecast errors."),
    "frb-us": ("FRB/US", "/frb-us", "Uses the Federal Reserve Board’s published coefficients "
               "and baseline. Nothing is refitted here."),
    "us-hank": ("US HANK", "/us-hank", "Calibrated to the source paper’s steady-state targets, "
                "such as wealth, the real interest rate and government spending."),
}
NOT_COVERED = (("PolicyEngine microsimulation", "/pe/validation"), ("OG-UK", "/olg/validation"))

# A lower count of fails must not be read as better results (README.md, 28 December 2026).
REMOVED = ('<p class="cmp-note" id="define-uk-removed">DEFINE-UK’s four checks (1 pass, 3 fail) left this page on '
           '28 December 2026 because the model was taken off the platform, not because any check changed, so the '
           'lower number of fails is not an improvement. We knew the values when we removed them.</p>\n')

SECTION_WORDS = {
    "replication": "replication of the source", "shock_response": "standard shocks",
    "forecast": "forecasts", "uncertainty": "uncertainty",
}
# What an interval in a model file is, where the page can name it. Coverage
# intervals are bootstrap 95% (registry) and are named beside the verdict.
INTERVAL_WORDS = {
    ("boe-svar", "fevd_global_share_uk_gdp"): "90% posterior band",
    ("boe-svar", "fevd_global_share_uk_cpi"): "90% posterior band",
    ("boe-svar", "fevd_domestic_share_uk_gdp"): "90% posterior band",
    ("boe-svar", "fevd_domestic_share_uk_cpi"): "90% posterior band",
}

# Why a row outside the held-out role has no verdict, in words.
ROLE_WORDS = {
    "calibration_target": "calibration target",
    "by_construction": "true by construction",
    "regression_pin": "pinned to catch changes",
    "internal_check": "compares the model with itself or a stored run",
    "figure_read": "benchmark read off a figure",
}


class EvaluationError(Exception):
    """The inputs break the contract in README.md; nothing is written."""


@dataclass(frozen=True)
class Verdict:
    result: str  # "pass", "fail" or "none"
    reason: str = ""


# --- numbers ---------------------------------------------------------------
# Sources are parsed with Decimal, so a value exactly on a tolerance is judged
# exactly (1.1 is within 10% of 1.0; in floats 1.1 - 1.0 > 0.1).

def loads(text: str):
    return json.loads(text, parse_float=Decimal, parse_int=Decimal, parse_constant=_no_nan)


def _no_nan(name: str):
    raise EvaluationError(f"{name} is not a number the page can show; use null and say why in note")


def is_num(x) -> bool:
    return isinstance(x, Decimal)


# --- verdicts --------------------------------------------------------------

def verdict(spec: dict, check: dict) -> Verdict:
    """The registry's rule applied to one held-out row."""
    if spec["role"] != "held_out":
        return Verdict("none", ROLE_WORDS[spec["role"]])
    rule, bench = spec["rule"], spec["benchmark"]
    kind, value, target = rule["type"], check.get("value"), bench.get("value")
    if spec.get("no_verdict_reason"):
        return Verdict("none", spec["no_verdict_reason"].rstrip("."))
    if value is None:
        return Verdict("none", "not computed")
    if (check.get("benchmark") or {}).get("approx"):
        return Verdict("none", "the model repository marks this comparison as approximate; its note says why")
    if kind == "range":
        ok = bench["low"] <= value <= bench["high"]
    elif kind == "point":
        allowed = rule["tolerance"] * (abs(target) if rule["kind"] == "relative" else 1)
        ok = abs(value - target) <= allowed and value * target >= 0
    elif kind == "printed_precision":
        printed = Decimal(bench["printed"])
        ok = value.quantize(Decimal(1).scaleb(printed.as_tuple().exponent), ROUND_HALF_UP) == printed
    elif kind == "coverage":
        band = check.get("interval")
        if not band:
            return Verdict("none", "no bootstrap interval")
        ok = band[0] <= target <= band[1]
    elif kind == "at_least":
        ok = value >= target
    else:
        raise EvaluationError(f"{spec['id']}: unknown rule {kind}")
    return Verdict("pass" if ok else "fail")


def misses_rule(row: dict) -> bool:
    """A held-out row with no verdict whose number would not meet the rule. The
    page says so in words, without grading it."""
    spec, check = row["spec"], row["check"]
    if spec["role"] != "held_out" or row["verdict"].result != "none":
        return False
    bare_spec = {k: v for k, v in spec.items() if k != "no_verdict_reason"}
    bare_check = {**check, "benchmark": {**(check.get("benchmark") or {}), "approx": False}}
    return verdict(bare_spec, bare_check).result == "fail"


# --- contract --------------------------------------------------------------

def _benchmark_problems(spec: dict, check: dict) -> list[str]:
    out = []
    given, fixed = check.get("benchmark") or {}, spec.get("benchmark")
    if fixed:
        # A model file cannot move its own goalposts: the numbers must be the registry's.
        for key in ("value", "low", "high"):
            if given.get(key) != fixed.get(key):
                out.append(f"benchmark.{key} is {given.get(key)}, the registry says {fixed.get(key)}")
    if len((given.get("quote") or "").split()) > 15:
        out.append("quote is over 15 words")
    if given.get("url") and not str(given["url"]).startswith("https://"):
        out.append("benchmark url is not https")
    return out


def problems(specs: list[dict], source: dict, model_id: str) -> list[str]:
    """Every way one model's file breaks the contract, in words."""
    out = []
    if source.get("fixture"):
        out.append("is a test fixture")
    if source.get("schema") != 1:
        out.append(f"schema is {source.get('schema')}, not 1")
    if source.get("model_id") != model_id:
        out.append(f"model_id is {source.get('model_id')!r}")
    known = {s["id"]: s for s in specs}
    seen: set[str] = set()
    for check in source.get("checks", []):
        cid = check.get("id")
        if cid in seen:
            out.append(f"{cid}: listed twice")
        seen.add(cid)
        spec = known.get(cid)
        if spec is None:
            out.append(f"{cid}: unknown id, not in the registry for this model")
            continue
        if check.get("role") != spec["role"]:
            out.append(f"{cid}: role is {check.get('role')!r}, the registry says {spec['role']!r}")
        value = check.get("value")
        if value is None and not check.get("note"):
            out.append(f"{cid}: value is null with no reason in note")
        if spec["role"] == "held_out" and value is not None and not is_num(value):
            out.append(f"{cid}: value is not a number")
        band = check.get("interval")
        if band is not None and not (isinstance(band, list) and len(band) == 2
                                     and all(is_num(x) for x in band) and band[0] <= band[1]):
            out.append(f"{cid}: interval is not [low, high]")
        if band is None and value is not None and (spec["rule"] or {}).get("type") == "coverage":
            out.append(f"{cid}: a coverage check needs its bootstrap interval")
        if value is not None and not (check.get("evidence") or {}).get("path"):
            out.append(f"{cid}: no evidence path")
        out += [f"{cid}: {p}" for p in _benchmark_problems(spec, check)]
    out += [f"{cid}: missing; keep the row with value null and say why" for cid in known if cid not in seen]
    return out


def check_registry(registry: dict) -> None:
    ids = set()
    for spec in registry["checks"]:
        key = spec["model_id"], spec["id"]
        rule = (spec["rule"] or {}).get("type")
        if key in ids:
            raise EvaluationError(f"registry: {key} listed twice")
        ids.add(key)
        if spec["model_id"] not in MODELS:
            raise EvaluationError(f"registry: no page name for model {spec['model_id']}")
        if spec["role"] not in ROLES or spec["section"] not in SECTIONS:
            raise EvaluationError(f"registry: {key} has an unknown role or section")
        if (spec["role"] == "held_out") != (rule in RULES):
            raise EvaluationError(f"registry: {key} needs a known rule if, and only if, it is held out")
        if rule:
            _check_rule(key, spec["rule"], spec.get("benchmark") or {})


def _check_rule(key, rule: dict, bench: dict) -> None:
    """A held-out row must carry everything its rule reads."""
    kind = rule["type"]
    if not bench.get("source"):
        raise EvaluationError(f"registry: {key} has no benchmark source")
    if kind == "range":
        ok = is_num(bench.get("low")) and is_num(bench.get("high")) and bench["low"] <= bench["high"]
    else:
        ok = is_num(bench.get("value"))
    if kind == "point":
        ok = ok and is_num(rule.get("tolerance")) and rule.get("kind") in ("relative", "absolute")
        ok = ok and not (rule["kind"] == "relative" and bench["value"] == 0)
    if kind == "printed_precision":
        ok = ok and isinstance(bench.get("printed"), str) and Decimal(bench["printed"]) == bench["value"]
    if kind == "at_least":
        ok = ok and bool(rule.get("description"))
    if not ok:
        raise EvaluationError(f"registry: {key} lacks what a {kind} rule needs")


def read_manifest(path: Path) -> dict:
    """The manifest's entries, or an EvaluationError that says what is wrong."""
    if not path.exists():
        return {}
    try:
        doc = json.loads(path.read_text())
    except ValueError as err:
        raise EvaluationError(f"{path.name} is not valid JSON: {err}") from err
    entries = doc.get("sources") if isinstance(doc, dict) else None
    if not isinstance(entries, dict):
        raise EvaluationError(f"{path.name} has no \"sources\" object; run evaluation/pull_sources.py")
    for model, entry in entries.items():
        lacks = [k for k in ("repo", "path", "commit", "sha256")
                 if not (isinstance(entry, dict) and isinstance(entry.get(k), str) and entry[k])]
        if lacks:
            raise EvaluationError(f"{path.name}: {model} lacks {', '.join(lacks)}; run evaluation/pull_sources.py")
    return entries


def load(sources: Path = SOURCES, registry_path: Path = REGISTRY, fixtures: bool = False) -> dict:
    """Registry, sources and verdicts, checked. Raises EvaluationError."""
    registry = loads(registry_path.read_text())
    check_registry(registry)
    manifest_path = sources / "MANIFEST.json"
    manifest = read_manifest(manifest_path)
    order = list(dict.fromkeys(s["model_id"] for s in registry["checks"]))
    found: list[str] = [f"{m}: in the manifest, not in the registry" for m in manifest if m not in order]
    found += [f"{p.name}: not a model in the registry" for p in sorted(sources.glob("*.json"))
              if p.name != "MANIFEST.json" and p.stem not in order]
    models = []
    for model_id in order:
        path = sources / f"{model_id}.json"
        entry = manifest.get(model_id)
        if not path.exists() or not entry:
            found.append(f"{model_id}: missing source; run evaluation/pull_sources.py")
            continue
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
            found.append(f"{model_id}: source does not match the sha256 in the manifest")
        if not re.fullmatch(r"[0-9a-f]{40}", entry["commit"]):
            found.append(f"{model_id}: manifest commit is not a full sha")
        try:
            source = loads(raw.decode())
        except (ValueError, EvaluationError) as err:
            found.append(f"{model_id}: {err}")
            continue
        specs = [s for s in registry["checks"] if s["model_id"] == model_id]
        bad = problems(specs, source, model_id)
        if fixtures:
            bad = [p for p in bad if p != "is a test fixture"]
        found += [f"{model_id}: {p}" for p in bad]
        by_id = {c.get("id"): c for c in source.get("checks", [])}
        if bad:
            continue
        rows = [{"spec": s, "check": by_id[s["id"]], "verdict": verdict(s, by_id[s["id"]])} for s in specs]
        models.append({"id": model_id, "entry": entry, "source": source, "rows": rows})
    if found:
        raise EvaluationError("\n".join(found))
    return {"registry": registry, "models": models, "fixtures": fixtures}


# --- words -----------------------------------------------------------------

def esc(text) -> str:
    return html.escape(str(text), quote=True)


def num(x: Decimal) -> str:
    """Four significant figures at most, a true minus, no float noise."""
    if x == 0:
        return "0"
    if abs(x) < Decimal("0.0001"):
        mantissa, exponent = f"{abs(x):.1e}".lower().split("e")
        power = str(abs(int(exponent))).translate(str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹"))
        text = f"{mantissa} × 10⁻{power}"
    elif abs(x) >= 1000:
        text = f"{abs(x):,.0f}"
    else:
        text = f"{float(abs(x)):.4g}"
        # Keep the zeros the file carries: 0.90 stays 0.90.
        plain = format(abs(x), "f")
        if len(plain.replace(".", "").lstrip("0")) <= 4:
            text = plain
    return ("−" if x < 0 else "") + text


def short_unit(unit: str) -> str:
    """"%" or "pp", which a number carries with it. Model files spell units out
    in full; the full text is printed once, under the model value."""
    unit = (unit or "").strip().lower()
    if unit.startswith("%"):
        return "%"
    return "pp" if re.match(r"pp\b|percentage points?\b", unit) else ""


def with_unit(x: Decimal, unit: str) -> str:
    # A growth factor says everything after its leading 1, so rounding it to
    # four figures would print 1.00742 as the 1.007 it is contrasted with.
    if "growth factor" in (unit or "").lower():
        return format(x, "f")
    return num(x) + short_unit(unit)


def long_unit(unit: str) -> str:
    """The unit when it says more than the number already shows."""
    return "" if (unit or "").strip() in ("", "%", "pp", "none") else unit.strip()


def value_words(value, unit: str) -> str:
    if value is None:
        return "Not computed"
    if is_num(value):
        return with_unit(value, unit)
    if isinstance(value, dict):
        return "; ".join(f"{k.replace('_', ' ')} {value_words(v, '')}" for k, v in value.items())
    if isinstance(value, list):
        return ", ".join(value_words(v, "") for v in value)
    return str(value)


def exact(x: Decimal) -> str:
    """A benchmark as the registry writes it."""
    return format(x, "f").replace("-", "−")


def benchmark_of(spec: dict, check: dict) -> dict:
    """The registry's benchmark for a held-out row, with the model file's link
    and quote; for other rows, whatever the model file compares with."""
    given = check.get("benchmark") or {}
    fixed = spec.get("benchmark")
    if not fixed:
        return given
    return {**{k: given.get(k) for k in ("url", "quote", "opened", "approx")}, **fixed}


def benchmark_words(spec: dict, check: dict) -> str:
    bench = benchmark_of(spec, check)
    unit = short_unit(check.get("unit") or "")
    if bench.get("low") is not None and bench.get("high") is not None:
        return f"{exact(bench['low'])} to {exact(bench['high'])}{unit}"
    if bench.get("printed"):
        return bench["printed"] + unit
    if bench.get("value") is not None:
        return exact(bench["value"]) + unit
    return ""


def signed(x: Decimal, unit: str = "") -> str:
    return ("+" if x > 0 else "") + with_unit(x, unit)


def gap_words(spec: dict, check: dict) -> str:
    """Distance from the benchmark, or "" where a gap has no meaning."""
    value, unit = check.get("value"), check.get("unit") or ""
    bench = benchmark_of(spec, check)
    kind = (spec["rule"] or {}).get("type")
    if not is_num(value):
        return ""
    low, high, target = bench.get("low"), bench.get("high"), bench.get("value")
    relative = target and (spec["rule"] or {}).get("kind") == "relative"
    if short_unit(unit) == "%":  # the gap between two percentages is in percentage points
        unit = "pp"
    if low is not None and high is not None:
        low, high = sorted((low, high))
        if low <= value <= high:
            return "Inside"
        return f"{with_unit(low - value, unit)} below" if value < low else f"{with_unit(value - high, unit)} above"
    if target is None:
        return ""
    if kind == "at_least":
        return f"{num(target - value)} short" if value < target else "Reached"
    text = signed(value - target, unit)
    if relative:
        text += f" ({signed((100 * (value - target) / abs(target)).quantize(Decimal("0.1"), ROUND_HALF_UP), '%')})"
    return text


OUR_TOLERANCE = "(the tolerance is ours, not the source's)"


def rule_words(spec: dict) -> str:
    rule = spec["rule"]
    if rule is None:
        return "No rule"
    kind = rule["type"]
    if kind == "range":
        return "Inside the published range"
    if kind == "point":
        size = rule["tolerance"]
        words = (f"Within {num((100 * size).normalize())}% of the benchmark" if rule["kind"] == "relative"
                 else f"Within {num(size)} of the benchmark")
        return f"{words}, same sign {OUR_TOLERANCE}"
    if kind == "printed_precision":
        return "Rounds to the printed number"
    if kind == "coverage":
        return ("Nominal level inside the bootstrap 95% interval (our rule; with only about four independent blocks "
                "the interval is wide, so it passes easily)")
    threshold = exact(spec["benchmark"]["value"])
    return f"At least {threshold}. The {rule['description']}. We chose both the {threshold} and the 0.05"


VERDICT_WORDS = {"pass": "Pass", "fail": "Fail", "none": "No verdict"}


def shortfall(row: dict) -> str:
    """One plain sentence for a failed row."""
    spec, check = row["spec"], row["check"]
    label, kind = spec["label"], spec["rule"]["type"]
    value = value_words(check["value"], check.get("unit") or "")
    if long_unit(check.get("unit")) and kind != "coverage":
        unit = long_unit(check["unit"])
        # "0.06% of GDP" and "0.2 pp, annual rate", but "1.03 (GDP per pound spent)".
        value = num(check["value"]) + (unit if unit.startswith("%") else f" {unit}" if short_unit(unit) else f" ({unit})")
    bench = benchmark_words(spec, check)
    source = spec["benchmark"]["source"]
    where = f" ({source})" if source else ""
    if kind == "range":
        return f"{label}: the model gives {value}, outside the published range of {bench}{where}."
    if kind == "point":
        return f"{label}: the model gives {value} against a published {bench}{where}. The rule is: {rule_words(spec)[0].lower() + rule_words(spec)[1:]}."
    if kind == "printed_precision":
        return f"{label}: the model gives {value}, which does not round to the printed {bench}{where}."
    if kind == "coverage":
        low, high = check["interval"]
        return (f"{label}: the share is {value} against a nominal {bench}. "
                f"The 95% interval, {num(low)} to {num(high)}, does not include it.")
    return f"{label}: the count is {num(check['value'])}. The rule needs at least {bench}."


# --- page ------------------------------------------------------------------

def link(href: str, text: str) -> str:
    return f'<a href="{esc(href)}">{text}</a>'


def blob(model: dict, path: str) -> str:
    entry = model["entry"]
    return f"https://github.com/{entry['repo']}/blob/{entry['commit']}/{path}"


def tally(model: dict) -> dict:
    counts = {"pass": 0, "fail": 0, "none": 0}
    for row in model["rows"]:
        if row["spec"]["role"] == "held_out":
            counts[row["verdict"].result] += 1
    return counts


def pass_sections(model: dict) -> str:
    """Which sections a model's passes come from, so a count is not read as more than it is."""
    counts: dict[str, int] = {}
    for row in model["rows"]:
        if row["verdict"].result == "pass":
            words = SECTION_WORDS[row["spec"]["section"]]
            counts[words] = counts.get(words, 0) + 1
    total = sum(counts.values())
    if len(counts) == 1:
        return {1: "", 2: "both "}.get(total, "all ") + next(iter(counts))
    return ", ".join(f"{n} {words}" for words, n in counts.items())


def squares(model: dict) -> str:
    """One square per held-out check: filled = pass, hollow = fail, dotted = no
    verdict. Shape, not colour, carries the result, and the words sit beside it."""
    n = tally(model)
    marks = "".join(f'<i class="sq sq-{kind}"></i>' * n[kind] for kind in ("pass", "fail", "none"))
    return f'<span class="sqs" aria-hidden="true">{marks}</span>'


def tally_words(model: dict) -> str:
    n = tally(model)
    parts = [f'{n["pass"]} pass', f'{n["fail"]} fail'] + ([f'{n["none"]} no verdict'] if n["none"] else [])
    return ", ".join(parts)


SQUARE_KEY = ('<p class="sq-key"><span><i class="sq sq-pass"></i>Pass</span><span><i class="sq sq-fail"></i>Fail</span>'
              '<span><i class="sq sq-none"></i>No verdict</span></p>')

# Home page board: (evaluation id or None, href, icon id, name, question, country, limit)
BOARD = (
    ("obr-macro", "/obr", "OBR emulator", "A reform’s GDP effect: sign and rough size", "UK", "Anchored to the OBR forecast, not validated"),
    ("boe-svar", "/svar", "BoE SVAR", "What drove UK GDP and inflation, and where next", "UK", "No forecast skill shown"),
    ("frb-us", "/frb-us", "FRB/US", "Interest-rate and spending shocks, quarter by quarter", "US", "Checks the solver, not the economics"),
    ("us-hank", "/us-hank", "US HANK", "How a shock lands across household wealth", "US", "One response size checked"),
    ("pe-microsim", "/pe", "PolicyEngine microsimulation", "What a reform costs, and who gains or loses", "UK and US", "Exact for rules; population figures add survey error"),
    ("psl-og", "/olg", "OG-UK", "Work, saving and capital over decades", "UK", "No outcome benchmark yet"),
)


def board(data: dict) -> str:
    """The home page's model list, with each model's checks beside its name."""
    models = {m["id"]: m for m in data["models"]}
    rows = []
    for mid, href, name, asks, country, limit in BOARD:
        if mid in models:
            result = (f'<a class="bd-result" href="/evaluation#model-{mid}">{squares(models[mid])}'
                      f'<span class="bd-words">{tally_words(models[mid])}</span></a>')
        else:
            result = f'<a class="bd-result" href="{href}/validation"><span class="bd-words">Not in these checks; see its own tests</span></a>'
        rows.append(
            f'        <li class="bd-row" data-model="{mid}"><a class="bd-model" href="{href}">{site_nav.icon(site_nav.MODEL_ICONS[mid], 22)}'
            f'<span class="bd-text"><strong>{esc(name)}</strong><span>{esc(asks)}</span></span></a>'
            f'<span class="bd-country">{country}</span>{result}'
            f'<span class="bd-limit">{esc(limit)}</span></li>')
    return "\n".join((f"      {SQUARE_KEY}", '      <ul class="bd">', *rows, "      </ul>"))


HOME = ROOT / "index.html"
BOARD_RE = re.compile(r"(<!-- model-board:begin -->\n).*?( *<!-- model-board:end -->)", re.S)


def home(data: dict) -> str:
    source = HOME.read_text()
    out, n = BOARD_RE.subn(lambda m: m.group(1) + board(data) + "\n" + m.group(2), source, count=1)
    if n != 1:
        raise EvaluationError("index.html has no model-board markers")
    return out


def strip(data: dict) -> str:
    cards = []
    for model in data["models"]:
        name, href, fitted = MODELS[model["id"]]
        n = tally(model)
        cards.append(
            f'<li class="ev-model" id="model-{model["id"]}">'
            f'<h3>{site_nav.icon(site_nav.MODEL_ICONS[model["id"]], 18)}'
            f'{link(href + "/validation", esc(name))}</h3>'
            f'{squares(model)}'
            f'<dl class="ev-tally"><div><dt>Passes</dt><dd>{n["pass"]}</dd></div>'
            f'<div><dt>Fails</dt><dd>{n["fail"]}</dd></div>'
            f'<div><dt>No verdict</dt><dd>{n["none"]}</dd></div></dl>'
            + (f'<p class="ev-from">Passes: {esc(pass_sections(model))}.</p>' if n["pass"] else "")
            + f'<p class="ev-fitted">{esc(fitted)}</p></li>'
        )
    return f'<ul class="ev-strip">{"".join(cards)}</ul>'


def benchmark_cell(spec: dict, check: dict) -> str:
    bench = benchmark_of(spec, check)
    words = benchmark_words(spec, check)
    out = f'<span class="cmp-num">{esc(words)}</span>' if words else ""
    if bench.get("source"):
        where = esc(bench.get("locator") or ("source" if bench.get("url") else ""))
        if bench.get("url"):
            where = link(bench["url"], where + '<span class="visually-hidden"> of ' + esc(bench["source"]) + "</span>")
        out += f'<span class="ev-sub">{esc(bench["source"])}{", " if where else ""}{where}</span>'
    if bench.get("approx"):
        out += '<span class="ev-sub"><strong>Approximate comparison</strong>, as marked by the model repository.</span>'
    if bench.get("quote"):
        opened = f' Opened {esc(bench["opened"])}.' if bench.get("opened") else ""
        out += f'<details class="ev-quote"><summary>Quote<span class="visually-hidden"> from {esc(bench.get("source") or "the source")}</span></summary>“{esc(bench["quote"])}”{opened}</details>'
    return out or '<span class="cmp-na">None</span>'


def evidence_cell(model: dict, check: dict) -> str:
    ev = check.get("evidence") or {}
    commit = model["entry"]["commit"]
    if not ev.get("path"):
        return '<span class="cmp-na">None</span>'
    out = link(blob(model, ev["path"]), f'{esc(ev["path"].rsplit("/", 1)[-1])}<span class="ev-sub">at {commit[:7]}</span>')
    if ev.get("test"):
        path, _, name = ev["test"].partition("::")
        out += f'<span class="ev-sub">{link(blob(model, path), "Test" + (f'<span class="visually-hidden"> {esc(name)}</span>' if name else ""))}</span>'
    return out


def value_cell(spec: dict, check: dict) -> str:
    unit = check.get("unit") or ""
    value = check.get("value")
    css = "cmp-num" if is_num(value) else "ev-text"
    out = f'<span class="{css}">{esc(value_words(value, unit))}</span>'
    if check.get("interval") and (spec["rule"] or {}).get("type") != "coverage":  # that one sits by the verdict
        low, high = check["interval"]
        name = INTERVAL_WORDS.get((spec["model_id"], spec["id"]), "Interval")
        out += f'<span class="ev-sub">{name} {num(low)} to {with_unit(high, unit)}</span>'
    if is_num(value) and long_unit(unit):
        out = out.replace("</span>", f'</span><span class="ev-sub">{esc(long_unit(unit))}</span>', 1)
    return out


def table(data: dict, section: str, caption: str, judged: bool = True) -> str:
    heads = ["Check", "Model value", "Benchmark", "Gap", "Rule", "Verdict", "Evidence"]
    if not judged:
        heads = ["Check", "Model value", "Benchmark", "Why no verdict", "Evidence"]
    bodies = []
    for model in data["models"]:
        rows = [r for r in model["rows"] if r["spec"]["section"] == section]
        if not rows:
            continue
        name = MODELS[model["id"]][0]
        out = [f'<tr class="ev-group"><th scope="rowgroup" colspan="{len(heads)}">{esc(name)}</th></tr>']
        for row in rows:
            spec, check, result = row["spec"], row["check"], row["verdict"]
            note = ""
            if check.get("note"):  # a missing value's reason shows with the table; other notes open on click
                note = (f'<span class="cmp-why">{esc(check["note"])}</span>' if check.get("value") is None else
                        f'<details class="ev-quote"><summary>Note<span class="visually-hidden"> on {esc(spec["label"])}</span></summary>{esc(check["note"])}</details>')
            cells = [value_cell(spec, check), benchmark_cell(spec, check)]
            if judged:
                # Without a verdict, no word may read as one: keep a distance, drop
                # "Inside" and "Reached", and do not state the rule as if it were met.
                judged_row = result.result != "none"
                gap = gap_words(spec, check)
                if not judged_row and gap in ("Inside", "Reached"):
                    gap = ""
                reason = f'<span class="cmp-why">{esc(result.reason[:1].upper() + result.reason[1:])}</span>' if result.reason else ""
                if spec["rule"] and spec["rule"]["type"] == "coverage" and check.get("interval"):
                    low, high = check["interval"]
                    reason = f'<span class="cmp-why">95% interval {num(low)} to {num(high)}</span>' + reason
                cells += [esc(gap) if gap else '<span class="cmp-na">n/a</span>',
                          esc(rule_words(spec)) if judged_row else "Not applied",
                          f'<strong class="ev-verdict ev-{result.result}">{VERDICT_WORDS[result.result]}</strong>{reason}']
            else:
                words = ROLE_WORDS.get(spec["role"], "")
                cells.append(esc(words[:1].upper() + words[1:]))
            cells.append(evidence_cell(model, check))
            tds = "".join(f'<td data-label="{esc(h)}">{c}</td>' for h, c in zip(heads[1:], cells))
            out.append(f'<tr class="cmp-row" id="{model["id"]}-{spec["id"]}"><th scope="row" data-label="Check">'
                       f'{esc(spec["label"])}{note}</th>{tds}</tr>')
        bodies.append((model["id"], name, rows, "<tbody>\n" + "\n".join(out[1:] if judged else out) + "\n</tbody>"))
    head = "".join(f'<th scope="col">{h}</th>' for h in heads)
    if judged:  # one row of squares per model; its table opens on click
        return "\n".join(
            f'<details class="ev-fold" id="{section}-{mid}"><summary><span class="ev-fold-name">{esc(name)}</span>'
            f'{squares({"rows": rows})}<span class="ev-fold-words">{tally_words({"rows": rows})}</span></summary>\n'
            + table_html(f"{caption}: {name}", head, [tbody]) + "\n</details>"
            for mid, name, rows, tbody in bodies)
    return table_html(caption, head, [b[3] for b in bodies])


def table_html(caption: str, head: str, bodies: list[str]) -> str:
    return (
        f'<div class="table-scroll cmp-scroll" tabindex="0" role="region" aria-label="{esc(caption)}">\n<table class="cmp-table ev-table" data-stack="no">\n'
        f'<caption class="visually-hidden">{esc(caption)}</caption>\n<thead><tr>{head}</tr></thead>\n'
        + "\n".join(bodies) + "\n</table>\n</div>"
    )


def forecast_counts(card: dict) -> str:
    """The live record's counts, from the committed scorecard."""
    first = min(d["round_id"] for d in card["detail"]) if card["detail"] else None
    live = [e for d in card["detail"] if d["round_id"] != first for e in d["entries"]]
    retro = sum(len(d["entries"]) for d in card["detail"] if d["round_id"] == first)
    inside = sum(1 for e in live if e["in_68"])
    return (
        f'<p class="cmp-note" id="record">The live record holds {card["rounds"]} archived rounds. '
        f'Of {len(live)} forecasts made before their outturn, {inside} landed inside the 68% band. '
        f'Another {retro} were archived after the fact and count separately. '
        f'{link("/forecasts", "See the forecast record")}.</p>'
    )


def missed_words(row: dict) -> str:
    """One plain sentence for a row that is off its benchmark and has no verdict."""
    spec, check = row["spec"], row["check"]
    bench, gap = benchmark_words(spec, check), gap_words(spec, check)
    kind = "range of " if spec["rule"]["type"] == "range" else ""
    reason = row["verdict"].reason
    return (f"{spec['label']}: the model gives {value_words(check['value'], check.get('unit') or '')} "
            f"against a published {kind}{bench}{f', {gap} it' if kind else f', a gap of {gap}'}. No verdict: {reason[:1].lower() + reason[1:]}.")


def falls_short(data: dict) -> str:
    out = []
    for model in data["models"]:
        name, href, _ = MODELS[model["id"]]
        failed = [r for r in model["rows"] if r["verdict"].result == "fail"]
        missed = [r for r in model["rows"] if misses_rule(r)]
        open_rows = [r for r in model["rows"]
                     if r["spec"]["role"] == "held_out" and r["verdict"].result == "none" and r not in missed]
        body = f'<ul>{"".join(f"<li>{esc(shortfall(r))}</li>" for r in failed)}</ul>' if failed else ""
        if missed:
            body += (f'<p>Away from the published figures, with no verdict. '
                     f'{link(href + "/validation", f"The {esc(name)} validation tab")} has more on these.</p>'
                     f'<ul>{"".join(f"<li>{esc(missed_words(r))}</li>" for r in missed)}</ul>')
        if not body:
            body = "<p>Nothing to list from these checks. They do not cover everything the model does.</p>"
        if model["id"] in WHY:
            anchor, words = WHY[model["id"]]
            body += f'<p>{link(f"{href}/validation#{anchor}", words)}.</p>'
        if open_rows:
            body += "<p>Other rows with no verdict:</p><ul>" + "".join(
                f'<li>{esc(r["spec"]["label"])}: {esc(r["verdict"].reason[:1].upper() + r["verdict"].reason[1:])}.</li>'
                for r in open_rows) + "</ul>"
        out.append(f'<div class="ev-short"><h3>{esc(name)}</h3>{body}'
                   f'<p>{link(href + "/validation#caveats", f"Known limits of {esc(name)}")}</p></div>')
    return "\n".join(out)


# A page section that explains the failures, where the model has one.
WHY = {"obr-macro": ("why-checks-fail", "Why these checks fail, and what each option changes")}


def section(sid: str, icon: str, title: str, intro: str, body: str) -> str:
    return (f'<section class="band band-wide" id="{sid}">\n<div class="band-head" data-icon="{icon}"><h2>{title}</h2>'
            f'<p class="section-intro">{intro}</p></div>\n{body}\n</section>')


RAIL = (("models", "By model"), ("replication", "Source replication"), ("shocks", "Standard shocks"),
        ("forecasts", "Forecast record"), ("uncertainty", "Uncertainty"),
        ("calibration", "By construction"), ("short", "Where models fall short"))


def long_date(iso: str) -> str:
    year, month, day = iso.split("-")
    names = ("January", "February", "March", "April", "May", "June", "July", "August",
             "September", "October", "November", "December")
    return f"{int(day)} {names[int(month) - 1]} {year}"


def body(data: dict, card: dict) -> str:
    set_on = long_date(data["registry"]["set_on"])
    rail = "\n".join(f'      <a href="#{sid}"' + (' aria-current="location"' if i == 0 else "") + f">{text}</a>"
                     for i, (sid, text) in enumerate(RAIL))
    others = " and ".join(link(href, esc(name)) for name, href in NOT_COVERED)
    banner = ('<p class="callout callout-warn"><strong>Test data.</strong> Every number here is made up.</p>\n'
              if data["fixtures"] else "")
    rules = (f'<p class="callout callout-neutral" id="rules"><strong>The rules came after the results.</strong> '
             f'They were set on {set_on}, with the values at the time already known, so they are not pre-registered. '
             f'{link(REPO_BLOB + "/README.md", "Read the rules")}. There is no overall score.</p>\n'
             '<details class="ev-quote ev-changes"><summary>Two later changes, also made knowing the values</summary>'
             'On 25 December 2026 we added five checks we had left out, also knowing the values: one passes, two fail and two have no verdict. '
             'One of the two fails was a DEFINE-UK check, which has since left this page. '
             'On 24 December 2026 the OBR spending benchmark changed from 0.6 (July 2015) to 0.45 (November 2023), '
             'after we had seen our result. The row fails on both.</details>\n'
             '<p class="cmp-note" id="older-scale">The model pages grade more rows, on an older scale. '
             'Where the two differ, the row’s note here says why.</p>\n')
    calibration = site_nav.expander(
        "list", "Calibrated or true by construction", "These rows are shown for completeness and get no verdict",
        table(data, "calibration", "Checks the models were fitted to or that hold by construction", judged=False))
    sections = "\n".join((
        section("models", "layers", "Held-out checks by model",
                "Checks against numbers the model was not fitted to. We set each benchmark, tolerance and threshold "
                f"ourselves on {set_on}, with the model’s value at the time already known. Models are in site "
                "order, not ranked.",
                REMOVED + banner + SQUARE_KEY + strip(data) + rules + f'<p class="cmp-note">Not covered here: {others}. The rules set no checks for them yet.</p>\n'),
        section("replication", "book", "Replication of the source",
                "Does the model reproduce the paper or program it comes from? A pass here shows the source was "
                "reproduced. It is not evidence that the model fits the data.",
                table(data, "replication", "Replication checks, by model")),
        section("shocks", "scale", "Response to standard shocks",
                "Each response against a published benchmark for a similar shock. Horizon, financing and the monetary "
                "response often differ; each row’s note says what differs or was not checked.",
                table(data, "shock_response", "Shock-response checks, by model")
                + f'<p class="cmp-note">{link("/models/compare", "Same question, every model")} puts one shock to all the models at once.</p>'),
        section("forecasts", "clock", "Forecast record", "Forecasts and baselines against what happened or was projected.",
                forecast_counts(card) + "\n" + table(data, "forecast", "Forecast checks, by model")),
        section("uncertainty", "chart", "Uncertainty", "Do the bands hold, and do the numerical choices matter?",
                '<p class="cmp-note">A wide interval passes a coverage check easily, so read each verdict with its interval.</p>\n'
                + table(data, "uncertainty", "Uncertainty checks, by model")),
        section("calibration", "target", "Not evidence of accuracy",
                "A model should match what it was fitted to.", calibration),
        section("short", "alert", "Where each model falls short", "Written from the rows above that failed, or that have no verdict.", falls_short(data)),
    ))
    return f"""<main id="top">
  <section class="hero model-hero">
    <div class="hero-inner">
      <h1 class="reveal page-title" style="--d:1">{TITLE}</h1>
      <p class="lede reveal" style="--d:2">The checks set in the evaluation rules, in one place: the model’s value, the benchmark, the rule and the verdict.</p>
    </div>
  </section>
  <div class="with-rail">
    <nav class="page-rail" aria-label="On this page">
      <p class="page-rail-title">On this page</p>
{rail}
    </nav>
    <div class="rail-main">
{sections}
    </div>
  </div>
</main>"""


def page(data: dict, card: dict) -> str:
    shell = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{TITLE} — PolicyEngine Macro</title>
<meta name="description" content="{esc(DESCRIPTION)}" />
<link rel="canonical" href="{ORIGIN}/evaluation" />
<meta property="og:title" content="{TITLE} — PolicyEngine Macro" />
<meta property="og:description" content="{esc(DESCRIPTION)}" />
<meta property="og:image" content="{ORIGIN}/assets/og-image.png" />
<link rel="icon" type="image/svg+xml" href="/assets/policyengine-mark.svg" />
<meta name="theme-color" content="#FFFFFF" />
<link rel="stylesheet" href="/vendor/fonts/fonts.css" />
<link rel="stylesheet" href="/vendor/ui-kit-tokens.css" />
<link rel="stylesheet" href="{site_nav.STYLE_HREF}" />
</head>
<body class="doc evaluation-page">
<a class="skip-link" href="#top">Skip to main content</a>
<header class="nav"></header>

{body(data, card)}
<footer class="foot foot-bar">
  <p class="footer-legal">© 2026 PolicyEngine</p>
  <nav class="footer-links" aria-label="PolicyEngine links">
  </nav>
</footer>
<script src="/reveal.js?v=9" defer></script>
</body>
</html>
"""
    return site_nav.render(PAGE, shell)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail if the committed page is stale")
    parser.add_argument("--sources", type=Path, default=SOURCES, help="another source folder, for tests")
    parser.add_argument("--out", type=Path, help="where to write; required with --sources")
    args = parser.parse_args(argv)
    fixtures = args.sources.resolve() != SOURCES.resolve()
    out_path = args.out or PAGE
    # Test numbers must never reach the live page.
    if fixtures and out_path.resolve() == PAGE.resolve():
        parser.error("--sources needs --out somewhere other than evaluation/index.html")
    try:
        data = load(args.sources, fixtures=fixtures)
    except EvaluationError as err:
        for line in str(err).splitlines():
            print(f"FAIL evaluation: {line}", file=sys.stderr)
        return 1
    out = page(data, json.loads(SCORECARD.read_text()))
    home_out = home(data) if out_path == PAGE and not fixtures else None
    if args.check:
        if not out_path.exists() or out_path.read_text() != out:
            print("FAIL evaluation/index.html is stale: run python3 evaluation/build.py", file=sys.stderr)
            return 1
        if home_out is not None and HOME.read_text() != home_out:
            print("FAIL the model board on index.html is stale: run python3 evaluation/build.py", file=sys.stderr)
            return 1
        print("OK — evaluation/index.html current")
        return 0
    out_path.write_text(out)
    if home_out is not None:
        HOME.write_text(home_out)
    print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
