#!/usr/bin/env python3
"""Generate /evaluation from the registry and the model repositories' files.

    python3 evaluation/build.py           write evaluation/index.html
    python3 evaluation/build.py --check   fail if the committed page is stale

``registry.json`` fixes the checks, their roles and the pass rules (see
README.md). ``sources/<model_id>.json`` are byte copies of each model
repository's evaluation file, made by ``pull_sources.py``, which records the
commit and sha256 of each in ``sources/MANIFEST.json``. This script works out
every verdict; the model repositories supply values and benchmarks only.

It stops, and writes nothing, when a source is missing, does not match its
checksum, holds an id the registry does not know, leaves one out, or gives a
check a different role. The page is an index: model pages, /models/compare and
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
    "standard shocks and later outturns: every check, its benchmark, its rule and the verdict."
)

ROLES = ("held_out", "calibration_target", "by_construction", "regression_pin",
         "internal_check", "figure_read")
SECTIONS = ("replication", "shock_response", "forecast", "uncertainty", "calibration")
RULES = ("range", "point", "printed_precision", "skill", "coverage", "at_most")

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
    "define-uk": ("DEFINE-UK", "/define", "Calibrated to UK national accounts, with parameters "
                  "and outside paths from the model’s manual."),
}
NOT_COVERED = (("PolicyEngine microsimulation", "/pe/validation"), ("OG-UK", "/olg/validation"))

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


def printed_decimals(benchmark: dict) -> int:
    """Decimal places the source prints. JSON written by a program drops
    trailing zeros (0.980 becomes 0.98), which would loosen the rule, so the
    quote is read too and the longer form of the same number counts."""
    value = benchmark["value"]
    places = [max(0, -value.as_tuple().exponent)]
    for token in re.findall(r"[-−]?\d*\.?\d+", benchmark.get("quote") or ""):
        number = Decimal(token.replace("−", "-"))
        if abs(number) == abs(value):
            places.append(max(0, -number.as_tuple().exponent))
    return max(places)


# --- verdicts --------------------------------------------------------------

def verdict(spec: dict, check: dict) -> Verdict:
    """The registry's rule applied to one held-out row."""
    if spec["role"] != "held_out":
        return Verdict("none", ROLE_WORDS[spec["role"]])
    rule = spec["rule"]
    kind = rule["type"]
    value = check.get("value")
    bench = check.get("benchmark") or {}
    if value is None:
        return Verdict("none", "not computed")
    if bench.get("approx"):
        return Verdict("none", "benchmark not confirmed at its source")
    if kind == "skill":
        ratio, q = skill_numbers(check)
        if ratio is None or q is None:
            return Verdict("none", "the file does not give both an error ratio and a q value")
        limits = Decimal(str(rule["rmse_ratio_below"])), Decimal(str(rule["q_below"]))
        return Verdict("pass" if ratio < limits[0] and q < limits[1] else "fail")
    if bench.get("kind", "none") == "none":
        return Verdict("none", "no benchmark")
    if kind == "range":
        ends = bench.get("low"), bench.get("high")
        if None in ends:
            return Verdict("none", "the benchmark range has only one end")
        return Verdict("pass" if min(ends) <= value <= max(ends) else "fail")
    target = limit(bench) if kind == "at_most" else bench.get("value")
    if target is None:
        return Verdict("none", "no benchmark value")
    if kind == "point":
        allowed = Decimal(str(rule["tolerance"]))
        if rule["kind"] == "relative":
            if target == 0:
                return Verdict("none", "a relative gap from zero is undefined")
            allowed *= abs(target)
        return Verdict("pass" if abs(value - target) <= allowed else "fail")
    if kind == "printed_precision":
        step = Decimal(1).scaleb(-printed_decimals(bench))
        return Verdict("pass" if value.quantize(step, ROUND_HALF_UP) == target else "fail")
    if kind == "coverage":
        band = check.get("interval")
        if not band:
            return Verdict("none", "no bootstrap interval")
        return Verdict("pass" if band[0] <= target <= band[1] else "fail")
    if kind == "at_most":
        return Verdict("pass" if value <= target else "fail")
    raise EvaluationError(f"{spec['id']}: unknown rule {kind}")


def limit(bench: dict):
    """The ceiling for an at_most rule: a single value, or the top of a range."""
    return bench["value"] if bench.get("value") is not None else bench.get("high")


