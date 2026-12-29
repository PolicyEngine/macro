"""The /evaluation page, its rules and the copied sources behind it."""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "evaluation"


def _module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


build = _module("evaluation_build", HERE / "build.py")
pull = _module("evaluation_pull", HERE / "pull_sources.py")
fixtures = _module("evaluation_fixtures", ROOT / "tests" / "evaluation_fixtures.py")
CARD = json.loads((ROOT / "forecasts" / "scorecard.json").read_text())


def judge(rule: dict, value, bench: dict, role: str = "held_out", interval=None, approx=False, **spec):
    """The verdict for one row; numbers go through the page's own JSON reader."""
    full = build.loads(json.dumps({"id": "x", "role": role, "rule": rule, "benchmark": bench, **spec}))
    check = build.loads(json.dumps({"value": value, "interval": interval, "benchmark": {**bench, "approx": approx}}))
    return build.verdict(full, check)


RANGE = {"type": "range"}
REL = {"type": "point", "tolerance": 0.1, "kind": "relative"}
ABS = {"type": "point", "tolerance": 0.05, "kind": "absolute"}
PRINTED = {"type": "printed_precision"}
COVERAGE = {"type": "coverage", "interval": "bootstrap 95%"}
AT_LEAST = {"type": "at_least", "description": "count of made-up things"}
# (rule, a value that passes, its benchmark)
PASSING = [(RANGE, 0.5, {"low": 0.4, "high": 0.6}), (REL, 1, {"value": 1}), (ABS, 1, {"value": 1}),
           (PRINTED, 0.976, {"value": 0.976, "printed": "0.976"}), (COVERAGE, 0.9, {"value": 0.9}),
           (AT_LEAST, 32, {"value": 32})]


# --- the page itself -------------------------------------------------------

