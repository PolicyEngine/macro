"""High-risk website claims that must stay aligned with runtime contracts."""

from pathlib import Path
import csv
import json
import re


ROOT = Path(__file__).resolve().parents[2]


def _read(path: str) -> str:
    return (ROOT / path).read_text()


def test_svar_site_uses_runtime_estimation_endpoint():
    """The published estimation endpoint must match the one the server actually
    estimates on.

    Derived from ``_SVAR_EST_END`` rather than hardcoded: the point of this
    guard is to catch the site drifting away from the runtime, and a literal
    makes it fail on the refresh it is supposed to permit while still missing
    drift in the other direction."""
    from policyengine_macro.core import _SVAR_EST_END

    # The model table moved to its own /models tab in r5.
    pages = _read("svar/index.html") + _read("models/index.html")
    assert f"estimated through {_SVAR_EST_END}" in pages

    # No other quarter may be presented as the estimation endpoint.
    stale = {
        q
        for q in re.findall(r"estimat\w*\s+(?:through|to)\s+(\d{4}Q[1-4])", pages)
        if q != _SVAR_EST_END
    }
    assert not stale, f"site quotes stale estimation endpoint(s): {sorted(stale)}"


def test_og_is_not_labelled_as_us_model():
    # /papers was retired; /models is now the hub listing every model and paper.
    pages = "".join(
        _read(path)
        for path in (
            "index.html",
            "models/index.html",
        )
    )
    assert "psl-og · UK + US" not in pages


def test_site_does_not_promise_obr_borrowing_output():
    pages = _read("index.html") + _read("models/index.html") + ""
    assert "growth and borrowing" not in pages
    assert "borrowing after" not in pages


def test_obr_site_uses_declared_household_costing_injection_point():
    # The OBR pages are now a hub (/obr) with subpages; the injection-point
    # disclosure lives on the code page.
    pages = _read("obr/index.html") + _read("obr/code/index.html")
    assert "HHDI_ADDFACTOR" in pages
    assert "Corporation-tax channel unstable" not in pages
    assert "corporation-tax scenarios are excluded" not in pages


def test_connect_page_matches_current_clients_and_switches_both_views():
    page = _read("connect/index.html")
    assert "eligible ChatGPT web plan" in page
    assert "Settings → Apps → Advanced Settings" in page
    assert "For Codex CLI" in page
    assert 'document.querySelectorAll("[data-for]")' in page


def test_mobile_css_does_not_hide_document_overflow():
    css = _read("style.css")
    body = css.split("body {", 1)[1].split("}", 1)[0]
    assert "overflow-x: hidden" not in body
    # The two-row 112px mobile header (#70) was replaced by a single
    # --nav-h band whose view tabs scroll inside themselves (DESIGN.md §2.4,
    # §3.1). The intent is unchanged: the header never pushes the page wider
    # and every sticky offset follows the header's real height.
    assert re.search(r"--nav-h:\s*\d+px", css)
    nav = css.split("\n.nav {", 1)[1].split("}", 1)[0]
    assert "height: var(--nav-h)" in nav
    links = css.split("\n.nav-links {", 1)[1].split("}", 1)[0]
    assert "overflow-x: auto" in links
    assert "top: var(--nav-h)" in css
    assert not re.search(r"top:\s*(112|129|172)px", css)
    assert "min-height: 44px" in css


def test_current_boe_forecast_starts_after_latest_complete_data_edge():
    payload = json.loads(_read("papers/boe-svar/figures/current_forecast.json"))
    assert payload["data_edge"] == "2026Q3"
    assert payload["forecast_start"] == "2026Q4"
    assert list(payload["forecast"])[0] == "2026Q4"
    assert list(payload["forecast"])[-1] == "2029Q4"
    assert "2026Q4 to 2029Q4" in _read("index.html")
    # The live chart is an archived round, reshaped, never a new unarchived run.
    round_file = ROOT / "forecasts/rounds" / payload["source_round"] / "boe-svar.json"
    assert json.loads(round_file.read_text())["forecast"] == payload["forecast"]
    assert "frozen 2024Q2 validation experiment" in _read("svar/index.html")


