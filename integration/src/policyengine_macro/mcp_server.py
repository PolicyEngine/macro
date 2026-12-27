"""PolicyEngine Macro MCP server (stdio transport).

Run with:  python -m policyengine_macro.mcp_server

Exposes the same adapter functions as the `pe-macro` CLI as MCP tools.
"""

from __future__ import annotations

from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from policyengine_macro import core
from policyengine_macro import capabilities
from policyengine_macro import jobs
from policyengine_macro import reporting

mcp = FastMCP("policyengine-macro")


@mcp.tool()
def start_job(
    tool: Annotated[str, Field(description="Adapter tool to run as a job")],
    arguments: Annotated[
        dict | None, Field(description="Arguments for that tool")
    ] = None,
) -> dict:
    """Run a slow tool in the background and get a job id back immediately.

    USE THIS FOR score_reform. The hosted server sits behind a transport that
    abandons any HTTP request after 150 seconds, and score_reform over its
    default five-year window takes longer than that, so calling it directly
    on the hosted server fails every time. population_reform_impact (two to
    three minutes hosted) runs as tool="pe_population_impact" and
    dynamic_reform_impact as tool="dynamic_population_reform_impact", with
    the same arguments. The four incidence tools (frbus_shock_incidence,
    hank_shock_incidence, svar_inflation_incidence, define_scenario_incidence)
    each end in a population microsimulation, so run them as jobs under
    their own names. obr_shock (several minutes), frbus_shock and
    hank_shock are close enough to the ceiling to fail on a cold server. forecast_uk
    also runs as a job, as tool="svar_forecast".

    Returns a job id straight away. Poll it with get_job_result. The job
    itself has a 60-minute budget, so the 150-second ceiling stops applying.

    Running locally (stdio server or the pe-macro CLI) there is no such
    ceiling and no job backend: call the tool directly instead.
    """
    return jobs.start(tool, arguments)


@mcp.tool()
def get_job_result(
    job_id: Annotated[str, Field(description="Job id from start_job")],
    wait_seconds: Annotated[
        int, Field(description="Seconds to block waiting, max 60")
    ] = 30,
) -> dict:
    """Fetch a started job's result, waiting up to wait_seconds for it.

    Returns status 'done' with the result, or status 'running' -- in which
    case call again with the same job_id. A score_reform over the default
    five-year window typically needs several polls; that is expected.

    Keep wait_seconds short. Long blocking polls hit transport timeouts far
    more often than short ones, and a poll that errors is not a job that
    failed -- the job runs on regardless of the connection watching it, so
    just call again with the same job_id.
    """
    return jobs.result(job_id, wait_seconds)


@mcp.tool()
def list_model_capabilities() -> list[dict]:
    """List supported questions, outputs, access, runtime, evidence status,
    and explicit non-capabilities for every model."""
    return capabilities.list_capabilities()


@mcp.tool()
def get_model_status(model_id: str) -> dict:
    """Return the capability and operational status for one model id.

    For obr-macro, boe-svar, frb-us and us-hank, ``installed_commit`` gives
    the commit of the model package on this server, how it was found, or
    "unknown". It is the commit that was checked out or downloaded at install;
    it does not detect files edited afterwards. For US HANK it is the commit
    named in the archive URL that pip was given.
    """
    return capabilities.get_status(model_id)


@mcp.tool()
def recommend_model(
    question_type: str,
    country: str = "uk",
    needs_distribution: bool = False,
    horizon: str | None = None,
) -> dict:
    """Deterministically recommend only models registered for a question.

    question_type must be one of household, population, policy_reform,
    dynamic_scoring, economic_shock, translated_policy_scenario, forecast,
    economic_diagnosis, structural_change, or climate_policy_scenario; any
    other value is an error. Unsupported combinations return no model rather
    than an invented mapping.

    ``horizon`` is deprecated: it is accepted for backward compatibility and
    echoed back, but it has never changed the routing. When it is passed the
    result carries ``horizon_note`` saying so. Each recommended model's own
    horizon is in ``details``; choose on that.
    """
    return capabilities.recommend(
        question_type=question_type,
        country=country,
        needs_distribution=needs_distribution,
        horizon=horizon,
    )


@mcp.tool()
def format_score_report(score: dict, output_format: str = "json") -> dict | str:
    """Convert a common ScoreResult into a stable report envelope or Markdown.

    The report preserves quantities and units, time basis, uncertainty,
    assumptions, limitations, model/package versions, data and baseline
    vintages, run time, validation evidence, warnings, and reproduction
    instructions. ``output_format`` must be ``json`` or ``markdown``.
    """
    if output_format == "json":
        return reporting.build_report(score)
    if output_format == "markdown":
        return reporting.render_markdown(score)
    raise ValueError("output_format must be 'json' or 'markdown'")


