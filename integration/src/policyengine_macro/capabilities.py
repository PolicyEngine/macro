"""Authoritative capability registry for routing and status surfaces.

This deliberately records capabilities, not model-level marketing badges. A
model can be production-ready for one use and inappropriate for another.
"""

from __future__ import annotations

import warnings
from copy import deepcopy


MODELS = {
    "pe-microsim": {
        "display_name": "PolicyEngine tax-benefit microsimulation",
        "source_url": "https://github.com/PolicyEngine/policyengine",
        "package": "policyengine",
        "model_class": "microsimulation",
        "geography": ["uk", "us"],
        "question_types": ["household", "population", "policy_reform"],
        "inputs": ["household data", "population data", "parameter reform"],
        "outputs": ["taxes", "benefits", "net_income", "revenue", "distribution"],
        "cannot_answer": ["GDP", "inflation", "interest rates", "macro feedback"],
        "horizon": "single policy year",
        "access": ["hosted", "CLI", "Python"],
        "runtime": "sub-second household; minutes population",
        "uncertainty": "none for household arithmetic; survey/calibration uncertainty for population estimates",
        "status": (
            "exact for implemented rules (household arithmetic); population "
            "estimates add survey error"
        ),
        "data_vintage": "country package and dataset dependent; recorded per run",
    },
    "og+microsim": {
        "site_id": "psl-og+microsim",
        "display_name": "OG-UK overlay dynamic scoring (og+microsim)",
        "source_url": "https://github.com/PolicyEngine/macro",
        "package": "policyengine-macro",
        "model_class": "olg-ge overlay on microsimulation",
        "geography": ["uk"],
        "question_types": ["dynamic_scoring", "policy_reform"],
        "inputs": ["parameter reform", "optional pre-computed OG payload"],
        "outputs": ["revenue (dynamic)", "distribution", "distribution under GE feedback"],
        "cannot_answer": [
            "transition paths (steady-state factor applied flat)",
            "price-level effects (the OG model is real)",
            "distributional incidence of effective-labour changes (reported, not allocated)",
        ],
        "horizon": "one policy year under long-run steady-state assumptions",
        "access": ["CLI", "Python"],
        "runtime": "two OG steady-state solves (baseline cached; tens of minutes, not formally timed) + one microsim run",
        "uncertainty": "none quantified; steady-state comparative statics",
        "status": (
            "experimental; local-only (oguk excluded from the hosted image), "
            "and until PSLmodels/OG-UK#68 the OG solve needs its own "
            "environment — use the two-step --og-payload pipeline"
        ),
        "data_vintage": "PolicyEngine dataset + OG-UK packaged calibration inputs",
    },
    "obr-macro": {
        "display_name": "OBR macroeconometric emulator",
        "source_url": "https://github.com/PolicyEngine/obr-macroeconomic-model",
        "package": "obr-macro-model",
        "model_class": "macroeconometric",
        "geography": ["uk"],
        "question_types": ["economic_shock", "translated_policy_scenario"],
        "inputs": ["curated model-variable shock", "reviewed reform translation"],
        "outputs": ["gdp", "consumption", "investment", "labelled borrowing change (direct shocks)"],
        "cannot_answer": ["arbitrary statutory reform incidence", "full borrowing effects (receipts do not respond to the economy)"],
        "horizon": "quarterly, typically 3-5 years",
        "access": ["hosted", "CLI", "Python"],
        "runtime": "about one to five minutes for a raw shock on the hosted server; over ten minutes for a translated reform scenario on the default five-year window",
        "uncertainty": "not comprehensive",
        "status": (
            "anchored to the October 2026 EFO, not validated as a forecaster; "
            "predictive and policy checks weak"
        ),
        "data_vintage": "October 2026 EFO baseline",
    },
    "boe-svar": {
        "display_name": "Bank of England structural VAR replication",
        "source_url": "https://github.com/PolicyEngine/boe-var-model",
        "package": "boe_var",
        "model_class": "structural VAR",
        "geography": ["uk"],
        "question_types": ["forecast", "economic_diagnosis"],
        "inputs": ["packaged quarterly macroeconomic data"],
        "outputs": ["GDP forecast", "inflation forecast", "identified shocks", "uncertainty ranges"],
        "cannot_answer": ["statutory policy reform effects"],
        "horizon": "quarterly short-run forecast",
        "access": ["hosted forecast and latest shocks", "CLI", "Python package for wider analysis"],
        "runtime": "seconds per estimation and identification run",
        "uncertainty": "posterior 68% and 90% intervals",
        "status": (
            "partial replication of Brignone and Piffer (2025): global share "
            "of GDP variance about 5pp below the paper, just outside the 5pp "
            "evaluation rule; global share of CPI variance within 1pp of it, "
            "with a wide band; domestic CPI share about 14pp short; no forecast "
            "skill against a drifting random walk"
        ),
        "estimation_sample": "1992Q1-2025Q3",
        "data_edge": "2026Q3",
        "data_vintage": "2026Q3 conditioning data; estimation ends 2025Q3",
    },
    "frb-us": {
        "display_name": "Federal Reserve FRB-US implementation",
        "source_url": "https://github.com/PolicyEngine/us-frb-model",
        "package": "frbus",
        "model_class": "macroeconometric",
        "geography": ["us"],
        "question_types": ["economic_shock"],
        "inputs": ["reviewed FRB-US add-factor shock"],
        "outputs": ["GDP", "unemployment", "inflation", "prices", "federal funds rate"],
        "cannot_answer": ["PolicyEngine reforms", "model-consistent-expectations scenarios"],
        "horizon": "quarterly",
        "access": ["hosted raw shocks", "CLI with editable model checkout", "Python"],
        "runtime": "about 3 seconds cold; under a second warm",
        "uncertainty": "not comprehensive",
        "status": (
            "replicates the Fed's pyfrbus (1.0.0 and 1.1.1) on one 100bp "
            "funds-rate shock, within a 1e-6 tolerance; a solver check, not a "
            "test of the economics"
        ),
        "data_vintage": "LONGBASE file from the installed frbus package",
    },
    "us-hank": {
        "display_name": "US two-asset HANK (Auclert-Bardóczy-Rognlie-Straub 2021)",
        "source_url": "https://github.com/PolicyEngine/us-hank-model",
        "package": "us-hank-model",
        "model_class": "heterogeneous-agent New Keynesian (sequence-space)",
        "geography": ["us"],
        "question_types": ["economic_shock"],
        "inputs": ["stylized shock (kind, size, persistence)"],
        "outputs": ["gdp", "consumption", "investment", "inflation", "policy_rate", "real_rate"],
        "cannot_answer": [
            "forecasts (IRFs around a calibrated steady state, not a forecaster)",
            "detailed tax reforms (only monetary/fiscal-spending/productivity instruments; the labor tax is endogenous)",
            "PolicyEngine reforms",
            "nonlinear or state-dependent dynamics (responses are first-order)",
        ],
        "horizon": "quarterly impulse responses, typically 5 years",
        "access": ["hosted stylized shocks", "CLI", "Python"],
        "runtime": "about 10 seconds cold on a laptop (steady state plus Jacobian, then cached); instant warm",
        "uncertainty": "none quantified; deterministic linear IRFs",
        "status": (
            # us-hank-model docs/VALIDATION.md: the solved steady-state
            # parameters are validated (Table B.III, phi after a convention
            # conversion) and so is one IRF magnitude, impact consumption
            # after the paper's monetary shock (Fig. 7a, within about 2%,
            # tests/test_published_magnitude.py). No other magnitude is, and
            # the by-wealth split is an accounting allocation
            # (distributional.py), not a solved response.
            "partial replication of Auclert et al. (2021): six of seven "
            "solved parameters match directly and the seventh (vphi) after "
            "a wage-markup convention conversion; "
            "steady-state targets are inputs; shock signs are tested; one "
            "published magnitude (impact consumption after a monetary shock, "
            "units inferred) is matched within about 2%, the others are not "
            "checked; not a forecaster; distributional outputs "
            "are steady-state statistics and an MPC-proportional split of "
            "the aggregate"
        ),
        "data_vintage": "Auclert-Bardóczy-Rognlie-Straub (2021) calibration",
    },
    "og-uk": {
        # The website calls this model psl-og — the PSL brand, which is what
        # every model page, the papers directory and site_contract.PUBLIC_MODELS
        # use. The registry key stays og-uk because it is the public
        # MCP/CLI contract (score["model"], `--model og`) and is asserted in
        # the integration tests. Anything rendering a model name for a reader
        # must use site_id, or the site ends up calling one model four things.
        "site_id": "psl-og",
        "display_name": "OG-UK overlapping generations model",
        "source_url": "https://github.com/PSLmodels/OG-UK",
        "package": "oguk",
        "model_class": "overlapping-generations general equilibrium",
        "geography": ["uk"],
        "question_types": ["policy_reform", "structural_change"],
        "inputs": ["PolicyEngine parameter reform", "calibration parameters"],
        "outputs": ["GDP", "work", "saving", "capital", "wages", "interest rates", "debt"],
        "cannot_answer": ["short-run forecast", "fast hosted custom scenario"],
        "horizon": "long-run steady state; package also supports transition paths",
        "access": ["local CLI steady state", "Python package"],
        "runtime": "a steady-state solve takes many minutes and transition paths far longer (not timed)",
        "uncertainty": "sensitivity analysis not yet comprehensive",
        "status": "calibrated; no outcome benchmark; research prototype",
        "data_vintage": "OG-UK packaged calibration inputs",
    },
    "define-uk": {
        "display_name": "DEFINE-UK ecological stock-flow consistent model",
        "source_url": "https://github.com/PolicyEngine/define-uk-model",
        "package": "define-uk-model",
        "model_class": "ecological stock-flow consistent (E-SFC)",
        "geography": ["uk"],
        "question_types": ["climate_policy_scenario"],
        "inputs": ["curated scenario name from the upstream scenario set"],
        "outputs": ["scenario deltas vs baseline: real GDP, emissions, unemployment, real consumption"],
        "cannot_answer": [
            "reform scoring (no statute mapping; score_reform refuses it)",
            "forecasts or baseline levels (deltas only — the baseline is not validated against outturns)",
        ],
        "horizon": "annual scenario deltas, 2027-2040 (from the policy start)",
        "access": [
            "local CLI scenarios", "Python package",
            "microsim incidence overlay (define_scenario_incidence, "
            "experimental; hosted with a define_payload of locally "
            "produced deltas)",
        ],
        "runtime": "instant from the cached upstream run; a fresh run needs local R (full notebook)",
        "uncertainty": "none quantified; deterministic scenario deltas from one calibration",
        "status": (
            "partial replication of the DEFINE-UK manual: four of "
            "Table 4's baseline macro rows (population, labour force, "
            "unemployment, growth) pass their gates, two by only 0.01pp (the "
            "2025 growth gate was set at that miss); trade shares, power and "
            "emissions diverge; scenario deltas gated on the pinned "
            "oracle run, the published scenario definitions, and two paper "
            "anchors (no numeric v1.1 scenario results are published); "
            "experimental; unlicensed upstream is never hosted, so hosted "
            "calls return run instructions"
        ),
        "data_vintage": "DEFINE-UK 1.1 upstream at pinned commit 846081a (April 2026 manual)",
    },
}