def test_current_obr_outlook_uses_latest_official_efo_window():
    rows = list(
        csv.DictReader((ROOT / "papers/obr-macro/figures/current_outlook.csv").open())
    )
    assert rows[0]["quarter"] == "2026Q1"
    assert rows[-1]["quarter"] == "2031Q1"
    page = _read("obr/index.html") + _read("obr/validation/index.html")
    assert "October 2026 EFO" in page
    assert "October 2026 detailed forecast tables at obr-macroeconomic-model" in page


def test_frozen_validation_vintages_are_not_relabelled_as_current_forecasts():
    # /validation was folded into per-model validation subpages.
    assert "frozen 2024Q2 data edge" in _read("svar/validation/index.html")
    assert "only the outturn backtest retains November 2025" in _read(
        "obr/validation/index.html"
    )


def test_validation_and_paper_landings_lead_with_current_uk_vintages():
    validation = _read("obr/validation/index.html")
    assert "anchored baseline vs October 2026 EFO" in validation
    assert "Current October 2026 EFO baseline" in validation
    assert "anchored baseline vs November 2025 EFO" not in validation

    obr_paper = _read("papers/obr-macro/index.html")
    assert "October 2026 EFO baseline" in obr_paper
    assert "March 2026 EFO baseline" not in obr_paper
    boe_paper = _read("papers/boe-svar/index.html")
    assert "Forecast in the paper:</strong> data through" in boe_paper
    assert "2026Q2&ndash;2029Q2" in boe_paper


def test_paper_landings_publish_the_page_count_of_the_pdf_they_link():
    """Pin the published page count against a rebuild that changes it.

    Renamed from ``..._match_embedded_pdfs``: this never opens a PDF. It pins
    the landing page against the constants below, so it catches the case that
    actually happens -- a paper is rebuilt, its length changes, and the "N
    pages" line beside the download link is not updated. Both are needed
    together, and the second is the one people forget.

    All four papers moved in the same review round: frb-us 36 -> 38 (the
    tracking-invariant retraction and the corrected pegged multipliers),
    pe-microsim 23 -> 25 (ready-reckoner provenance) which was not covered here
    at all, obr-macro 36 -> 40 (the refreshed scorecard, the lever scorecard
    and the anchored-fit dependency) and boe-svar 30 -> 33 (the corrected FEVD
    statistic and the multiplicity result).

    define-uk joined at 28 pages, filling the one gap in the suite: it was the
    only model without a working paper. Its /models card has been repointed
    from /reports/define-uk-replication to /papers/define-uk, so every paper
    is linked from the hub again and the exemption that recorded the gap is
    gone.

    6 Nov 2026: the round-5 corrections rebuilt every paper. frb-us 38 -> 39
    (sourced CBO and Coenen et al. fiscal benchmarks), obr-macro 40 -> 42
    (profits, CGIPS and convergence corrections; 41 was already committed
    without the landing being updated) and define-uk 28 -> 29 (the withdrawn
    multiplier caveat; likewise already 29 on disk).

    18 Nov 2026: define-uk 29 -> 30 (the multiplier section now headlines
    2.25 from the 2027 policy start, with the horizon profile, the reinstated
    IMF comparator and three November run-record rows).

    18 Nov 2026 (review): define-uk 30 -> 31 (the clean-room section now
    records the whole model registered and solved with milestone 2 not
    passed, as the model repository does, plus two run-record rows).

    24 Dec 2026: define-uk 31 -> 32 (one more run-record row and the internal-check
    wording for the clean-room gaps).

    28 Dec 2026: define-uk left the list with the model's pages.

    24 Dec 2026 (numbers audit): boe-svar 33 -> 35 (rebuilt on the current run,
    with a note on which runs the older charts come from).
    """
    expected = {
        "obr-macro": 42,
        "boe-svar": 35,
        "frb-us": 39,
        "psl-og": 34,
        "pe-microsim": 25,
    }
    # The /papers listing was retired; each landing carries its own
    # "slug · … · N pages" line, and /models links every paper landing.
    hub = _read("models/index.html")
    for slug, pages in expected.items():
        landing = _read(f"papers/{slug}/index.html")
        assert re.search(rf"{re.escape(slug)} · [^<]* · {pages} pages", landing)
        assert f'href="/papers/{slug}"' in hub