@mcp.tool()
def score_reform(
    country: str | None = None,
    reform: dict | None = None,
    model: str | None = None,
    start_year: int = 2026,
    max_iter: int = 250,
    years: int = 5,
    dataset: str | None = None,
) -> dict:
    """Score a tax/benefit reform with one of the suite's scoring models, using
    the SAME PolicyEngine reform dict as the microsimulation tools. Every
    result carries a common `score` block (ScoreResult: model class, horizon,
    provenance, per-quantity units/time basis, assumptions, caveats, and a
    comparability label). Cross-class results are often complementary rather
    than like-for-like and must not be averaged or ranked.

    Args:
        country: 'uk' (macro members are UK models; 'us' works for microsim).
        reform: Flat {parameter_path: value} dict — the same shape as
            population_reform_impact / household_reform_impact, e.g.
            {"gov.hmrc.income_tax.rates.uk[0].rate": 0.21}. A value may
            also be a {effective_date: value} dict, e.g.
            {"gov.hmrc.income_tax.rates.uk[0].rate": {"2026-01-01": 0.21}}.
            Dates are single YYYY-MM-DD effective dates; date RANGES
            ("2026-01-01.2029-12-31") are not supported, because a
            PolicyEngine reform value applies from its effective date with
            no expiry. Call list_reform_parameters for verified paths.
        model: Which model consumes the reform, via its contract:
            'og'  — OG-UK overlapping-generations model: long-run steady-state
                    general-equilibrium comparison; the reform enters through
                    PolicyEngine-estimated tax functions. VERY SLOW (tens of
                    minutes) and excluded from the hosted server — run it
                    locally via `pe-macro score --model og`; calling it here
                    returns install/CLI instructions.
            'obr' — OBR macroeconometric emulator via the microsim
                    static-costing bridge: the reform is costed per year with
                    the PolicyEngine population microsimulation, the annual
                    budgetary impacts enter the emulator as a quarterly
                    HHDI_ADDFACTOR costing path (positive revenue is converted
                    to a negative held household-income add-factor), and the
                    second-round demand effects on GDP/consumption/investment
                    come out. Demand-side incidence only; corporation-tax
                    reforms are refused (use obr_shock var='TCPRO'). Slow: one
                    population costing per year (minutes each on the hosted
                    server) plus two OBR solves (about 3 minutes), so the
                    default five-year window takes over ten minutes. Run it
                    through start_job, or pass years=1 or 2 for a quicker
                    answer.
            'microsim' — the PolicyEngine population costing itself (static,
                    no macro feedback), wrapped in the same ScoreResult.
            'og+microsim' — dynamic scoring: the OG-UK long-run wage change
                    becomes an earnings overlay on the reform simulation
                    (see dynamic_reform_impact for details and the
                    local-only caveat). UK only.
            'frbus' — NOT ACCEPTED, and deliberately so: it raises an error.
                    FRB/US has no PolicyEngine-reform bridge, because no
                    mapping exists today from a PolicyEngine US reform to
                    FRB/US fiscal levers and inventing one would return
                    plausible-looking wrong numbers. For FRB/US, use the
                    frbus_shock tool with raw variable shocks in model units
                    (frbus_list_variables lists the levers).
            'hank' — NOT ACCEPTED, likewise: the US HANK member scores
                    stylized shocks, not detailed tax reforms, and its labor
                    tax is endogenous, so no reform mapping exists. Use the
                    hank_shock tool instead.
        start_year: Reform start year (default 2026).
        max_iter: og only — steady-state solver iteration cap (default 250).
        years: obr only — costing window length in years (default 5).
            PolicyEngine-UK year y is fiscal year y-(y+1), so the OBR
            run covers yQ2..(y_last+1)Q1; the databank ends 2031Q1, so
            start_year + years - 1 must be <= 2030.
        dataset: obr/microsim only — microdata dataset name override.

    For population-level budget/distributional impacts WITHOUT macro feedback,
    population_reform_impact is the direct (equivalent, faster) tool.
    """
    return core.score_reform(
        country=country, reform=reform, model=model, start_year=start_year,
        max_iter=max_iter, years=years, dataset=dataset,
    )


@mcp.tool()
def obr_shock(
    var: str,
    shock: float,
    periods: Annotated[int, Field(ge=1, le=25)] | None = None,
    name: str | None = None,
    investment_closure: bool | None = None,
    price_passthrough: bool = False,
) -> dict:
    """Shock one OBR model variable directly, in model units (the escape
    hatch under score_reform — no PolicyEngine reform translation).

    Runs a baseline and a shocked solve of the OBR model and returns per-quarter
    GDP deltas plus a headline cumulative GDP effect.

    Args:
        var: Policy variable to shock. Common choices (see list_reform_variables):
            R (Bank Rate), HHDI_ADDFACTOR (household income, the costing
            channel score_reform uses), CGG (real government consumption),
            TCPRO (corporation tax main rate), VREC (VAT receipts), CGIPS
            (nominal central government investment).
        shock: Shock size, applied each quarter. UNITS DEPEND ON THE VARIABLE:
            R is in percentage points (1.0 = +1pp); HHDI_ADDFACTOR is £ million
            of revenue raised per quarter (positive = household income falls;
            1637.5 = £6.55bn/year); CGG and CGIPS are in £ million per quarter
            (e.g. 1250 = £5bn/year); VREC is £ million of receipts per quarter
            (2200 = a 1pp VAT rise); TCPRO is a rate change in decimal (e.g.
            -0.05 = 5 percentage point cut).
        periods: Number of quarters the shock is applied from 2025Q1 (1-25).
            Omit for 12 (3 years), or 4 (1 year) for Bank Rate, the longest
            rise the OBR's small model covers. The solve runs to 2027Q4 or to the last
            shocked quarter if later; the databank ends 2031Q1.
        name: Optional label for the reform.
        investment_closure: Omit to use the safe per-variable default (True
            for TCPRO, False otherwise). It activates the cost-of-capital
            investment channel; a TCPRO shock without it solves to misleading
            all-zero deltas, which is why the default is per-variable. For
            CGIPS it is an opt-in: by default government investment does not
            reach GDP; with True the listing's commented-out investment
            identity is live and GDP moves about one for one with real
            government investment. That is identity passthrough (no taper, no
            crowding-out), not a validated capital-spending multiplier.
        price_passthrough: Opt-in, default False, for an indirect-tax shock
            only (VREC or TXFUEL) and not with investment_closure. By default
            CPI is fixed and VAT barely reaches GDP; with True the tax is
            passed into CPI through the listing's own cost-push weights with
            the retail markup held. A labelled judgement overlay, not the
            shipped listing; the result carries price_passthrough_note and
            cpi_pct_delta. It adds three re-solves, so run it through
            start_job on the hosted server.

    Returns per-period rows (period, delta_gdp_bn, pct_gdp, delta_cons_m,
    delta_if_m), the cumulative GDP effect in £bn over the shocked periods, and
    the peak percent-of-GDP effect, plus a caveat for levers whose channel is
    partial and, for HHDI_ADDFACTOR, the GDP-per-pound ratio on both bases
    (gdp_per_revenue_current_price is the one to compare with the OBR's 0.3).
    The ratio lists line up with the rows and are null in the quarters after
    the shock ends, where there is no revenue to divide by.
    For Bank Rate (R) the answer to quote is the small_model block: GDP,
    inflation and Bank Rate from the OBR's separate small model, for a rise of
    up to 4 quarters. peak_pct_gdp is then the small model's. The rows are the large model's, which leaves most of the
    effect out; never add the two.
    Imports respond to demand by default (import_response); the note says what
    that assumes, and import_response_off_reason why a run holds them.
    Identity-passthrough and overlay runs are labelled in the payload
    (mechanical_passthrough, transmission_note, price_passthrough_note).
    Each row also has the change in public borrowing in £m that quarter
    (delta_psnb_m is public sector net borrowing; positive = MORE borrowing)
    with borrowing_label. Read the label first, and give it with the figure:
    complete_within_listing or accounting_only (the amount entered; receipts
    never respond to the economy, so it is not a full costing), artefact (do
    not quote it), not_modelled or not_assessed (figures are null, which does
    not mean zero). borrowing_split_label is for general, central and local
    government. The borrowing block gives the reasons. For HHDI_ADDFACTOR the
    figures are null: the costing entered is the first-round borrowing effect.
    For a line of government spending, nominal_consistent_note says which
    totals rise with the shock; subsidy_residual_warning,
    procurement_residual_warning or investment_total_warning says that another
    line absorbed it, so borrowing did not rise by the shock.
    Takes about one to two minutes (two solves); on a cold hosted server use
    start_job.
    """
    return core.obr_shock(
        var=var, shock=shock, periods=periods, name=name,
        investment_closure=investment_closure,
        price_passthrough=price_passthrough,
    )


