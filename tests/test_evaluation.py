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


def judge(rule: dict, check: dict, role: str = "held_out"):
    spec = {"id": "x", "role": role, "rule": rule}
    return build.verdict(spec, build.loads(json.dumps(check)))


def point(value, target, quote="", **extra):
    return {"value": value, "benchmark": {"kind": "point", "value": target, "quote": quote}, **extra}


RANGE = {"type": "range"}
REL = {"type": "point", "tolerance": 0.1, "kind": "relative"}
ABS = {"type": "point", "tolerance": 0.05, "kind": "absolute"}
PRINTED = {"type": "printed_precision"}
SKILL = {"type": "skill", "rmse_ratio_below": 1.0, "q_below": 0.1}
COVERAGE = {"type": "coverage", "interval": "bootstrap 95%"}
AT_MOST = {"type": "at_most", "value": "the tolerance in the vendor test"}


# --- the page itself -------------------------------------------------------

def test_page_is_current():
    result = subprocess.run([sys.executable, str(HERE / "build.py"), "--check"],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_registry_is_one_the_page_can_judge():
    build.check_registry(json.loads((HERE / "registry.json").read_text()))


def test_no_fixture_can_be_a_live_source():
    for path in (HERE / "sources").glob("*.json"):
        assert "fixture" not in json.loads(path.read_text()), path.name


# --- rules -----------------------------------------------------------------

@pytest.mark.parametrize("value, low, high, want", [
    (0.5, 0.4, 0.6, "pass"), (0.4, 0.4, 0.6, "pass"), (0.6, 0.4, 0.6, "pass"),
    (0.39999, 0.4, 0.6, "fail"), (0.60001, 0.4, 0.6, "fail"),
    (-0.3, -0.2, -0.35, "pass"),  # a fall quoted from small to large
    (-0.06, -0.2, -0.35, "fail"), (0.3, -0.2, -0.35, "fail"),
    (0.5, 0.4, None, "none"),
])
def test_range(value, low, high, want):
    got = judge(RANGE, {"value": value, "benchmark": {"kind": "range", "low": low, "high": high}})
    assert got.result == want


@pytest.mark.parametrize("rule, value, target, want", [
    (REL, 1.1, 1.0, "pass"),  # exactly 10%: floats would call this a fail
    (REL, 0.9, 1.0, "pass"), (REL, 1.1001, 1.0, "fail"), (REL, 0.8999, 1.0, "fail"),
    (REL, -0.33, -0.3, "pass"), (REL, 0.3, -0.3, "fail"),
    (REL, 0.0, 0.0, "none"),
    (ABS, 0.45, 0.4, "pass"), (ABS, 0.35, 0.4, "pass"), (ABS, 0.4501, 0.4, "fail"),
    (ABS, 0.01, 0.0, "pass"),
])
def test_point(rule, value, target, want):
    assert judge(rule, point(value, target)).result == want


@pytest.mark.parametrize("value, target, quote, want", [
    (0.9824, 0.982, "", "pass"), (0.9815, 0.982, "", "pass"), (0.9825, 0.982, "", "fail"),
    (0.9814, 0.982, "", "fail"),
    # JSON holds 0.98 but the source prints 0.980: the third decimal counts.
    (0.9824, 0.98, "beta is 0.980", "fail"), (0.9804, 0.98, "beta is 0.980", "pass"),
    (0.9824, 0.98, "beta is 0.98", "pass"),
    (6.416, 6.416, "", "pass"), (14, 14, "", "pass"), (-0.126, -0.13, "", "pass"),
])
def test_printed_precision(value, target, quote, want):
    assert judge(PRINTED, point(value, target, quote)).result == want


@pytest.mark.parametrize("check, want", [
    ({"value": 0.9, "unit": "ratio", "q_value": 0.05}, "pass"),
    ({"value": 1.0, "unit": "ratio", "q_value": 0.05}, "fail"),
    ({"value": 0.9, "unit": "ratio", "q_value": 0.1}, "fail"),
    ({"value": 0, "unit": "of 64", "rmse_ratio": 0.9, "q_value": 0.36}, "fail"),
    ({"value": 0.9, "unit": "ratio"}, "none"),
    ({"value": 0, "unit": "of 64", "q_value": 0.01}, "none"),  # a count is not a ratio
])
def test_skill(check, want):
    assert judge(SKILL, check).result == want


@pytest.mark.parametrize("band, want", [
    ([0.63, 0.86], "fail"), ([0.8, 0.95], "pass"), ([0.9, 0.95], "pass"), ([0.8, 0.9], "pass"),
    (None, "none"),
])
def test_coverage(band, want):
    check = {"value": 0.766, "interval": band, "benchmark": {"kind": "nominal", "value": 0.9}}
    assert judge(COVERAGE, check).result == want


@pytest.mark.parametrize("value, limit, want", [
    (1.4e-8, 1e-6, "pass"), (1e-6, 1e-6, "pass"), (1.1e-6, 1e-6, "fail"), (1.4e-8, None, "none")])
def test_at_most_reads_the_limit_from_the_source(value, limit, want):
    check = {"value": value, "benchmark": {"kind": "nominal", "value": limit}}
    assert judge(AT_MOST, check).result == want


def test_at_most_also_takes_the_top_of_a_range():
    bench = {"kind": "range", "low": 0, "high": 1e-6}
    assert judge(AT_MOST, {"value": 2e-8, "benchmark": bench}).result == "pass"
    assert judge(AT_MOST, {"value": 2e-6, "benchmark": bench}).result == "fail"


@pytest.mark.parametrize("unit, short", [
    ("% of baseline real GDP", "%"), ("pp, annualised quarterly rate", "pp"), ("pp", "pp"),
    ("percentage points, annual CPI inflation", "pp"), ("ppm", ""), ("share", ""), ("", "")])
def test_long_units_are_shortened_beside_a_number(unit, short):
    assert build.short_unit(unit) == short


@pytest.mark.parametrize("rule", [RANGE, REL, PRINTED, COVERAGE, AT_MOST, SKILL])
def test_null_and_approx_rows_get_no_verdict(rule):
    bench = {"kind": "point", "value": 1, "low": 0, "high": 2}
    full = {"value": 1, "unit": "ratio", "q_value": 0.01, "interval": [0, 2], "benchmark": bench}
    assert judge(rule, full).result in ("pass", "fail")
    assert judge(rule, {**full, "value": None}).result == "none"
    assert judge(rule, {**full, "benchmark": {**bench, "approx": True}}).result == "none"


@pytest.mark.parametrize("rule", [RANGE, REL, PRINTED, COVERAGE, AT_MOST])
def test_a_row_without_a_benchmark_gets_no_verdict(rule):
    assert judge(rule, {"value": 1, "benchmark": {"kind": "none"}}).result == "none"
    assert judge(rule, {"value": 1}).result == "none"


@pytest.mark.parametrize("role", [r for r in build.ROLES if r != "held_out"])
def test_only_held_out_rows_get_a_verdict(role):
    got = judge(None, point(9, 1), role=role)
    assert got.result == "none" and got.reason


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
    (lambda d: d.pop("define-uk"), "define-uk: missing source"),
    (lambda d: _first(d).update(value="0.5"), "value is not a number"),
    (lambda d: _first(d).update(value=float("nan")), "NaN is not a number"),
    (lambda d: _first(d).update(value=None, note=""), "no reason in note"),
    (lambda d: _first(d).update(evidence={}), "no evidence path"),
    (lambda d: _first(d)["benchmark"].update(locator=""), "benchmark lacks locator"),
    (lambda d: _first(d)["benchmark"].update(kind="range"), "needs a point benchmark"),
    (lambda d: _first(d)["benchmark"].update(quote="word " * 16), "over 15 words"),
    (lambda d: _first(d)["benchmark"].update(url="javascript:alert(1)"), "not https"),
    (lambda d: _first(d, "coverage").update(interval=[0.9, 0.1]), "interval is not"),
])
def test_a_broken_source_stops_the_build(tmp_path, change, message):
    assert message in broken(tmp_path, change)