MODEL_PAGES = {
    "pe-microsim": "pe",
    "obr-macro": "obr",
    "boe-svar": "svar",
    "frb-us": "frb-us",
    "us-hank": "us-hank",
    "og-uk": "olg",
}
MODEL_CARD_ORDER = [
    "Answers", "Inputs", "Outputs", "Horizon", "Data", "Uncertainty",
    "Access", "Runtime", "Joins the microsimulation", "Status", "Cannot answer",
]


def _model_card(page: str) -> str:
    html = _read(f"{page}/index.html")
    section = re.search(r'<section id="card"[^>]*>(.*?)</section>', html, re.S)
    assert section, f"{page}: no model card section"
    card = re.search(r'<dl class="model-card">(.*?)</dl>', section.group(1), re.S)
    assert card, f"{page}: no dl.model-card in #card"
    return card.group(1)


def test_frbus_paper_landing_quotes_the_current_results():
    """The "What moved since" line gives the pinned run's multiplier and
    unemployment peak, so it must follow the evaluation source file."""
    source = json.loads(_read("evaluation/sources/frb-us.json"))
    value = {check["id"]: check["value"] for check in source["checks"]}
    # The page's run starts in 2026Q3; the scored one starts in 2020Q1, like
    # the Board's, and its note gives the 2026Q3 figure.
    note = next(c["note"] for c in source["checks"] if c["id"] == "tightening_100bp_unemployment")
    unemployment = float(re.search(r"From 2026Q3 this model gives ([\d.]+) ", note).group(1))
    page = _read("papers/frb-us/index.html")
    moved = re.search(r"What moved since\..*?</li>", page, re.S).group(0)
    assert (
        f"multiplier is {value['purchases_multiplier_ramey']:.2f} (paper" in moved
        and f"unemployment peak +{unemployment:.2f}pp (paper" in moved
    )


def test_model_cards_quote_the_capability_registry():
    """Every model Overview carries one model card (DESIGN.md §4.13): the same
    markup and field order on all six, a Status row that quotes the
    registry verbatim, and a Horizon row that quotes it, so the card cannot
    drift from capabilities.py silently."""
    from policyengine_macro.capabilities import MODELS

    for model, page in MODEL_PAGES.items():
        card = _model_card(page)
        rows = dict(re.findall(r"<dt>([^<]+)</dt><dd>(.*?)</dd>", card))
        labels = re.findall(r"<dt>([^<]+)</dt>", card)
        assert labels == [f for f in MODEL_CARD_ORDER if f in labels], (
            f"{page}: model card fields out of order: {labels}"
        )
        for field in ("Answers", "Inputs", "Outputs", "Horizon", "Access", "Status", "Cannot answer"):
            assert field in rows, f"{page}: model card has no {field} row"
        status = MODELS[model]["status"].lower()
        assert rows["Status"].lower() == status, f"{page}: Status does not quote the registry"
        horizon = MODELS[model]["horizon"].lower()
        if page not in ("pe", "obr", "svar"):
            # US-agent cards extend the registry horizon in prose; the
            # registry's own words must still lead the row.
            horizon = horizon.split(";")[0]
        value = rows["Horizon"].lower().replace("&ndash;", "-")
        assert horizon in value, f"{page}: Horizon does not quote the registry {horizon!r}"


def test_trust_cards_quote_the_quality_registry():
    """Every model Validation tab carries the trust card: one row per
    MODEL_QUALITY dimension, with the registry's level."""
    from policyengine_macro.capabilities import MODEL_QUALITY

    dims = [
        "implementation_fidelity", "predictive_validation",
        "identification_robustness", "policy_counterfactual_validity",
        "uncertainty_calibration", "vintage_reproducibility",
    ]
    for model, page in MODEL_PAGES.items():
        html = _read(f"{page}/validation/index.html")
        card = re.search(r'<div class="table-scroll trust-card">(.*?)</table>', html, re.S)
        assert card, f"{page}/validation: no trust card"
        levels = re.findall(r'<td><span class="chip">([^<]+)</span></td>', card.group(1))
        want = [MODEL_QUALITY[model][d]["level"].replace("_", " ") for d in dims]
        assert levels == want, f"{page}/validation: trust levels {levels} != registry {want}"