@mcp.tool()
def list_reform_variables() -> list[dict]:
    """List the OBR policy variables commonly shocked with obr_shock.

    Returns each variable's code, description, shock units (£m per quarter vs
    decimal rate change), and whether it defaults investment_closure=True.
    Instant; call this before obr_shock if unsure of units. (score_reform
    takes PolicyEngine reform dicts, not these raw variables.)
    """
    return core.obr_list_variables()


@mcp.tool()
def frbus_shock(
    var: str,
    shock: float,
    start: str = "2026Q3",
    periods: int = 1,
    horizon: int = 20,
    policy_rule: str = "inertial_taylor",
    variables: list[str] | None = None,
    name: str | None = None,
) -> dict:
    """Shock one FRB/US variable and return the US impulse responses — the
    US counterpart of obr_shock, using the Federal Reserve Board's FRB/US
    model (VAR/backward-looking expectations, 284 endogenous equations,
    October 2026 LONGBASE vintage).

    Solves an add-factored baseline that reproduces LONGBASE to machine
    precision, then the same model with the shock applied, and returns
    per-quarter DEVIATIONS FROM BASELINE for the headline series: xgdp (real
    GDP, %), lur (unemployment rate, pp), picxfe (core PCE inflation, pp),
    pcpi (CPI price level, %) and rff (federal funds rate, pp).

    NOTE: this takes raw model variables, NOT PolicyEngine reform dicts.
    There is deliberately no PolicyEngine-reform bridge for FRB/US (see
    score_reform), so this tool is the only supported entry point.

    Args:
        var: Lever to shock — call frbus_list_variables first. Most are
            add-errors (`<name>_aerr`): 'rffintay_aerr' (monetary policy),
            'egfe_aerr' (federal purchases), 'trp_aerr' (personal tax rate),
            'trci_aerr' (corporate tax rate), 'ecnia_aerr' (consumption).
            Endogenous variables cannot be shocked directly — their own
            equation would overwrite the level, so shock the add-error.
        shock: Shock size, added each shocked quarter. UNITS DIFFER PER LEVER
            AND ARE NOT INTERCHANGEABLE. rffintay_aerr is in percentage points
            (1.0 = a 100bp tightening); trp_aerr/trci_aerr are decimal rate
            changes (0.01 = 1pp); egfe_aerr/ecnia_aerr and the other spending
            levers are in LOG POINTS OF QUARTERLY GROWTH (0.01 ~ a 1% higher
            level), NOT billions of dollars — passing a dollar-sized number
            there diverges the solver and returns an error.
        start: First shocked quarter, e.g. '2026Q3' (default, the
            first projected quarter of the October 2026 LONGBASE). Some
            responses depend on it: the unemployment peak after a 100bp
            tightening is 1.28 times the Board's from 2026Q3 and 1.04 times
            on the Board's own 2020Q1 start.
        periods: Quarters the shock is held from `start` (default 1 = a
            single-quarter impulse, matching the Fed's demo).
        horizon: Quarters simulated and reported (default 20 = 5 years).
        policy_rule: How monetary policy responds — this materially changes
            the answer and is often the economic point of the exercise:
            'inertial_taylor' (default, the LONGBASE/validation rule),
            'taylor' (non-inertial), or 'fixed_funds_rate' (funds rate held
            on its baseline path, no endogenous monetary offset, so fiscal
            multipliers are markedly larger). Each rule reads its OWN
            add-error, so shocking 'rffintay_aerr' under a non-inertial rule
            is rejected with an explanation rather than silently returning
            all-zero responses.
        variables: Optional extra model variables to report alongside the
            headline series.
        name: Optional label for the experiment.

    Returns per-quarter rows, a `peaks` block giving each series' largest
    absolute deviation and when it occurs, and `series_meaning` documenting
    each series' units. Roughly 3 seconds cold, well under a second warm.
    """
    return core.frbus_shock(
        var=var, shock=shock, start=start, periods=periods, horizon=horizon,
        policy_rule=policy_rule, variables=variables, name=name,
    )