def test_a_source_edited_after_copying_stops_the_build(tmp_path):
    fixtures.write(tmp_path)
    path = tmp_path / "us-hank.json"
    path.write_text(path.read_text().replace("0.5", "0.6"))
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


def test_each_failed_row_has_a_sentence_and_no_other_row_does(data, built):
    failed = [r for m in data["models"] for r in m["rows"] if r["verdict"].result == "fail"]
    assert failed
    part = _section(built, "short")
    assert part.count("<li>") == len(failed)
    for row in failed:
        assert build.esc(build.shortfall(row)) in part


def test_evidence_links_carry_the_commit(built):
    links = re.findall(r'href="(https://github\.com/PolicyEngine/[a-z-]+-model/blob/[^"]+)"', built)
    assert links and all(f"/blob/{fixtures.COMMIT}/" in x for x in links)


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
    assert pull.pull(pull.FILES, {"define-uk": sha}, tmp_path, get=get) == []
    assert ("PolicyEngine/define-uk-model", sha) in asked
    assert ("PolicyEngine/us-hank-model", pull.pins()["us-hank"]) in asked
    assert len(build.load(tmp_path, fixtures=True)["models"]) == 5
    assert pull.pull(pull.FILES, {}, tmp_path, get=get, check=True) == []


def test_pull_writes_nothing_when_one_file_is_missing(tmp_path):
    def get(repo, commit, path):
        raise OSError("404")

    found = pull.pull(["us-hank", "define-uk"], {}, tmp_path / "sources", get=get)
    assert len(found) == 2 and "pass --commit define-uk" in found[1]
    assert not (tmp_path / "sources").exists()


def test_the_pipelines_that_rescore_also_rebuild_this_page():
    for path in ("data/refresh.py", ".github/workflows/nowcast-round.yml"):
        assert "evaluation/build.py" in (ROOT / path).read_text(), path