# Evidence is deliberately split into dimensions. A model can reproduce its
# reference software perfectly while still having limited independent evidence
# for forecasts or policy counterfactuals. These are categorical audit
# judgements, not a synthetic score that invites false precision.
QUALITY_LEVELS = {"strong", "moderate", "weak", "not_assessed", "not_applicable"}
QUALITY_DIMENSIONS = {
    "implementation_fidelity",
    "predictive_validation",
    "identification_robustness",
    "policy_counterfactual_validity",
    "uncertainty_calibration",
    "vintage_reproducibility",
}


def _quality(level: str, evidence: str, next_gate: str) -> dict:
    return {"level": level, "evidence": evidence, "next_gate": next_gate}


MODEL_QUALITY = {
    "obr-macro": {
        "implementation_fidelity": _quality(
            "moderate",
            "Anchored GDP/consumption reproduce the October 2026 EFO within 1%, "
            "but passthrough and inactive equations limit equation coverage.",
            "Exercise every published behavioural equation and eliminate or "
            "explicitly scope every inactive channel.",
        ),
        "predictive_validation": _quality(
            "weak",
            "Free-running GDP and consumption MAPE are 4.24% and 7.23% under "
            "the nominal-GDP pin (9 of 11 computed lines in band); the "
            "anchored fit is by construction.",
            "Pass rolling-origin historical-vintage tests against simple "
            "benchmarks and first-release outturns.",
        ),
        "identification_robustness": _quality(
            "not_applicable",
            "The model is an equation-based emulator rather than an identified "
            "structural-shock model.",
            "Keep this dimension explicitly not applicable.",
        ),
        "policy_counterfactual_validity": _quality(
            "weak",
            "One income-tax costing is independently compared with HMRC; trade, "
            "labour, prices and parts of household income remain constrained.",
            "Validate a frozen suite of fiscal shocks against independent "
            "official costings and published multiplier ranges.",
        ),
        "uncertainty_calibration": _quality(
            "weak",
            "Results are point scenarios without comprehensive uncertainty over "
            "add factors, closures or missing-input proxies.",
            "Publish sensitivity envelopes for judgement, closure and bridge "
            "assumptions.",
        ),
        "vintage_reproducibility": _quality(
            "moderate",
            "The live October 2026 baseline and November 2025 paper vintage are "
            "labelled, but a multi-vintage archive is not yet a test fixture.",
            "Archive source hashes and reproduce at least three historical EFO "
            "vintages end to end.",
        ),
    },
    "boe-svar": {
        "implementation_fidelity": _quality(
            "moderate",
            "Zero/sign restrictions and decomposition identities are tested on "
            "real data to numerical precision, but the paper's own results are "
            "only partly reproduced: two of its four variance shares miss the "
            "5pp evaluation rule (global shocks' share of UK GDP, UK shocks' "
            "share of UK CPI). World GDP and CPI are public proxies for "
            "unpublished Bank series.",
            "Bring all four variance shares within the evaluation rule without "
            "tuning to them, and keep all exact invariants hard-gated.",
        ),
        # Figures in the next two entries and in "uncertainty_calibration" are
        # filled by tools/svar_numbers.py from the model's results at the pin.
        "predictive_validation": _quality(
            "weak",
            "No demonstrated skill against a random walk with drift on any "
            "variable at any horizon. In the evaluation run, without Covid "
            "dummies, the grid runs 64 variable-by-horizon tests; adjusted "
            "together, the smallest Benjamini-Hochberg q is "
            "0.45. UK CPI comes closest (0.75 at h=1) and does not "
            "survive. The model looks strong against a driftless walk, but "
            "that benchmark forfeits the trend on a trending log level and "
            "is too weak to learn from. Under the published specification, with the dummies, "
            "UK GDP is level with naive rather than worse -- an "
            "improvement, not a win. Benchmarks, horizons and the "
            "multiplicity table are on the validation page.",
            "Score the predictive densities rather than point forecasts, "
            "report rolling interval coverage, and re-run once the estimation "
            "sample extends past the Covid dummies.",
        ),
        "identification_robustness": _quality(
            "moderate",
            "On the paper's own definition -- the posterior mean of the "
            "per-draw group share of TOTAL four-quarter-ahead variance -- UK "
            "GDP is 34.8% against ~40%, which misses the 5pp evaluation rule, "
            "and UK CPI is 49.5% against ~50%; the 68% bands are roughly "
            "+/-14pp and +/-18pp, wider than either gap. The domestic share "
            "of UK CPI is about 14pp short (25.7% against ~40%), and monetary "
            "policy explains 10.0% of UK GDP variance against about 20% read off the "
            "paper's figure. Proxy world aggregates remain a candidate "
            "explanation.",
            "Show conclusions across lag, prior, proxy-data and weighting grids "
            "with effective-sample-size diagnostics.",
        ),
        "policy_counterfactual_validity": _quality(
            "not_applicable",
            "The model diagnoses shocks and forecasts; it does not score statutory "
            "policy reforms.",
            "Continue to refuse reform-scoring requests.",
        ),
        "uncertainty_calibration": _quality(
            "moderate",
            "Posterior 68% and 90% intervals are produced. A 50-origin "
            "out-of-sample coverage study, without Covid dummies, finds they run narrow: the 90% band "
            "covers about 78% of outturns and the 68% band about 62%.",
            "Report rolling empirical coverage and proper predictive scores.",
        ),
        "vintage_reproducibility": _quality(
            "moderate",
            "The estimation sample and conditioning edge are recorded, while key "
            "internal Bank world aggregates require public proxies.",
            "Freeze input manifests and retain both real-time and revised vintages.",
        ),
    },
    "frb-us": {
        "implementation_fidelity": _quality(
            "strong",
            "Four like-for-like scenarios (monetary, fiscal egfe, tax trp, "
            "non-inertial Taylor) match the Fed's own pyfrbus at the "
            "reference solver's version-to-version noise floor. The baseline "
            "agreement with LONGBASE is excluded from this judgement: it is "
            "an add-factor identity that passes on randomly scrambled data.",
            "Extend like-for-like gates across further official demos, closures "
            "and recodes; add the MCE expectations path.",
        ),
        "predictive_validation": _quality(
            "not_assessed",
            "LONGBASE is an illustrative tracking baseline, not an official Fed "
            "forecast, and no historical forecast evaluation is published here.",
            "Run vintage-preserving pseudo-out-of-sample forecast evaluation.",
        ),
        "identification_robustness": _quality(
            "not_applicable",
            "FRB/US is a large behavioural equation model, not a structural VAR "
            "identified by sign or zero restrictions.",
            "Keep this dimension explicitly not applicable.",
        ),
        "policy_counterfactual_validity": _quality(
            "moderate",
            "Selected monetary and fiscal multipliers lie in published ranges, but "
            "the hosted tools expose only VAR expectations; the pinned package's "
            "cross-validated model-consistent expectations are not yet exposed.",
            "Expose the package's cross-validated model-consistent expectations "
            "in the hosted tools before "
            "forward-guidance or permanent-policy use.",
        ),
        "uncertainty_calibration": _quality(
            "weak",
            "A seeded joint historical-residual bootstrap now exists upstream, but "
            "the public run surface and published experiments remain deterministic.",
            "Review residual windows and closures, expose the stochastic surface, "
            "and publish coverage and convergence diagnostics.",
        ),
        "vintage_reproducibility": _quality(
            "moderate",
            "Model and LONGBASE archives are independently SHA-256 gated because "
            "the Board updates their pages and artifacts on separate schedules.",
            "Retain and test multiple historical model/data artifact pairs.",
        ),
    },
    "us-hank": {
        "implementation_fidelity": _quality(
            "moderate",
            "Built directly on the authors' sequence-jacobian toolkit at the "
            "paper's asset grids (nB=50, nA=70). The model repo's replication suite gates "
            "the seven Table B.III parameters (vphi after the wage-markup "
            "convention conversion), market clearing and shock-response signs "
            "against Econometrica 2021. Response magnitudes are not "
            "established: the paper states one, impact consumption after a "
            "-5pp Taylor-rule shock, as 1.46% in the working paper and 0.86% "
            "in Econometrica, and neither states its units. The model gives "
            "1.485% of consumption and 0.864% of output; each reading was "
            "picked because it matches. Every other IRF magnitude is a "
            "regression pin on this implementation.",
            "Settle the units of the paper's stated response from the "
            "authors' published data and programs, then gate magnitudes "
            "across all three shock kinds and both variants.",
        ),
        "predictive_validation": _quality(
            "not_applicable",
            "The model produces impulse responses around a calibrated steady "
            "state; it is not a forecaster and makes no predictive claims.",
            "Keep this dimension explicitly not applicable and continue to "
            "refuse forecast framing.",
        ),
        "identification_robustness": _quality(
            "not_applicable",
            "A calibrated structural model, not a VAR identified by sign or "
            "zero restrictions.",
            "Keep this dimension explicitly not applicable.",
        ),
        "policy_counterfactual_validity": _quality(
            "weak",
            "Stylized monetary/fiscal-spending/productivity shocks only; the "
            "labor tax is endogenous, so no detailed tax-reform "
            "counterfactuals exist, and responses are first-order.",
            "Validate the fiscal-spending multiplier and monetary responses "
            "against published HANK estimates before broader policy use.",
        ),
        "uncertainty_calibration": _quality(
            "weak",
            "Deterministic linear IRFs with no parameter or shock "
            "uncertainty; distributional outputs are first-order "
            "approximations from steady-state policies.",
            "Publish sensitivity of headline IRFs to key calibration "
            "parameters (sticky-price/wage slopes, MPC targets).",
        ),
        "vintage_reproducibility": _quality(
            "strong",
            "No data vintages: the calibration is the published paper's and "
            "is pinned in the package, so identical versions reproduce "
            "identical numbers exactly.",
            "Record the package version in every result (done via "
            "provenance) and keep the calibration frozen unless deliberately "
            "revised.",
        ),
    },
    "pe-microsim": {
        "implementation_fidelity": _quality(
            "strong",
            "Statutory rules are implemented and tested rule-by-rule in the "
            "policyengine-uk and policyengine-us packages, and a household "
            "result is exact arithmetic over those rules — no sampling, no "
            "weights, no estimated coefficients. A single case is hand-"
            "checkable end to end: £50,000 employment income gives a £12,570 "
            "personal allowance, £37,430 taxed at 20% = £7,486, NI at 8% = "
            "£2,994, net £39,520.",
            "Publish per-country statutory test coverage, so 'tested against "
            "statute' is a measured share rather than a description.",
        ),
        "predictive_validation": _quality(
            "not_applicable",
            "The model does not forecast. It evaluates statute on a given "
            "population for a given year, so there is no out-of-sample error "
            "to report and a forecast-skill score would be a category error.",
            "None. This dimension stays not_applicable by construction.",
        ),
        "identification_robustness": _quality(
            "not_applicable",
            "No structural shocks are identified; the model is an accounting "
            "evaluation of legislation, not an econometric identification.",
            "None.",
        ),
        "policy_counterfactual_validity": _quality(
            "moderate",
            "The static costing of a 1p basic-rate rise gives £6.55bn in "
            "2026-27, which is 5.1% BELOW HMRC's published ready reckoner at "
            "£6.9bn (and £7.01bn against £8.2bn in 2028-29, 14.6% below) -- "
            "not within its range, and the gap is reported rather than tuned "
            "away. The reckoner stops at 2028-29, so the £7.48bn this suite "
            "scores for 2030 has no year-matched counterpart. "
            "HMRC's income-tax reckoner is post-behavioural on administrative "
            "data and ours is static and survey-based, so this is one reform, "
            "one country, one tax, on a different basis: a benchmark and not "
            "a validation.",
            "Benchmark a US reform and a distributional result against an "
            "independent published costing.",
        ),
        "uncertainty_calibration": _quality(
            "weak",
            "The distinction is the model's central one and is stated "
            "honestly: household arithmetic carries no error distribution, "
            "while a population estimate is a weighted sum whose uncertainty "
            "sits entirely in the survey weights and imputed microdata. But "
            "that population uncertainty is never quantified — ScoreQuantity "
            "records 'not estimated in this result' — so a revenue total is "
            "published as a point with no interval.",
            "Produce replicate-weight or bootstrap intervals for population "
            "aggregates, so a costing carries a range.",
        ),
        "vintage_reproducibility": _quality(
            "moderate",
            "Household results reproduce for anyone from the pinned country "
            "packages. Population runs need the enhanced-FRS microdata, which "
            "is gated behind a HuggingFace token, so an outside reader cannot "
            "reproduce a revenue total independently. Every result records "
            "its dataset and package versions in provenance.",
            "Publish a reproducibility path for population aggregates that "
            "does not require gated microdata access.",
        ),
    },
    "og-uk": {
        "implementation_fidelity": _quality(
            "moderate",
            "Built on PSL's OG-Core, whose solver and household problem are "
            "maintained and tested upstream; the UK calibration is this "
            "project's. No independent check of the UK parameterisation "
            "against an outside implementation exists.",
            "Cross-check the UK calibration against an independent OLG "
            "implementation or the OG-Core reference results.",
        ),
        "predictive_validation": _quality(
            "not_applicable",
            "A long-run steady-state comparative static, not a forecast. "
            "cannot_answer names short-run forecasting explicitly.",
            "None.",
        ),
        "identification_robustness": _quality(
            "not_applicable",
            "No shocks are identified; behaviour comes from the calibrated "
            "lifecycle structure.",
            "None.",
        ),
        "policy_counterfactual_validity": _quality(
            "weak",
            "This is the model's defining limitation and the site says so: "
            "targets are met by construction and no independent outcome "
            "benchmark exists. A reform score is internally consistent with "
            "the calibration and cannot be checked against anything outside "
            "it.",
            "Identify any published OLG reform result for the UK to score "
            "against, or state permanently that none exists.",
        ),
        "uncertainty_calibration": _quality(
            "weak",
            "No interval is produced and sensitivity analysis is not "
            "comprehensive, so a steady-state result is a single number "
            "conditional on one parameterisation.",
            "Run and publish a sensitivity sweep over the elasticities the "
            "result is most exposed to.",
        ),
        "vintage_reproducibility": _quality(
            "weak",
            "Local-only: excluded from the hosted image because one steady-"
            "state solve exceeds the request timeout. Reproduction needs the "
            "gated enhanced-FRS microdata plus UN demographics fetched at "
            "runtime, and the baseline cache is in-process only, so nothing "
            "persists between runs.",
            "Cache the demographic and microdata inputs so a solve is "
            "reproducible from committed artifacts.",
        ),
    },
    "og+microsim": {
        "implementation_fidelity": _quality(
            "moderate",
            "The overlay itself is small and tested — a steady-state factor "
            "applied to a microsimulation run, with the ratio-not-level "
            "invariant and bounds enforced. Its fidelity is bounded by "
            "og-uk's, since the factor comes from there.",
            "Inherit og-uk's calibration cross-check.",
        ),
        "predictive_validation": _quality(
            "not_applicable",
            "Not a forecast: one policy year under long-run steady-state "
            "assumptions.",
            "None.",
        ),
        "identification_robustness": _quality(
            "not_applicable",
            "No identification step.",
            "None.",
        ),
        "policy_counterfactual_validity": _quality(
            "weak",
            "Inherits og-uk's no-ground-truth problem and adds an "
            "approximation of its own: the steady-state factor is applied "
            "flat, so no transition path is represented, and the "
            "distributional incidence of effective-labour changes is reported "
            "rather than allocated.",
            "Score the overlay against a transition-path run to measure what "
            "the flat factor costs.",
        ),
        "uncertainty_calibration": _quality(
            "weak",
            "No interval on either leg: the OG factor is a point comparative "
            "static and the microsimulation aggregate carries unquantified "
            "survey uncertainty.",
            "Quantify the microsimulation leg first; the OG leg needs a "
            "sensitivity sweep.",
        ),
        "vintage_reproducibility": _quality(
            "weak",
            "Local-only and two-step: it needs an og-uk solve in its own "
            "environment and a --og-payload handoff, so a single command does "
            "not reproduce a result.",
            "Single-command reproduction once the OG environment constraint "
            "is resolved upstream.",
        ),
    },
    "define-uk": {
        "implementation_fidelity": _quality(
            "moderate",
            "The upstream R code runs unmodified at pinned commit 846081a and "
            "four of the manual's Table 4 macro rows (population, labour "
            "force, unemployment, growth) replicate within stated tolerances, "
            "2025 growth only because its gate was set at that miss; trade "
            "shares, power and emissions diverge. The clean-room Python reimplementation registers "
            "every printed equation (§3.1-§3.4.7) and solves the whole model "
            "quarter by quarter. Its baseline nominal GDP is up to 0.195% "
            "from the upstream run, real GDP up to 0.068% and emissions up to "
            "0.48%, with world demand growth fitted to the run; with the "
            "manual's printed rate the gaps are 3.396%, 1.315% and 1.19%. The "
            "gate is 0.2% on both GDP measures. The fitted figures are inside "
            "it on an internal check, not a held-out pass, because the "
            "equation forms come from the run they are compared with; the "
            "printed-rate ones are outside. Milestone 2 stays open. It "
            "does not reproduce the published run's response to green "
            "investment, so it is not used for any served number: those come "
            "from the cached upstream run "
            "(https://github.com/PolicyEngine/define-uk-model/blob/"
            "93698e48e44151a5f1598e6ec564619f967a6b77/VALIDATION.md). Where the outputs follow a different form from the manual "
            "as printed, the form is recovered from the outputs alone "
            "(empirical.py) rather than absorbed into a tolerance.",
            "Settle milestone 2 (the upstream baseline within 0.2% on GDP) and "
            "reproduce the run's response to green investment.",
        ),
        "predictive_validation": _quality(
            "not_applicable",
            "Explicitly not a forecaster: cannot_answer names forecasts and "
            "baseline levels, and the manual itself says the baseline should "
            "not be seen as a prediction.",
            "None.",
        ),
        "identification_robustness": _quality(
            "not_applicable",
            "Scenario deltas from a deterministic stock-flow consistent "
            "system; nothing is identified statistically.",
            "None.",
        ),
        "policy_counterfactual_validity": _quality(
            "weak",
            "No numeric v1.1 scenario results are published anywhere, so a "
            "published-figure replication is impossible — the ceiling, not an "
            "omission. What is checkable is checked: every scenario toggles "
            "exactly its published policy switches, and two coarse anchors "
            "from the open 2023 vintage hold.",
            "Reopens if the authors publish scenario tables or the paper "
            "becomes accessible.",
        ),
        "uncertainty_calibration": _quality(
            "weak",
            "Deterministic deltas from one calibration, with no interval and "
            "no sensitivity sweep.",
            "Sweep the parameters the scenario deltas are most exposed to.",
        ),
        "vintage_reproducibility": _quality(
            "weak",
            "The baseline sits far from outturns — 2025 growth 4.66% against "
            "an ONS 1.31%, 2024 emissions 401.5 against 373 MtCO2e — which is "
            "why deltas are served and never levels. Reproduction needs local "
            "R and the unlicensed upstream fetched at a pinned commit, so "
            "nothing is hosted and the comparison table is recomputed and "
            "regression-tested rather than asserted.",
            "The clean-room reimplementation removes the R and licensing "
            "dependency entirely.",
        ),
    },
}