@mcp.tool()
def frbus_list_variables() -> list[dict]:
    """List the FRB/US levers that can be shocked with frbus_shock.

    Returns each lever's name, description, units, a typical shock size, and
    which monetary policy rule it requires (if any). Instant — call this
    before frbus_shock, because units differ per lever and a shock sized for
    the wrong units either diverges the solver or silently produces nonsense.
    """
    return core.frbus_list_variables()


@mcp.tool()
def frbus_summary() -> dict:
    """Metadata and validation provenance for the FRB/US member.

    No solve, so effectively instant once the model package is loaded (the
    very first FRB/US call in a fresh container pays a ~3s import of frbus and
    its scipy/sympy stack): what the model is (284 endogenous equations, October
    2026 LONGBASE vintage, VAR expectations — the package's opt-in MCE is not
    exposed by the hosted tools), the
    available monetary policy rules, and how the implementation was validated
    against the Federal Reserve's own pyfrbus: the tracking invariant holds to
    7.3e-12 and the 100bp monetary shock matches pyfrbus 1.0.0 to 1.4e-8
    across all 284 variables. Also states plainly that FRB/US has NO
    PolicyEngine-reform bridge and that frbus_shock is the supported entry
    point.
    """
    return core.frbus_summary()


@mcp.tool()
def hank_shock(
    kind: str,
    size: float,
    persistence: float | None = None,
    horizon: int = 20,
    variant: str = "two_asset",
    include_distribution: bool = False,
    name: str | None = None,
) -> dict:
    """Run a stylized shock through the US HANK model (Auclert, Bardóczy,
    Rognlie & Straub, Econometrica 2021 — two-asset heterogeneous-agent New
    Keynesian, solved in the sequence space) and return the impulse responses.

    HONEST FRAMING: a partial replication (six of seven solved steady-state
    parameters match; one published IRF magnitude is matched within about
    2%, the others are not validated) scoring STYLIZED
    shocks. It is NOT a forecaster and does NOT score
    detailed tax reforms (score_reform rejects model='hank'); distributional
    outputs are first-order approximations. Responses are linear deviations
    around a calibrated steady state and scale exactly with the shock size.

    Args:
        kind: 'monetary' (Taylor-rule intercept rstar), 'fiscal_spending'
            (real G, implicitly financed by the endogenous labor tax;
            two_asset only), or 'productivity' (TFP Z). There is deliberately
            NO transfer or tax-rate shock: the labor tax is endogenous, so no
            such instrument exists in the model.
        size: Impact size of the shock, in model units — UNITS DIFFER PER
            KIND: monetary is a level change in the intercept of the
            QUARTERLY nominal Taylor rule, not in the policy rate: the rule
            also responds to the inflation the shock causes, so the quarterly
            policy rate falls only about 13bp on impact for -0.0025 at
            the default persistence of 0.61 (us-hank-model #18) and RISES
            about 25bp at 0.9 (us-hank-model #22; see persistence). -0.0025 is
            a 25bp-per-quarter intercept shift, about 100bp annualised; for a
            25bp annualised intercept shift use -0.000625. fiscal_spending is a level
            change in G (steady-state Y = 1, so 0.01 = 1% of GDP);
            productivity is a level change in Z (two_asset steady-state
            Z = 0.468, so 0.01 ~ 2.1% TFP, not 1%; one_asset steady-state
            Z = 1, so 0.01 = 1% of TFP). The r and pi responses are quarterly
            rates. See hank_summary for the catalogue.
        persistence: AR(1) decay of the shock path size * persistence**t
            (must be in [0, 1)). REQUIRED for fiscal_spending, which has no
            default because the spending multiplier depends on it (impact
            multiplier 0.175 at 0.8, 0.075 at 0.9; this tool is linear, and
            the nonlinear model gives 0.251 at 0.8; one doubling of the
            household grids moves the 0.175 by 5.9%); quote it with any
            multiplier. Defaults to 0.61 for monetary and 0.9 for
            productivity. Above about 0.75 in two_asset, for example at 0.9, a
            negative monetary size (an easing) raises the policy rate i on
            impact while the ex-ante real rate falls and output rises
            (us-hank-model #22).
        horizon: Quarters reported (default 20 = 5 years; max 300).
        variant: 'two_asset' (default — the paper model) or 'one_asset' (fast
            no-capital variant: monetary/productivity only, no investment
            series).
        include_distribution: two_asset only — add steady-state MPC by
            liquid-wealth quartile (with the windfall it is measured out of:
            25% of mean quarterly post-tax labour income, about $6,000 per
            household, far above rebate sizes), the hand-to-mouth share
            (with its threshold and zero-liquid atom), and the impact
            consumption response by total-wealth quartile (first-order
            approximation from steady-state policies: the MPC-heterogeneity
            channel only, not full household-level dynamics).
        name: Optional label for the experiment.

    Returns per-quarter rows (Y, C, I in % deviation from steady state; pi
    and r in pp deviations of quarterly rates, where r is the ex-post real
    return, so its quarter 0 is the inflation surprise; i, the nominal policy
    rate the Taylor rule sets, in pp of a quarterly rate, which is not the
    intercept shock; plus the shock path), a
    `peaks` block, and `series_meaning`. First call per variant pays the
    steady-state (~13s) and jacobian (~5s) solves; both are cached, so warm
    calls are effectively instant.
    """
    return core.hank_shock(
        kind=kind, size=size, persistence=persistence, horizon=horizon,
        variant=variant, include_distribution=include_distribution, name=name,
    )