def skill_numbers(check: dict):
    """(error ratio, q value). ``value`` is taken as the ratio only when its
    unit says so: a count such as "0 of 64" would otherwise pass as 0 < 1."""
    ratio = check.get("rmse_ratio")
    if ratio is None and "ratio" in (check.get("unit") or "").lower():
        ratio = check.get("value")
    return ratio, check.get("q_value")


# --- contract --------------------------------------------------------------

def _benchmark_problems(spec: dict, check: dict) -> list[str]:
    bench = check.get("benchmark")
    if bench is None:
        return []
    out = []
    kind = bench.get("kind", "none")
    if kind not in ("point", "range", "nominal", "none"):
        out.append(f"unknown benchmark kind {kind!r}")
    for key in ("value", "low", "high"):
        if bench.get(key) is not None and not is_num(bench[key]):
            out.append(f"benchmark.{key} is not a number")
    if len((bench.get("quote") or "").split()) > 15:
        out.append("quote is over 15 words")
    if bench.get("url") and not str(bench["url"]).startswith("https://"):
        out.append("benchmark url is not https")
    rule = (spec["rule"] or {}).get("type")
    expected = {"range": "range", "point": "point", "printed_precision": "point"}.get(rule)
    if expected and kind != "none":
        if kind != expected:
            out.append(f"a {rule} rule needs a {expected} benchmark, not {kind}")
        # A benchmark counts only when somebody opened the source and found it.
        if not bench.get("approx"):
            missing = [k for k in ("source", "locator", "url", "quote", "opened") if not bench.get(k)]
            if missing:
                out.append(f"benchmark lacks {', '.join(missing)}; set approx: true if it was not found")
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


def load(sources: Path = SOURCES, registry_path: Path = REGISTRY, fixtures: bool = False) -> dict:
    """Registry, sources and verdicts, checked. Raises EvaluationError."""
    registry = json.loads(registry_path.read_text())
    check_registry(registry)
    manifest_path = sources / "MANIFEST.json"
    manifest = json.loads(manifest_path.read_text())["sources"] if manifest_path.exists() else {}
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


def benchmark_words(check: dict) -> str:
    bench = check.get("benchmark") or {}
    unit = check.get("unit") or ""
    if bench.get("low") is not None and bench.get("high") is not None:
        low, high = sorted((bench["low"], bench["high"]))
        return f"{num(low)} to {with_unit(high, unit)}"
    if bench.get("value") is not None:
        return with_unit(bench["value"], unit)
    return ""


def signed(x: Decimal, unit: str = "") -> str:
    return ("+" if x > 0 else "") + with_unit(x, unit)


def gap_words(spec: dict, check: dict) -> str:
    """Distance from the benchmark, or "" where a gap has no meaning."""
    value, unit = check.get("value"), check.get("unit") or ""
    bench = check.get("benchmark") or {}
    kind = (spec["rule"] or {}).get("type")
    if not is_num(value) or kind == "skill":
        return ""
    low, high, target = bench.get("low"), bench.get("high"), bench.get("value")
    if kind == "at_most":
        top = limit(bench)
        if top is None:
            return ""
        return "Within the limit" if value <= top else f"{with_unit(value - top, unit)} over"
    if low is not None and high is not None:
        low, high = sorted((low, high))
        if low <= value <= high:
            return "Inside"
        return f"{with_unit(low - value, unit)} below" if value < low else f"{with_unit(value - high, unit)} above"
    if target is None:
        return ""
    text = signed(value - target, unit)
    if target != 0 and (spec["rule"] or {}).get("kind") == "relative":
        text += f" ({signed((100 * (value - target) / abs(target)).quantize(Decimal("0.1"), ROUND_HALF_UP), '%')})"
    return text


def rule_words(spec: dict) -> str:
    rule = spec["rule"]
    if rule is None:
        return "No rule"
    kind = rule["type"]
    if kind == "range":
        return "Inside the published range"
    if kind == "point":
        size = Decimal(str(rule["tolerance"]))
        return (f"Within {num((100 * size).normalize())}% of the benchmark" if rule["kind"] == "relative"
                else f"Within {num(size)} of the benchmark")
    if kind == "printed_precision":
        return "Rounds to the printed number"
    if kind == "skill":
        return f"Error ratio below {num(Decimal(str(rule['rmse_ratio_below'])))} and q below {num(Decimal(str(rule['q_below'])))}"
    if kind == "coverage":
        return "Nominal level inside the bootstrap 95% interval"
    return "At most the limit in the model’s own test"