def test_page_is_current():
    result = subprocess.run([sys.executable, str(HERE / "build.py"), "--check"],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_registry_is_one_the_page_can_judge():
    registry = build.loads((HERE / "registry.json").read_text())
    build.check_registry(registry)
    held = [c for c in registry["checks"] if c["role"] == "held_out"]
    assert len(held) == 25  # 29 until DEFINE-UK's four left with the model (28 December 2026)
    # 17 since #309 gave the three FRB/US tightening rows a no-verdict reason;
    # 20 with the checks added on 25 December 2026 (five rows, two without one);
    # 23 since the tightening rows are scored from 2020Q1 (26 December 2026);
    # 19 without DEFINE-UK's four; 21 since the authors' code settled two
    # US HANK rows (28 December 2026); 18 since three BoE SVAR rows lost theirs
    # (29 December 2026: a doubtful legend, and a rule a zero-error forecast fails).
    assert sum(not c.get("no_verdict_reason") for c in held) == 18


def test_no_fixture_can_be_a_live_source():
    for path in (HERE / "sources").glob("*.json"):
        assert "fixture" not in json.loads(path.read_text()), path.name


# --- rules -----------------------------------------------------------------

@pytest.mark.parametrize("value, low, high, want", [
    (0.5, 0.4, 0.6, "pass"), (0.4, 0.4, 0.6, "pass"), (0.6, 0.4, 0.6, "pass"),
    (0.39999, 0.4, 0.6, "fail"), (0.60001, 0.4, 0.6, "fail"),
    (-0.3, -0.35, -0.2, "pass"), (-0.35, -0.35, -0.2, "pass"), (-0.2, -0.35, -0.2, "pass"),
    (-0.0575, -0.35, -0.2, "fail"), (0.3, -0.35, -0.2, "fail"),
])
def test_range_includes_its_ends(value, low, high, want):
    assert judge(RANGE, value, {"low": low, "high": high}).result == want


@pytest.mark.parametrize("rule, value, target, want", [
    (REL, 1.1, 1.0, "pass"),  # exactly 10%: floats would call this a fail
    (REL, 0.9, 1.0, "pass"), (REL, 1.1001, 1.0, "fail"), (REL, 0.8999, 1.0, "fail"),
    (REL, -0.33, -0.3, "pass"), (REL, 0.3, -0.3, "fail"),
    (ABS, 0.45, 0.4, "pass"), (ABS, 0.35, 0.4, "pass"), (ABS, 0.4501, 0.4, "fail"),
    (ABS, -0.01, 0.02, "fail"),  # close, but the signs disagree
    (ABS, 0.0, 0.02, "pass"),  # zero has no sign to disagree with
    (REL, 0.2758, 0.2189, "fail"), (REL, 393.18, 407.32, "pass"),  # FRB/US unemployment, and a 3.5% gap
])
def test_point(rule, value, target, want):
    assert judge(rule, value, {"value": target}).result == want


@pytest.mark.parametrize("value, printed, want", [
    (0.9762739, "0.976", "pass"), (0.9764, "0.976", "pass"), (0.9755, "0.976", "pass"),
    (0.9765, "0.976", "fail"), (0.9754, "0.976", "fail"),
    (0.9804, "0.980", "pass"), (0.9824, "0.980", "fail"), (0.9824, "0.98", "pass"),  # printed zeros count
    (-0.125, "-0.13", "pass"), (-0.125, "-0.12", "fail"),  # half goes away from zero
    (14.4, "14", "pass"),
])
def test_printed_precision(value, printed, want):
    assert judge(PRINTED, value, {"value": float(printed), "printed": printed}).result == want


@pytest.mark.parametrize("band, want", [
    ([0.6316, 0.8641], "fail"), ([0.8, 0.95], "pass"), ([0.9, 0.95], "pass"), ([0.8, 0.9], "pass"),
    ([0.91, 0.95], "fail"), (None, "none"),
])
def test_coverage_includes_its_ends(band, want):
    assert judge(COVERAGE, 0.766, {"value": 0.9}, interval=band).result == want


@pytest.mark.parametrize("value, want", [(0, "fail"), (31, "fail"), (32, "pass"), (64, "pass")])
def test_at_least(value, want):
    assert judge(AT_LEAST, value, {"value": 32}).result == want


@pytest.mark.parametrize("rule, value, bench", PASSING)
def test_null_approx_and_registry_reasons_give_no_verdict(rule, value, bench):
    band = [0, 2]
    assert judge(rule, value, bench, interval=band).result == "pass"
    assert judge(rule, None, bench, interval=band).result == "none"
    assert judge(rule, value, bench, interval=band, approx=True).result == "none"
    got = judge(rule, value, bench, interval=band, no_verdict_reason="Not like for like.")
    assert (got.result, got.reason) == ("none", "Not like for like")


@pytest.mark.parametrize("role", [r for r in build.ROLES if r != "held_out"])
def test_only_held_out_rows_get_a_verdict(role):
    got = judge(None, 9, {"value": 1}, role=role)
    assert got.result == "none" and got.reason


@pytest.mark.parametrize("change", [
    lambda c: c.pop("benchmark"), lambda c: c["benchmark"].pop("source"),
    lambda c: c["benchmark"].pop("value"), lambda c: c["rule"].pop("tolerance"),
    lambda c: c["rule"].update(type="made_up"), lambda c: c.update(role="internal_check"),
])
def test_a_registry_row_without_what_its_rule_needs_is_refused(change):
    registry = build.loads((HERE / "registry.json").read_text())
    change(next(c for c in registry["checks"] if (c["rule"] or {}).get("type") == "point"))
    with pytest.raises(build.EvaluationError):
        build.check_registry(registry)


# --- contract --------------------------------------------------------------

def broken(tmp_path, change):
    docs = fixtures.documents()
    change(docs)
    with pytest.raises(build.EvaluationError) as err:
        build.load(fixtures.write(tmp_path, docs), fixtures=True)
    return str(err.value)


def _first(docs, rule="point"):
    ids = {(c["model_id"], c["id"]) for c in json.loads((HERE / "registry.json").read_text())["checks"]
           if (c["rule"] or {}).get("type") == rule}
    return next(c for m, d in docs.items() for c in d["checks"]
                if (m, c["id"]) in ids and c["value"] is not None and not c["benchmark"].get("approx"))


@pytest.mark.parametrize("change, message", [
    (lambda d: d["us-hank"]["checks"].append({"id": "made_up", "role": "held_out"}), "unknown id"),
    (lambda d: d["us-hank"]["checks"][0].update(role="internal_check"), "the registry says 'held_out'"),
    (lambda d: d["us-hank"]["checks"].pop(), "steady_state_targets: missing"),
    (lambda d: d["us-hank"]["checks"].append(d["us-hank"]["checks"][0]), "listed twice"),
    (lambda d: d["us-hank"].update(model_id="frb-us"), "model_id is"),
    (lambda d: d["us-hank"].update(schema=2), "schema is 2"),
    (lambda d: d.pop("frb-us"), "frb-us: missing source"),
    (lambda d: _first(d).update(value="0.5"), "value is not a number"),
    (lambda d: _first(d).update(value=float("nan")), "NaN is not a number"),
    (lambda d: _first(d).update(value=None, note=""), "no reason in note"),
    (lambda d: _first(d).update(evidence={}), "no evidence path"),
    (lambda d: _first(d)["benchmark"].update(value=0.1), "benchmark.value is 0.1, the registry says"),
    (lambda d: _first(d, "range")["benchmark"].pop("low"), "benchmark.low is None, the registry says"),
    (lambda d: _first(d)["benchmark"].update(quote="word " * 16), "over 15 words"),
    (lambda d: _first(d)["benchmark"].update(url="javascript:alert(1)"), "not https"),
    (lambda d: _first(d, "coverage").update(interval=[0.9, 0.1]), "interval is not"),
    (lambda d: _first(d, "coverage").update(interval=None), "needs its bootstrap interval"),
])
def test_a_broken_source_stops_the_build(tmp_path, change, message):
    assert message in broken(tmp_path, change)


def test_a_source_edited_after_copying_stops_the_build(tmp_path):
    fixtures.write(tmp_path)
    path = tmp_path / "us-hank.json"
    path.write_text(path.read_text().replace("0.976", "0.977"))
    with pytest.raises(build.EvaluationError, match="sha256"):
        build.load(tmp_path, fixtures=True)


def test_fixtures_are_refused_as_live_sources(tmp_path):
    with pytest.raises(build.EvaluationError, match="test fixture"):
        build.load(fixtures.write(tmp_path))


def test_test_sources_cannot_be_written_to_the_live_page(tmp_path):
    fixtures.write(tmp_path)
    with pytest.raises(SystemExit):
        build.main(["--sources", str(tmp_path)])


# --- rendering, from fixtures ----------------------------------------------

@pytest.fixture(scope="module")
def data(tmp_path_factory):
    return build.load(fixtures.write(tmp_path_factory.mktemp("sources")), fixtures=True)


@pytest.fixture(scope="module")
def built(data):
    return build.page(data, CARD)


def _section(source: str, sid: str) -> str:
    return re.search(rf'<section class="band band-wide" id="{sid}">.*?</section>', source, re.S).group(0)


def test_every_registry_check_has_one_row(data, built):
    for spec in data["registry"]["checks"]:
        assert built.count(f'id="{spec["model_id"]}-{spec["id"]}"') == 1


def test_calibration_rows_are_collapsed_and_carry_no_verdict(built):
    part = _section(built, "calibration")
    assert '<details class="xp">' in part and "ev-verdict" not in part


def test_strip_counts_only_held_out_rows(data):
    for model in data["models"]:
        held = [r for r in model["rows"] if r["spec"]["role"] == "held_out"]
        assert sum(build.tally(model).values()) == len(held)


def test_each_failed_row_has_a_sentence(data, built):
    failed = [r for m in data["models"] for r in m["rows"] if r["verdict"].result == "fail"]
    assert failed
    held = [r for m in data["models"] for r in m["rows"] if r["spec"]["role"] == "held_out"]
    part = _section(built, "short")
    assert part.count("<li>") == len(failed) + sum(r["verdict"].result == "none" for r in held)
    for row in failed:
        assert build.esc(build.shortfall(row)) in part


def _real_row(model_id: str, cid: str, value, unit: str = "", approx: bool = False) -> dict:
    registry = build.loads((HERE / "registry.json").read_text())
    spec = next(c for c in registry["checks"] if (c["model_id"], c["id"]) == (model_id, cid))
    check = build.loads(json.dumps({"value": value, "unit": unit, "benchmark": {"approx": approx}}))
    return {"spec": spec, "check": check, "verdict": build.verdict(spec, check)}


def test_a_row_off_its_benchmark_without_a_verdict_is_still_named():
    row = _real_row("us-hank", "mpc_500_quarterly", 0.104)
    assert row["verdict"].result == "none" and build.misses_rule(row)
    model = {"id": "us-hank", "rows": [row]}
    text = build.falls_short({"models": [model]})
    assert "0.104" in text and "0.046 below" in text and "0.15 to 0.25" in text
    assert "No verdict:" in text and 'href="/us-hank/validation"' in text
    assert "failed" not in text.lower()
    near = _real_row("us-hank", "impact_consumption_paper", 0.8643, approx=True)
    assert near["verdict"].result == "none" and not build.misses_rule(near)


def test_a_row_without_a_verdict_does_not_read_as_a_pass(data, built):
    seen = 0
    for model in data["models"]:
        for row in model["rows"]:
            if row["spec"]["role"] != "held_out" or row["verdict"].result != "none":
                continue
            seen += 1
            part = built.split(f'id="{model["id"]}-{row["spec"]["id"]}"')[1].split("</tr>")[0]
            for cell in ("Gap", "Rule"):
                words = part.split(f'data-label="{cell}"')[1].split("</td>")[0]
                assert not re.search("Inside|Reached|Within", words), (row["spec"]["id"], cell)
    assert seen


def test_strip_says_which_section_the_passes_come_from():
    rows = [{"spec": {"section": s}, "verdict": build.Verdict("pass")} for s in ("replication", "replication")]
    assert build.pass_sections({"rows": rows}) == "both replication of the source"
    rows.append({"spec": {"section": "uncertainty"}, "verdict": build.Verdict("pass")})
    assert build.pass_sections({"rows": rows}) == "2 replication of the source, 1 uncertainty"
    rows.append({"spec": {"section": "uncertainty"}, "verdict": build.Verdict("fail")})
    assert build.pass_sections({"rows": rows}) == "2 replication of the source, 1 uncertainty"


def test_variance_share_intervals_are_named_as_posterior_bands(data, built):
    specs = {(r["spec"]["model_id"], r["spec"]["id"]) for m in data["models"] for r in m["rows"]}
    assert set(build.INTERVAL_WORDS) <= specs
    spec = {"model_id": "boe-svar", "id": "fevd_global_share_uk_gdp", "rule": ABS}
    check = build.loads(json.dumps({"value": 0.368, "interval": [0.134, 0.63], "unit": "share"}))
    assert "90% posterior band 0.134 to 0.63" in build.value_cell(spec, check)


def test_scrolling_tables_can_be_reached_and_are_named(built):
    boxes = re.findall(r'<div class="table-scroll[^>]*>', built)
    assert boxes and all('tabindex="0" role="region" aria-label="' in b for b in boxes)


@pytest.mark.parametrize("text, message", [
    ("{", "not valid JSON"), ("[]", 'no "sources" object'), ('{"schema": 1}', 'no "sources" object'),
    ('{"sources": {"us-hank": {"repo": "x", "path": "y"}}}', "us-hank lacks commit, sha256"),
    ('{"sources": {"us-hank": null}}', "us-hank lacks repo"),
])
def test_a_malformed_manifest_says_what_is_wrong(tmp_path, text, message):
    fixtures.write(tmp_path)
    (tmp_path / "MANIFEST.json").write_text(text)
    with pytest.raises(build.EvaluationError, match=message):
        build.load(tmp_path, fixtures=True)


def test_evidence_links_carry_the_commit(built):
    links = re.findall(r'href="(https://github\.com/PolicyEngine/[a-z-]+-model/blob/[^"]+)"', built)
    assert links and all(f"/blob/{fixtures.COMMIT}/" in x for x in links)


def test_coverage_verdicts_show_their_interval(data, built):
    for model in data["models"]:
        for row in model["rows"]:
            if (row["spec"]["rule"] or {}).get("type") == "coverage" and row["verdict"].result != "none":
                part = built.split(f'id="{model["id"]}-{row["spec"]["id"]}"')[1].split("</tr>")[0]
                assert "95% interval" in part.split('data-label="Verdict"')[1]


def test_our_own_tolerances_and_thresholds_are_labelled_as_ours(data, built):
    """A source gives a number. How close is close enough is our choice, and the row says so."""
    labels = {"point": "the tolerance is ours, not the source's", "coverage": "our rule",
              "at_least": "We chose both the 32 and the 0.05"}
    seen = set()
    for model in data["models"]:
        for row in model["rows"]:
            spec = row["spec"]
            kind = (spec["rule"] or {}).get("type")
            if kind not in labels:
                continue
            assert labels[kind] in build.rule_words(spec), spec["id"]
            if row["verdict"].result != "none":
                part = built.split(f'id="{model["id"]}-{spec["id"]}"')[1].split("</tr>")[0]
                cell = part.split('data-label="Rule"')[1].split("</td>")[0]
                assert build.esc(labels[kind]) in cell, spec["id"]
                seen.add(kind)
            if kind == "at_least":
                assert spec["benchmark"]["value"] == 32 and "below 0.05" in spec["rule"]["description"]
    # No "at_least" row has a verdict since 29 December 2026; its wording is still checked above.
    assert seen == {"point", "coverage"}


def test_registry_reasons_and_sources_are_on_the_page(data, built):
    for spec in data["registry"]["checks"]:
        if spec["role"] == "held_out":
            assert build.esc(spec["benchmark"]["source"]) in built
            assert build.esc((spec.get("no_verdict_reason") or "").rstrip(".")) in built


def test_page_says_when_the_rules_were_set_and_flags_test_data(built):
    assert "24 December 2026" in built and "not pre-registered" in built
    assert "Test data." in built


def test_source_text_is_escaped(tmp_path):
    docs = fixtures.documents()
    docs["us-hank"]["checks"][0]["note"] = "<script>alert(1)</script>"
    out = build.page(build.load(fixtures.write(tmp_path, docs), fixtures=True), CARD)
    assert "<script>alert(1)" not in out


def test_long_notes_open_on_click_but_a_missing_value_says_why_in_view(built):
    assert 'class="cmp-why">Made-up reason it was not computed.' in built
    assert 'class="cmp-why">Made-up number.' not in built and "</summary>Made-up number." in built


def test_the_gap_between_percentages_is_in_points():
    spec = {"rule": {"type": "range"}, "benchmark": build.loads('{"low": -0.35, "high": -0.2}')}
    assert build.gap_words(spec, {"value": Decimal("-0.05"), "unit": "% of GDP"}) == "0.15pp above"


@pytest.mark.parametrize("unit, short", [
    ("% of baseline real GDP", "%"), ("pp, annualised quarterly rate", "pp"), ("pp", "pp"),
    ("percentage points, annual CPI inflation", "pp"), ("ppm", ""), ("share", ""), ("", "")])
def test_long_units_are_shortened_beside_a_number(unit, short):
    assert build.short_unit(unit) == short


@pytest.mark.parametrize("text, want", [
    ("0.90", "0.90"), ("0.766", "0.766"), ("-0.06", "−0.06"), ("1.4e-8", "1.4 × 10⁻⁸"),
    ("0.123456", "0.1235"), ("0.0", "0"), ("12345", "12,345"), ("14", "14")])
def test_numbers_as_printed(text, want):
    assert build.num(Decimal(text)) == want


# --- copying ---------------------------------------------------------------

def test_pins_cover_every_model_the_project_pins():
    assert set(pull.pins()) == {"obr-macro", "boe-svar", "frb-us", "us-hank"}
    assert set(pull.FILES) == set(build.MODELS)


def test_pull_records_commit_and_checksum_and_the_build_accepts_it(tmp_path):
    docs = fixtures.documents()
    by_repo = {pull.FILES[m][0]: json.dumps(d).encode() for m, d in docs.items()}
    asked = []

    def get(repo, commit, path):
        asked.append((repo, commit))
        return by_repo[repo]

    sha = "a" * 40
    assert pull.pull(pull.FILES, {"frb-us": sha}, tmp_path, get=get) == []
    assert ("PolicyEngine/us-frb-model", sha) in asked
    assert ("PolicyEngine/us-hank-model", pull.pins()["us-hank"]) in asked
    assert len(build.load(tmp_path, fixtures=True)["models"]) == 4
    assert pull.pull(pull.FILES, {}, tmp_path, get=get, check=True) == []


def test_pull_writes_nothing_when_one_file_is_missing(tmp_path, monkeypatch):
    monkeypatch.setitem(pull.FILES, "unpinned", ("PolicyEngine/unpinned", "results/evaluation.json"))

    def get(repo, commit, path):
        raise OSError("404")

    found = pull.pull(["us-hank", "unpinned"], {}, tmp_path / "sources", get=get)
    assert len(found) == 2 and "pass --commit unpinned" in found[1]
    assert not (tmp_path / "sources").exists()


def test_the_pipelines_that_rescore_also_rebuild_this_page():
    for path in ("data/refresh.py", ".github/workflows/nowcast-round.yml"):
        assert "evaluation/build.py" in (ROOT / path).read_text(), path