@mcp.tool()
def hank_summary() -> dict:
    """Metadata and validation provenance for the US HANK member (instant,
    no solve).

    States what the model is (a replication of Auclert, Bardóczy,
    Rognlie & Straub, Econometrica 2021, at the paper's asset grids),
    the available shock kinds and their units, the two variants, and the
    scope limits: stylized shocks only, one published IRF magnitude matched
    and the others not validated, not a
    forecaster, no PolicyEngine-reform bridge (hank_shock is the supported
    entry point), distributional outputs are first-order approximations, and
    there is no transfer or tax-rate instrument because the labor tax is
    endogenous.
    """
    return core.hank_summary()


@mcp.tool()
def frbus_shock_incidence(
    var: str,
    shock: float,
    year: int = 2027,
    start: str = "2026Q3",
    periods: int = 1,
    horizon: int = 20,
    policy_rule: str = "inertial_taylor",
    income_concept: str = "wage_bill",
    dataset: str | None = None,
) -> dict:
    """Who bears a FRB/US shock, at household resolution (EXPERIMENTAL) —
    the macro-to-micro incidence layer, NOT reform scoring (FRB/US still
    has no PolicyEngine-reform bridge; score_reform keeps refusing
    model='frbus').

    Pipeline: frbus_shock with the real labour-market series (pl
    compensation per hour, lhp hours, leh employment; % deviations from
    baseline) -> the annual mean of the `year` quarters becomes a pre-tax
    earnings factor -> the factor scales the US population microsim's
    employment-income inputs with policy IDENTICAL on both sides. The
    result is the shock's incidence through the AUTOMATIC STABILIZERS:
    a negative earnings shock reduces tax revenue and raises means-tested
    benefits (budgetary_impact_bn in $bn/year, positive = the shock
    improves the government balance), with decile impacts and
    winner/loser counts.

    Args:
        var: FRB/US lever, e.g. 'rffintay_aerr' — see frbus_list_variables;
            units differ per lever.
        shock: Shock size in the lever's model units.
        year: Calendar year averaged into the overlay and scored by the
            microsim (default 2027; its four quarters must fall inside
            start+horizon).
        start / periods / horizon / policy_rule: As in frbus_shock.
        income_concept: 'wage_bill' (default: pl+lhp — the aggregate
            labour-income change, applied uniformly) or 'wage' (pl alone).
        dataset: Optional microdata dataset name override.

    What this tool CANNOT do: score a tax reform (no reform bridge);
    allocate job losses to individual households (uniform scaling
    understates the concentration of real incidence in job losers —
    stated in caveats). US only. Runtime: seconds for the FRB/US solve
    plus a US microsim run (~tens of seconds warm; the first-ever call
    downloads microdata).

    Returns the frbus payload, the economic_assumptions factors, an
    `application` block, the microsim incidence block, and a common
    `score` block (model 'frbus+microsim', result_type 'illustration').
    """
    return core.frbus_shock_incidence(
        var=var, shock=shock, year=year, start=start, periods=periods,
        horizon=horizon, policy_rule=policy_rule,
        income_concept=income_concept, dataset=dataset,
    )


@mcp.tool()
def hank_shock_incidence(
    kind: str,
    size: float,
    year: int = 2026,
    persistence: float | None = None,
    horizon: int = 20,
    variant: str = "two_asset",
    income_concept: str = "wage_bill",
    start_year: int = 2026,
    dataset: str | None = None,
) -> dict:
    """Who bears a US HANK shock, at household resolution (EXPERIMENTAL) —
    the macro-to-micro incidence layer, NOT reform scoring (HANK still has
    no PolicyEngine-reform bridge; score_reform keeps refusing
    model='hank').

    Pipeline: hank_shock — which surfaces the model's pre-tax real wage
    (w) and labor (N) IRFs, % deviations from steady state, computed from
    the GE sequence-space Jacobian — then the annual mean of the `year`
    quarters becomes a pre-tax earnings factor scaling the US population
    microsim's employment-income inputs, and the model's labour tax change
    is added to the tax on wages; all other policy is identical on both
    sides. Reports the budget change (budgetary_impact_bn, $bn/year),
    decile impacts and winner/loser counts.

    Args:
        kind / size / persistence / horizon / variant: As in hank_shock
            (persistence is required for fiscal_spending)
            (units differ per kind; see hank_summary). horizon must cover
            the incidence year's quarters.
        year: Calendar year averaged into the overlay and scored by the
            microsim (default 2026).
        income_concept: 'wage_bill' (default: w+N, applied uniformly) or
            'wage' (w alone).
        start_year: Calendar year the shock's quarter 0 maps to (HANK
            quarters are offsets from the shock start; default 2026).
        dataset: Optional microdata dataset name override.

    What this tool CANNOT do: score a tax reform; forecast (HANK is a
    stylized model around the Auclert-Bardóczy-Rognlie-Straub 2021
    calibrated steady state, not a US forecast baseline); allocate job
    losses to individual households (uniform scaling — stated in
    caveats). US only.

    Financing: in HANK a flat labour tax moves every period to balance the
    government budget (it rises after a spending increase). Its annual-mean
    change is applied here to all wages, next to the pre-tax earnings
    factor, and reported as application.labour_tax_rate_change_pp. For a
    spending shock it outweighs the pre-tax gain, so most workers lose.
    budgetary_impact_split_bn separates that tax's revenue from the
    automatic stabilizers; the cost of the spending itself is in neither.
    The one_asset variant returns no tax path, so no tax is applied there
    (the caveats say so).

    Returns the hank payload, the economic_assumptions factors, an
    `application` block, the microsim incidence block, and a common
    `score` block (model 'hank+microsim', result_type 'illustration').
    """
    return core.hank_shock_incidence(
        kind=kind, size=size, year=year, persistence=persistence,
        horizon=horizon, variant=variant, income_concept=income_concept,
        start_year=start_year, dataset=dataset,
    )