VERDICT_WORDS = {"pass": "Pass", "fail": "Fail", "none": "No verdict"}


def shortfall(row: dict) -> str:
    """One plain sentence for a failed row."""
    spec, check = row["spec"], row["check"]
    label, kind = spec["label"], spec["rule"]["type"]
    value = value_words(check["value"], check.get("unit") or "")
    if long_unit(check.get("unit")) and kind not in ("skill", "coverage"):
        unit = long_unit(check["unit"])
        # "0.06% of GDP" and "0.2 pp, annual rate", but "1.03 (GDP per pound spent)".
        value = num(check["value"]) + (unit if unit.startswith("%") else f" {unit}" if short_unit(unit) else f" ({unit})")
    bench = benchmark_words(check)
    source = (check.get("benchmark") or {}).get("source")
    where = f" ({source})" if source else ""
    if kind == "range":
        return f"{label}: the model gives {value}, outside the published range of {bench}{where}."
    if kind == "point":
        return f"{label}: the model gives {value} against a published {bench}{where}. The rule is: {rule_words(spec).lower()}."
    if kind == "printed_precision":
        return f"{label}: the model gives {value}, which does not round to the printed {bench}{where}."
    if kind == "coverage":
        low, high = check["interval"]
        return (f"{label}: the share is {value} against a nominal {bench}. "
                f"The 95% interval, {num(low)} to {num(high)}, does not include it.")
    if kind == "skill":
        ratio, q = skill_numbers(check)
        return (f"{label}: the error ratio is {num(ratio)} and the q value {num(q)}. "
                "This does not show an improvement on a random walk with drift.")
    return f"{label}: the gap is {value}, over the limit of {bench}."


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


def strip(data: dict) -> str:
    cards = []
    for model in data["models"]:
        name, href, fitted = MODELS[model["id"]]
        n = tally(model)
        cards.append(
            f'<li class="ev-model" id="model-{model["id"]}">'
            f'<h3>{site_nav.icon(site_nav.MODEL_ICONS[model["id"]], 18)}'
            f'{link(href + "/validation", esc(name))}</h3>'
            f'<dl class="ev-tally"><div><dt>Passes</dt><dd>{n["pass"]}</dd></div>'
            f'<div><dt>Fails</dt><dd>{n["fail"]}</dd></div>'
            f'<div><dt>No verdict</dt><dd>{n["none"]}</dd></div></dl>'
            f'<p class="ev-fitted">{esc(fitted)}</p></li>'
        )
    return f'<ul class="ev-strip">{"".join(cards)}</ul>'


def benchmark_cell(check: dict) -> str:
    bench = check.get("benchmark") or {}
    words = benchmark_words(check)
    out = f'<span class="cmp-num">{esc(words)}</span>' if words else ""
    if bench.get("source"):
        where = esc(bench.get("locator") or ("source" if bench.get("url") else ""))
        if bench.get("url"):
            where = link(bench["url"], where + '<span class="visually-hidden"> of ' + esc(bench["source"]) + "</span>")
        out += f'<span class="ev-sub">{esc(bench["source"])}{", " if where else ""}{where}</span>'
    if bench.get("approx"):
        out += '<span class="ev-sub"><strong>Approximate:</strong> not confirmed at its source.</span>'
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


