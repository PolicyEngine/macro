"""The household tools give the model numbers and refuse other text.

policyengine.py is replaced by a stand-in that records the household it is
given. The UK and US models are the real ones, because they say which
variables are numbers.
"""

import asyncio
import copy
import json
from types import SimpleNamespace

import pytest
from click.testing import CliRunner
from mcp.shared.memory import create_connected_server_and_client_session

from policyengine_macro import core, mcp_server
from policyengine_macro.cli import main

REFORM = {"gov.a.rate": 0.21}
REQUESTS = {
    "uk": {
        "country": "uk",
        "year": 2026,
        "people": [{"age": 35, "employment_income": 30_000}, {"age": 5}],
        "benunit": {"would_claim_child_benefit": True},
        "household": {"council_tax": 1_200, "region": "NORTH_WEST"},
    },
    "us": {
        "country": "us",
        "year": 2026,
        "people": [{"age": 35, "employment_income": 30_000}, {"age": 5}],
        "tax_unit": {
            "adjusted_gross_income": 1_200,
            "filing_status": "HEAD_OF_HOUSEHOLD",
        },
        "household": {"state_code": "NY", "county_fips": "36061"},
        "spm": {"geography_kind": "county"},
    },
}
# Each number in the two requests. The group variables are in one model only.
PLACES = [
    ("uk", ("people", 0, "employment_income")),
    ("uk", ("people", 1, "age")),
    ("uk", ("household", "council_tax")),
    ("us", ("people", 0, "employment_income")),
    ("us", ("people", 1, "age")),
    ("us", ("tax_unit", "adjusted_gross_income")),
]
OTHER_TEXT = ["abc", "12 apples", "1,200", "nan", ""]


class Answer(dict):
    """Part of policyengine.py's answer. Any output it doesn't name is 0."""

    def __missing__(self, name):
        return 0

    __getattr__ = dict.__getitem__


@pytest.fixture(scope="module")
def us_system():
    from policyengine_us.system import system

    return system


@pytest.fixture(scope="module")
def uk_system():
    from policyengine_uk.system import system

    return system


@pytest.fixture
def given_to_the_model(monkeypatch, us_system, uk_system):
    """The households the tools give policyengine.py."""
    received = []

    def calculate_household(**given):
        received.append(given)
        income = given["people"][0]["employment_income"]
        return Answer(
            person=[Answer() for _ in given["people"]],
            household=Answer(
                hbai_household_net_income=income, household_net_income=income
            ),
            benunit=Answer(),
            tax_unit=Answer(),
            spm_unit=Answer(),
            provenance={},
        )

    model = SimpleNamespace(calculate_household=calculate_household)
    monkeypatch.setattr(core, "_import_pe", lambda: SimpleNamespace(uk=model, us=model))
    return received


def as_given(country, reform=None):
    """What policyengine.py is given for the country's ordinary request."""
    request = copy.deepcopy(REQUESTS[country])
    del request["country"]
    return request | {"reform": reform}


def with_value(country, place, value):
    """The country's request with this value at one place."""
    request = copy.deepcopy(REQUESTS[country])
    record = request
    *steps, name = place
    for step in steps:
        record = record[step]
    record[name] = value
    return request


def value_at(country, place):
    value = REQUESTS[country]
    for step in place:
        value = value[step]
    return value


def refusal(place):
    location = "/".join(str(step) for step in place)
    return f"Value at `{location}` must be a number, but it is text."


def call(tool, arguments):
    """Call a tool as an MCP client does."""

    async def run():
        server = mcp_server.mcp._mcp_server
        async with create_connected_server_and_client_session(server) as client:
            return await client.call_tool(tool, arguments)

    return asyncio.run(run())


def answer(tool, arguments):
    result = call(tool, arguments)
    assert not result.isError, result.content
    return json.loads(result.content[0].text)


def error(tool, arguments):
    result = call(tool, arguments)
    assert result.isError
    return result.content[0].text