@mcp.tool()
def svar_inflation_incidence(
    year: int = 2027,
    horizons: Annotated[int, Field(ge=1, le=40)] = 12,
    draws: Annotated[int, Field(ge=50, le=10_000)] = core._SVAR_DEFAULT_DRAWS,
    reference: str = "obr",
    dataset: str | None = None,
) -> dict:
    """Cost and household incidence of the UK SVAR's CPI gap through
    statutory benefit uprating (EXPERIMENTAL) — a price-side incidence
    mechanism, unlike the earnings-overlay tools.

    Computes the CPI gap = the SVAR's median YoY CPI inflation for `year`
    (annual mean of its four quarters, in %) minus the reference path,
    then builds a REAL PolicyEngine reform: a short curated list of
    statutorily CPI-uprated UK parameters (Universal Credit standard
    allowances and child element, Child Benefit rates) each scaled by
    (1 + gap/100) from 6 April `year+1` against its baseline value in
    force then, scored with the UK population microsim for `year+1`.
    budgetary_impact_bn is in £bn/year; a positive gap costs money
    (negative budgetary impact) and lands in the deciles shown.

    Args:
        year: Forecast year whose CPI gap drives the following April's
            uprating (default 2027; must be within the SVAR horizon).
        horizons: SVAR forecast horizon in quarters (1-40; default 12 —
            must cover the year's four quarters).
        draws: SVAR posterior draws (50-10,000; default 10,000). The first
            call estimates the SVAR, which takes seconds, like
            forecast_uk; results are cached in-process.
        reference: 'obr' (default) — the October 2026 EFO CPI path packaged
            with obr_macro — or 'target' — a flat 2.0%.
        dataset: Optional microdata dataset name override.

    What this tool CANNOT do (stated in caveats): the state pension
    (triple lock is not a pure CPI link), income tax and NI thresholds
    (frozen by statute), Local Housing Allowance, and the benefit cap are
    NOT included, so the true fiscal sensitivity to inflation is larger
    than this curated slice; only the SVAR median is propagated, not its
    uncertainty bands; the statutory September-CPI reference month is
    approximated by the annual average. UK only.

    Returns the gap arithmetic, the curated parameters with baseline and
    counterfactual values, the reform dict, the microsim result, and a
    common `score` block (model 'svar+microsim', result_type
    'illustration').
    """
    return core.svar_inflation_incidence(
        year=year, horizons=horizons, draws=draws, reference=reference,
        dataset=dataset,
    )


@mcp.tool()
def forecast_uk(
    horizons: Annotated[int, Field(ge=1, le=40)] = 12,
    draws: Annotated[int, Field(ge=50, le=10_000)] = core._SVAR_DEFAULT_DRAWS,
) -> dict:
    """Forecast UK YoY GDP growth and CPI inflation with the UK SVAR model.

    Estimates a Bayesian VAR (1992Q1-2025Q1 sample, sign-identified structural
    shocks) and simulates the predictive distribution from the latest data
    quarter. Returns, per future quarter, the median and 68%/90% bands for YoY
    GDP growth and YoY CPI inflation, both in percent. The response includes a
    `warnings` list flagging weak inference (fewer than 100 accepted draws or
    importance-weight ESS below 100) with a recommended draw count.

    Args:
        horizons: Forecast horizon in quarters (1-40; default 12 = 3 years).
        draws: Posterior draws (default 10,000: ~580 accepted draws, ESS ~228,
            seconds of estimation on first call). Fewer draws give noisier
            medians and bands: 6000 gives ESS ~169 and 2000 ~60. Below an ESS
            of 100 the response warns and says to use the default.
            Must be between 50 and 10,000. Results are cached in-process, so
            repeated calls with the same
            (horizons, draws) are instant.
    """
    return core.svar_forecast(horizons=horizons, draws=draws)


@mcp.tool()
def latest_shocks(
    draws: Annotated[int, Field(ge=50, le=10_000)] = core._SVAR_DEFAULT_DRAWS,
) -> dict:
    """Structural-shock reading for the latest data quarter from the UK SVAR.

    For each of the 6 identified shocks (world demand/energy/supply, UK
    demand/supply/monetary policy) returns the posterior probability the shock
    was positive vs negative in the latest quarter, plus a one-line reading.

    The response includes a `warnings` list flagging weak inference (fewer
    than 100 accepted draws or importance-weight ESS below 100).

    Args:
        draws: Posterior draws (50-10,000; default 10,000, seconds on first
            call). Cached in-process, so repeat calls are instant.
    """
    return core.svar_latest_shocks(draws=draws)


@mcp.tool()
def model_summary() -> dict:
    """Headline results of the UK SVAR replication, parsed from committed files.

    Instant (no estimation): returns last-run metadata (draws, acceptance, ESS,
    sample) and headline 1-year FEVD shares (how much of UK GDP and CPI variance
    is explained by global vs domestic identified shocks), plus the latest
    forecast-revision exercise's shock-sign table.
    """
    return core.svar_summary()