for _model_id, _model in MODELS.items():
    _model["quality"] = deepcopy(MODEL_QUALITY.get(_model_id, {
        dimension: _quality(
            "not_assessed",
            "No evidence review has been completed for this model yet.",
            "Complete a model-specific evidence review before assigning a level.",
        )
        for dimension in QUALITY_DIMENSIONS
    }))

REQUIRED_CAPABILITY_FIELDS = {
    "display_name", "model_class", "geography", "question_types", "inputs",
    "outputs", "cannot_answer", "horizon", "access", "runtime", "uncertainty",
    "status", "data_vintage", "quality", "source_url", "package",
}


def validate_registry(registry: dict | None = None) -> None:
    """Fail fast when a model bypasses the public capability contract."""
    registry = MODELS if registry is None else registry
    for model_id, model in registry.items():
        missing = REQUIRED_CAPABILITY_FIELDS - set(model)
        if missing:
            raise ValueError(f"{model_id} missing capability fields: {sorted(missing)}")
        for field in (
            "geography", "question_types", "inputs", "outputs", "cannot_answer", "access"
        ):
            if not isinstance(model[field], list) or not model[field]:
                raise ValueError(f"{model_id}.{field} must be a non-empty list")
        quality = model["quality"]
        if set(quality) != QUALITY_DIMENSIONS:
            raise ValueError(
                f"{model_id}.quality must contain exactly "
                f"{sorted(QUALITY_DIMENSIONS)}"
            )
        for dimension, assessment in quality.items():
            if assessment.get("level") not in QUALITY_LEVELS:
                raise ValueError(
                    f"{model_id}.quality.{dimension}.level must be one of "
                    f"{sorted(QUALITY_LEVELS)}"
                )
            for field in ("evidence", "next_gate"):
                if not assessment.get(field):
                    raise ValueError(
                        f"{model_id}.quality.{dimension}.{field} is required"
                    )