@pytest.mark.parametrize("country", ["uk", "us"])
def test_an_ordinary_household_is_unchanged(given_to_the_model, country):
    out = answer("calculate_household", REQUESTS[country])
    assert out["summary"]["household_net_income"] == 30_000
    assert given_to_the_model == [as_given(country)]


@pytest.mark.parametrize("country", ["uk", "us"])
def test_an_ordinary_reform_impact_is_unchanged(given_to_the_model, country):
    out = answer("household_reform_impact", REQUESTS[country] | {"reform": REFORM})
    assert out["reform"] == REFORM
    assert out["net_income_change"] == 0
    assert given_to_the_model == [as_given(country), as_given(country, REFORM)]


@pytest.mark.parametrize(("country", "place"), PLACES)
def test_number_text_reaches_the_model_as_the_number(
    given_to_the_model, country, place
):
    text = with_value(country, place, str(value_at(country, place)))
    from_text = answer("calculate_household", text)
    from_number = answer("calculate_household", REQUESTS[country])
    assert from_text["summary"] == from_number["summary"]
    assert given_to_the_model == [as_given(country), as_given(country)]


@pytest.mark.parametrize("country", ["uk", "us"])
def test_number_text_reaches_both_runs_of_a_reform_impact(given_to_the_model, country):
    text = with_value(country, ("people", 0, "employment_income"), "30000")
    out = answer("household_reform_impact", text | {"reform": REFORM})
    assert out["net_income_change"] == 0
    assert given_to_the_model == [as_given(country), as_given(country, REFORM)]


@pytest.mark.parametrize("text", OTHER_TEXT)
@pytest.mark.parametrize(("country", "place"), PLACES)
def test_other_text_is_refused_before_the_model(
    given_to_the_model, country, place, text
):
    request = with_value(country, place, text)
    assert refusal(place) in error("calculate_household", request)
    assert refusal(place) in error(
        "household_reform_impact", request | {"reform": REFORM}
    )
    assert given_to_the_model == []


@pytest.mark.parametrize("name", ["id", "employment_incme"])
def test_a_name_the_model_lacks_is_left_to_policyengine(given_to_the_model, name):
    """policyengine.py ignores an id, and refuses a misspelt name itself."""
    request = with_value("uk", ("people", 0, name), "abc")
    answer("calculate_household", request)
    [given] = given_to_the_model
    assert given["people"] == request["people"]


def test_a_year_may_be_number_text_but_no_other(given_to_the_model):
    answer("calculate_household", REQUESTS["uk"] | {"year": "2026"})
    assert given_to_the_model == [as_given("uk")]
    for text in OTHER_TEXT:
        assert "year" in error("calculate_household", REQUESTS["uk"] | {"year": text})
    assert given_to_the_model == [as_given("uk")]


def test_the_tools_own_errors_are_unchanged(given_to_the_model, monkeypatch):
    assert "country is required" in error("calculate_household", {})
    assert "people is required" in error("calculate_household", {"country": "uk"})

    def fail(**_):
        raise ValueError("a detail of the calculation")

    model = SimpleNamespace(calculate_household=fail)
    monkeypatch.setattr(core, "_import_pe", lambda: SimpleNamespace(uk=model))
    assert "a detail of the calculation" in error(
        "calculate_household", REQUESTS["uk"]
    )
    assert given_to_the_model == []


@pytest.mark.parametrize("command", ["household", "household-impact"])
def test_the_command_line_says_what_must_be_a_number(given_to_the_model, command):
    def run(income):
        people = [{"age": 35, "employment_income": income}]
        options = ["--country", "uk", "--people", json.dumps(people)]
        options += ["--reform", json.dumps(REFORM), "--json"]
        return CliRunner().invoke(main, [command, *options])

    refused = run("abc")
    assert refused.exit_code == 1
    assert refusal(("people", 0, "employment_income")) in refused.output
    assert given_to_the_model == []

    assert run("30000").exit_code == 0
    assert all(
        given["people"] == [{"age": 35, "employment_income": 30_000}]
        for given in given_to_the_model
    )