@mcp.tool()
def calculate_household(
    country: str | None = None,
    people: list[dict] | None = None,
    year: int = 2026,
    reform: dict | None = None,
    benunit: dict | None = None,
    tax_unit: dict | None = None,
    household: dict | None = None,
    spm: dict | None = None,
) -> dict:
    """Calculate taxes and benefits for a custom household with the
    PolicyEngine microsimulation model (full UK/US tax-benefit rules).

    Args:
        country: 'uk' or 'us'.
        people: List of person dicts. All money amounts are ANNUAL and in the
            country's currency (GBP for uk, USD for us), as plain numbers.
            Example: [{"age": 35, "employment_income": 50000}, {"age": 5}].
        year: Tax year (default 2026).
        reform: Optional parametric reform as {parameter_path: value}, e.g.
            {"gov.hmrc.income_tax.rates.uk[0].rate": 0.25} (UK basic rate to
            25%, a decimal) or {"gov.irs.credits.ctc.amount.base[0].amount":
            3000} (US CTC to $3,000). A value may also be a
            {effective_date: value} dict with a single YYYY-MM-DD date, e.g.
            {"gov.hmrc.income_tax.rates.uk[0].rate": {"2026-01-01": 0.21}};
            date ranges are not supported. Call list_reform_parameters for
            verified paths and units.
        benunit: UK only, optional benefit-unit dict, e.g.
            {"would_claim_uc": true, "would_claim_child_benefit": true}.
        tax_unit: US only, optional, e.g. {"filing_status": "SINGLE"} or "JOINT".
        household: Optional household dict. US: {"state_code": "NY",
            "county_fips": "36061"} -- the state is HOUSEHOLD-level, a
            two-letter code under `state_code` (`state_code_str` is also
            accepted). If omitted, PolicyEngine US defaults to CA, which
            materially changes state income tax (e.g. TX and FL levy none),
            so always set it for US households. `county_fips` is the
            five-digit county FIPS code as a string, with leading zeros, in
            that state. UK: {"rent": 12000, "region": "NORTH_WEST"}.
        spm: US only. Selects the Supplemental Poverty Measure geography,
            passed to policyengine.py unchanged. A US household needs either
            `county_fips` in `household` (local SPM thresholds for that
            county) or an explicit selection here:
            {"geography_kind": "national"} for national thresholds, or
            {"geography_kind": "metro", "geography_id": "<SPM area id>"}.
            There is no default; with neither, the call is rejected.

    Returns a dict with a headline `summary` (UK: per-person income tax and
    National Insurance in £, household net income, tax, benefits, Universal
    Credit, Child Benefit; US: federal income tax, payroll tax, state income
    tax, CTC, EITC, household net income in $) plus full per-entity variable
    dicts, and for the US the SPM selection used (`spm`). Takes a few seconds
    per call.
    """
    return core.pe_household(
        country=country, people=people, year=year, reform=reform,
        benunit=benunit, tax_unit=tax_unit, household=household, spm=spm,
    )


@mcp.tool()
def household_reform_impact(
    country: str | None = None,
    people: list[dict] | None = None,
    reform: dict | None = None,
    year: int = 2026,
    benunit: dict | None = None,
    tax_unit: dict | None = None,
    household: dict | None = None,
    spm: dict | None = None,
) -> dict:
    """What does a tax/benefit reform do to a specific family? Runs the
    PolicyEngine household calculation twice (baseline and reform) and
    returns both summaries plus the change in each headline number.

    Args are as in calculate_household, but `reform` is REQUIRED:
    {parameter_path: value}, e.g. {"gov.hmrc.income_tax.allowances.
    personal_allowance.amount": 15000} raises the UK personal allowance to
    £15,000/year. Rates are decimals (0.25 = 25%); amounts are annual £/$
    unless list_reform_parameters says otherwise (e.g. Child Benefit is
    £/week). The `change` dict and `net_income_change` are reform minus
    baseline, so a positive net_income_change means the family gains. A US
    household needs `county_fips` in `household` or an `spm` selection, as
    in calculate_household.
    """
    return core.pe_household_impact(
        country=country, people=people, reform=reform, year=year,
        benunit=benunit, tax_unit=tax_unit, household=household, spm=spm,
    )


@mcp.tool()
def list_reform_parameters() -> list[dict]:
    """List curated, verified PolicyEngine reform parameters for use in the
    `reform` argument of calculate_household / household_reform_impact.

    Returns ~10 well-known UK and US parameters with their exact path,
    description, units (decimal rates vs annual £/$ amounts), and the current
    baseline_value resolved live from the policyengine parameter tree (so it
    is never stale). An entry with "live": false failed to resolve upstream —
    trust its live_error over its static description. Other parameter paths
    from the policyengine-uk/-us parameter trees also work, but are not
    listed here.
    """
    return core.pe_list_common_parameters()


@mcp.tool()
def population_reform_impact(
    country: str = "uk",
    reform: dict | None = None,
    year: int = 2026,
    dataset: str | None = None,
) -> dict:
    """Score a tax/benefit reform for the WHOLE population with the
    PolicyEngine microsimulation — the tool for questions like "what would
    equalising capital gains tax rates with income tax rates raise?".

    Runs baseline and reform simulations over representative household
    microdata (UK: enhanced FRS, ~54k households; US: Microcosm US 2024,
    policyengine's certified CPS-based default) and returns:
    - budgetary_impact_bn: change in government revenue net of spending, in
      £bn (UK) or $bn (US) PER YEAR; positive = the reform raises revenue.
    - household_net_income_change_bn, winner/loser counts, and per-income-
      decile average income changes.

    Args:
        country: 'uk' (default) or 'us'.
        reform: REQUIRED flat {parameter_path: value} dict, same shape as
            household_reform_impact. Example — equalise CGT with income tax
            rates: {"gov.hmrc.cgt.basic_rate": 0.20,
            "gov.hmrc.cgt.higher_rate": 0.40,
            "gov.hmrc.cgt.additional_rate": 0.45}. Rates are decimals.
        year: Simulation year (default 2026).
        dataset: Optional dataset name override (UK default:
            enhanced_frs_2023_24).

    Runtime: on the hosted server one call takes about two to three
    minutes (measured 15 Nov 2026, policyengine 6.11.1), so start it with
    start_job(tool="pe_population_impact"). The baseline is cached
    in-process, so a further reform in a warm process pays only the reform
    run. The ~6 s per run measured under policyengine 4.x no longer holds.
    The VERY FIRST call ever in an environment also
    downloads the microdata (~125MB; UK data is private and needs
    HUGGING_FACE_TOKEN) and builds a ~92MB per-year dataset file — allow a
    few extra minutes for that one call. Peak memory ~2GB.
    """
    return core.pe_population_impact(
        country=country, reform=reform, year=year, dataset=dataset,
    )