validate_registry()


def list_capabilities() -> list[dict]:
    return [{"model_id": model_id, **deepcopy(data)} for model_id, data in MODELS.items()]


# Public site names that are not registry keys. site_id exists so pages render
# one name per model; without the reverse mapping the alias was one-directional
# — every page said psl-og and get_status("psl-og") raised, so a reader taking
# the documented name into the documented API hit a hard error whose message
# did not connect the two.
SITE_ID_TO_KEY = {
    model["site_id"]: key for key, model in MODELS.items() if model.get("site_id")
}


def resolve_model_id(model_id: str) -> str:
    """Registry key for a registry key or a public site name."""
    return SITE_ID_TO_KEY.get(model_id, model_id)


def get_status(model_id: str) -> dict:
    key = resolve_model_id(model_id)
    if key not in MODELS:
        known = sorted(set(MODELS) | set(SITE_ID_TO_KEY))
        raise ValueError(f"unknown model_id {model_id!r}; choose one of {known}")
    # Echo the key, so a caller who passed a site name learns the contract id.
    status = {"model_id": key, **deepcopy(MODELS[key])}
    # Here and not at the top: the drift check loads this file on its own.
    from policyengine_macro.installed_commits import installed_commit

    if (record := installed_commit(key)) is not None:
        status["installed_commit"] = record
    return status