def value_cell(check: dict) -> str:
    unit = check.get("unit") or ""
    value = check.get("value")
    css = "cmp-num" if is_num(value) else "ev-text"
    out = f'<span class="{css}">{esc(value_words(value, unit))}</span>'
    if check.get("interval"):
        low, high = check["interval"]
        out += f'<span class="ev-sub">Interval {num(low)} to {with_unit(high, unit)}</span>'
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
            if check.get("note"):  # a missing value's reason stays in view; other notes open on click
                note = (f'<span class="cmp-why">{esc(check["note"])}</span>' if check.get("value") is None else
                        f'<details class="ev-quote"><summary>Note<span class="visually-hidden"> on {esc(spec["label"])}</span></summary>{esc(check["note"])}</details>')
            cells = [value_cell(check), benchmark_cell(check)]
            if judged:
                gap = gap_words(spec, check)
                reason = f'<span class="cmp-why">{esc(result.reason[:1].upper() + result.reason[1:])}</span>' if result.reason else ""
                cells += [esc(gap) if gap else '<span class="cmp-na">n/a</span>',
                          esc(rule_words(spec)),
                          f'<strong class="ev-verdict ev-{result.result}">{VERDICT_WORDS[result.result]}</strong>{reason}']
            else:
                words = ROLE_WORDS.get(spec["role"], "")
                cells.append(esc(words[:1].upper() + words[1:]))
            cells.append(evidence_cell(model, check))
            tds = "".join(f'<td data-label="{esc(h)}">{c}</td>' for h, c in zip(heads[1:], cells))
            out.append(f'<tr class="cmp-row" id="{model["id"]}-{spec["id"]}"><th scope="row" data-label="Check">'
                       f'{esc(spec["label"])}{note}</th>{tds}</tr>')
        bodies.append("<tbody>\n" + "\n".join(out) + "\n</tbody>")
    head = "".join(f'<th scope="col">{h}</th>' for h in heads)
    return (
        '<div class="table-scroll cmp-scroll">\n<table class="cmp-table ev-table" data-stack="no">\n'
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


def falls_short(data: dict) -> str:
    out = []
    for model in data["models"]:
        name, href, _ = MODELS[model["id"]]
        failed = [r for r in model["rows"] if r["verdict"].result == "fail"]
        open_rows = [r for r in model["rows"]
                     if r["spec"]["role"] == "held_out" and r["verdict"].result == "none"]
        body = (f'<ul>{"".join(f"<li>{esc(shortfall(r))}</li>" for r in failed)}</ul>' if failed else
                "<p>No held-out check here failed. That covers these checks only.</p>")
        if open_rows:
            body += "<p>No verdict yet on: " + esc("; ".join(
                f'{r["spec"]["label"]} ({r["verdict"].reason})' for r in open_rows)) + ".</p>"
        out.append(f'<div class="ev-short"><h3>{esc(name)}</h3>{body}'
                   f'<p>{link(href + "/validation#" + LIMITS.get(model["id"], "caveats"), f"Known limits of {esc(name)}")}</p></div>')
    return "\n".join(out)


LIMITS = {"define-uk": "ceiling"}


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
    rules = (f'<p class="callout callout-neutral" id="rules"><strong>The rules came after most of the results.</strong> '
             f'They were set on {set_on}, with most values already known, so they are not pre-registered. '
             f'{link(REPO_BLOB + "/README.md", "Read the rules")}. There is no overall score.</p>\n')
    calibration = site_nav.expander(
        "list", "Calibrated or true by construction", "These rows are shown for completeness and get no verdict",
        table(data, "calibration", "Checks the models were fitted to or that hold by construction", judged=False))
    sections = "\n".join((
        section("models", "layers", "Held-out checks by model",
                "Checks not used to build or tune the model. Models are in site order, not ranked.",
                banner + rules + strip(data) + f'<p class="cmp-note">Not covered here: {others}. The rules set no checks for them yet.</p>'),
        section("replication", "book", "Replication of the source",
                "Does the model reproduce the paper or program it comes from?",
                table(data, "replication", "Replication checks, by model")),
        section("shocks", "scale", "Response to standard shocks",
                "Each response against a published benchmark for the same kind of shock.",
                table(data, "shock_response", "Shock-response checks, by model")
                + f'<p class="cmp-note">{link("/models/compare", "Same question, every model")} puts one shock to all the models at once.</p>'),
        section("forecasts", "clock", "Forecast record", "Forecasts and baselines against what happened or was projected.",
                forecast_counts(card) + "\n" + table(data, "forecast", "Forecast checks, by model")),
        section("uncertainty", "chart", "Uncertainty", "Do the bands hold, and do the numerical choices matter?",
                table(data, "uncertainty", "Uncertainty checks, by model")),
        section("calibration", "target", "Not evidence of accuracy",
                "A model should match what it was fitted to.", calibration),
        section("short", "alert", "Where each model falls short", "Written from the failed rows above.", falls_short(data)),
    ))
    return f"""<main id="top">
  <section class="hero model-hero">
    <div class="hero-inner">
      <h1 class="reveal page-title" style="--d:1">{TITLE}</h1>
      <p class="lede reveal" style="--d:2">Every check on the macro models in one place: the model’s value, the benchmark, the rule and the verdict.</p>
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
    if args.check:
        if not out_path.exists() or out_path.read_text() != out:
            print("FAIL evaluation/index.html is stale: run python3 evaluation/build.py", file=sys.stderr)
            return 1
        print("OK — evaluation/index.html current")
        return 0
    out_path.write_text(out)
    print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