@mcp.tool()
def dynamic_reform_impact(
    country: str = "uk",
    reform: dict | None = None,
    year: int = 2026,
    dataset: str | None = None,
    max_iter: int = 250,
) -> dict:
    """Dynamic population score (issue #11): the OG-UK overlapping-
    generations model's long-run wage change becomes an EconomicAssumptions
    overlay applied as DIRECT INPUT SCALING — the reform simulation's
    employment-income arrays are multiplied by the wage factor through the
    engine's Dynamic(simulation_modifier=...) hook — and the reform is
    re-scored against the untouched stock baseline. (Input scaling, not a
    parameter overlay: uprating-parameter overrides are dead in population
    runs because the per-year microdata are pre-uprated at dataset build
    time; reforms touching gov.economic_assumptions.* are refused — they
    would double-drive the overlay's channel, and the input-uprating index
    paths among them are additionally inert; see the reform arg below.)

    The overlay carries only the reform/baseline RATIO from the macro
    model (the stock baseline already embeds the OBR forecast), so the
    static effect is never double-counted; a null macro result attaches no
    modifier and reduces this exactly to population_reform_impact.

    Args:
        country: 'uk' only (OG-UK is a UK model).
        reform: REQUIRED flat {parameter_path: value} dict, same shape as
            population_reform_impact. Must NOT touch
            gov.economic_assumptions.*: the overlay already carries the
            macro model's economic assumptions (an override would
            double-drive the channel), and the input-uprating index paths
            there are additionally inert in population runs — so such
            reforms are refused. Some paths in that namespace ARE live at
            simulation time; apply those via a static run if intended.
        year: Reform start year / microsim year (default 2026).
        dataset: Optional microdata dataset name override.
        max_iter: OG steady-state solver iteration cap (default 250).

    Runtime: ~two OG-UK steady-state solves (the baseline is cached
    in-process, but a cold solve takes >10 minutes) plus one microsim run.
    NOT AVAILABLE on the hosted server: oguk is deliberately excluded from
    the Modal image (a solve cannot fit the 600s request timeout), so this
    tool returns an actionable error there — run it locally instead, as
    the TWO-STEP pipeline (oguk needs its own environment until
    PSLmodels/OG-UK#68): in an OG env, `pe-macro og-score --reform '...'
    --json > og.json`; then `pe-macro dynamic-score --reform '...'
    --og-payload og.json`.

    Returns the microsim result plus the OG payload, the
    economic_assumptions factors, an `application` block describing the
    input scaling actually applied,
    and a common `score` block (model 'og+microsim').
    """
    # Errors — including the hosted "oguk not importable" case — surface as
    # MCP tool errors (isError=true), never as a successful result whose
    # payload happens to contain an "error" key; core raises the actionable
    # two-step guidance itself, so score_reform(model="og+microsim") gets
    # the identical behaviour.
    return core.dynamic_population_reform_impact(
        country=country, reform=reform, year=year, dataset=dataset,
        max_iter=max_iter,
    )


@mcp.tool()
def define_list_scenarios() -> dict:
    """List DEFINE-UK climate-policy scenarios (ecological stock-flow
    consistent model, UK; experimental).

    DEFINE-UK is LOCAL-ONLY: the upstream code is unlicensed and never
    hosted, so on the hosted server this returns installation and run
    instructions rather than results. Locally (adapter installed + cached
    run present) it returns the 22 curated scenarios across four blocks:
    power-sector regulation, housing regulation, green public investment,
    and mixed policy packages.
    """
    return core.define_list_scenarios()


@mcp.tool()
def define_scenario(name: str, horizon_years: int = 15) -> dict:
    """Run a DEFINE-UK climate-policy scenario and return annual DELTAS vs
    baseline (real GDP, emissions, unemployment, real consumption), from the 2027 policy start to 2040.

    Deltas only, by design: the model's baseline levels are not validated
    against outturns, and every result carries mandatory caveats (demand-led
    closure; emissions vintage divergence; experimental, oracle-gated).
    LOCAL-ONLY like the OG model — hosted calls return run instructions.
    score_reform does not accept this model: no statute mapping exists.

    Args:
        name: Scenario name from define_list_scenarios (e.g.
            "green_public_investment", "fossil_fuel_ban",
            "housing_regulation_subsidy").
        horizon_years: Annual delta horizon (default 15, which reaches the end of the run: 2027-2040).
    """
    return core.define_scenario(name, horizon_years=horizon_years)


@mcp.tool()
def define_scenario_incidence(
    scenario: str,
    year: int = 2030,
    income_concept: str = "disposable_income",
    define_payload: dict | None = None,
) -> dict:
    """Household-level incidence of a DEFINE-UK climate-policy scenario
    (experimental): who bears the scenario, household by household, through
    the automatic stabilizers.

    The scenario's income deltas (real household disposable income by
    default, or the real wage with income_concept="real_wage") become a
    pre-tax earnings factor at `year`, which scales the UK population
    microsimulation's employment-income inputs — same overlay pattern as
    frbus_shock_incidence / hank_shock_incidence. NOT reform scoring:
    score_reform does not accept model='define'.

    DEFINE-UK's local-only contract applies to the DELTAS: on the hosted
    server, pass define_payload — the unmodified output of `pe-macro
    define-scenario <name> --incidence --json` produced on a machine with
    the adapter — and the microsim leg runs hosted (only numbers travel,
    never the unlicensed upstream code). Without a payload on a host
    without the adapter, run instructions are returned.

    Args:
        scenario: Scenario name from define_list_scenarios.
        year: Calendar year of the delta path to apply (default 2030).
        income_concept: "disposable_income" (YD_HH% − P%) or "real_wage"
            (WR%).
        define_payload: Pre-computed define_scenario result with the
            incidence variables; must match `scenario`.
    """
    return core.define_scenario_incidence(
        scenario, year=year, income_concept=income_concept,
        define_payload=define_payload,
    )


if __name__ == "__main__":
    mcp.run(transport="stdio")