def question_types() -> tuple[str, ...]:
    """Every question_type some registered model declares, sorted."""
    return tuple(sorted({q for m in MODELS.values() for q in m["question_types"]}))


def _no_model_warning(question_type: str, country: str, needs_distribution: bool) -> str:
    countries = sorted({g for m in MODELS.values() for g in m["geography"]})
    if country not in countries:
        why = f"no registered model covers country {country!r} (covered: {countries})"
    else:
        why = f"no registered {country} model answers {question_type!r}"
        if needs_distribution:
            why += " with a household distribution"
    return (
        f"No registered model supports this request: {why}. Do not infer a "
        "mapping; refine the question or add an explicitly reviewed capability."
    )


# Tools that feed a macro model's path into the microsimulation. Experimental,
# so recommend() never lists their models as candidates for a distributional
# question; it only names the tools in the no-model warning.
EXPERIMENTAL_INCIDENCE_TOOLS = {
    "frb-us": "frbus_shock_incidence",
    "us-hank": "hank_shock_incidence",
    "boe-svar": "svar_inflation_incidence",
    "define-uk": "define_scenario_incidence",
}


HORIZON_DEPRECATION_NOTE = (
    "`horizon` is deprecated and ignored: it does not change which model is "
    "recommended, and it will be removed in a later release. Read each "
    "candidate's own `horizon` under `details` and choose on that."
)


def recommend(
    question_type: str,
    country: str = "uk",
    needs_distribution: bool = False,
    horizon: str | None = None,
) -> dict:
    """Deterministic router; it never invents an unsupported model mapping.

    An unknown ``question_type`` is a caller error, not an unsupported
    combination, so it raises with the valid types listed; before 6 Nov 2026
    a typo such as 'shock' came back as "no registered model supports this
    request", which reads as a capability gap.

    ``horizon`` is deprecated (macro #210). It never changed the routing, and
    it still does not: it is accepted, echoed back, and answered with
    ``horizon_note`` and a ``DeprecationWarning`` so no caller thinks it
    filtered anything. Each candidate's own horizon is in ``details``.
    """
    valid_types = question_types()
    question_type = str(question_type).strip().lower()
    if question_type not in valid_types:
        raise ValueError(
            f"unknown question_type {question_type!r}; choose one of "
            f"{list(valid_types)}"
        )
    country = str(country).strip().lower()
    candidates = []
    for model_id, model in MODELS.items():
        if country not in model["geography"]:
            continue
        if question_type not in model["question_types"]:
            continue
        if needs_distribution and model_id not in ("pe-microsim", "og+microsim"):
            continue
        candidates.append(model_id)
    warning = None if candidates else _no_model_warning(
        question_type, country, needs_distribution
    )
    if needs_distribution and not candidates:
        tools = [
            EXPERIMENTAL_INCIDENCE_TOOLS[model_id]
            for model_id, model in MODELS.items()
            if model_id in EXPERIMENTAL_INCIDENCE_TOOLS
            and country in model["geography"]
            and question_type in model["question_types"]
        ]
        if tools:
            warning += (
                f" Experimental, not a recommendation: {', '.join(tools)} feed "
                "this model's macro path into the microsimulation."
            )
    out = {
        "question_type": question_type,
        "country": country,
        "needs_distribution": needs_distribution,
        "horizon": horizon,
        "primary_model": candidates[0] if candidates else None,
        "candidate_models": candidates,
        "warning": warning,
        "details": [get_status(model_id) for model_id in candidates],
    }
    if horizon is not None:
        # Its own key, not `warning`: `warning` is None whenever a model is
        # recommended, and callers read a non-None value as "no model".
        out["horizon_note"] = HORIZON_DEPRECATION_NOTE
        warnings.warn(HORIZON_DEPRECATION_NOTE, DeprecationWarning, stacklevel=2)
    return out
