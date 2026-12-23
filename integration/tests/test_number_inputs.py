"""Number inputs in a household must be numbers."""

import copy
import math

import pytest

from policyengine_macro.number_inputs import (
    NumberInputError,
    parse_number_text,
    read_number_inputs,
)

HOUSEHOLD = {
    "people": {
        "abc": {
            "age": {"2026": 40},
            "employment_income": {"2026": "1200", "2027": None},
            "is_disabled": {"2026": True},
        }
    },
    "households": {
        "home": {
            "members": ["abc"],
            "state_name": {"2026": "CA"},
            "county_fips": {"2026": "06037"},
        }
    },
    "axes": [[{"name": "employment_income", "min": 0, "max": 9, "count": 2}]],
}


@pytest.fixture(scope="module")
def us_system():
    from policyengine_us.system import system

    return system


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("1200", 1200),
        (" 12.5 ", 12.5),
        ("-3", -3),
        (".5", 0.5),
        ("1e3", 1000.0),
        ("Infinity", math.inf),
        ("12." + "0" * 97, 12.0),
    ],
)
def test__parse_number_text__reads_one_written_number(text, number):
    assert parse_number_text(text) == number


@pytest.mark.parametrize(
    "text",
    ["", " ", "abc", "12 apples", "1,200", "1_000", "nan", "1e999", "1\n"]
    + ["1" * 101, "\u0661"],
)
def test__parse_number_text__refuses_other_text(text):
    assert parse_number_text(text) is None


def test__read_number_inputs__replaces_number_text_only(us_system):
    given = copy.deepcopy(HOUSEHOLD)

    result = read_number_inputs(given, us_system)

    expected = copy.deepcopy(HOUSEHOLD)
    expected["people"]["abc"]["employment_income"]["2026"] = 1200
    assert result == expected
    assert given == HOUSEHOLD


@pytest.mark.parametrize(
    "household",
    [
        {"people": {"you": {"age": {"2026": "abc"}}}},
        {"people": {"you": {"age": {"2025": 1, "2026": "abc"}}}},
        {"people": {"you": {"age": "abc"}}},
        {"people": {"you": {"age": {"2026": ["abc"]}}}},
        {"people": {"you": {"unknown": {"2026": "abc"}}}},
        {"people": {"state_name": {"age": {"2026": "abc"}}}},
        {"people": "abc"},
        {"person": {"age": {"2026": "abc"}}},
        {"age": {"2026": "abc"}},
        {"age": "abc"},
    ],
)
def test__read_number_inputs__refuses_text_wherever_it_is(
    household, us_system
):
    with pytest.raises(NumberInputError, match="must be a number") as error:
        read_number_inputs(household, us_system)
    assert "abc" not in str(error.value)


@pytest.mark.parametrize(
    "value", ["person", "Earnings ($)", "3", 3, None, ["abc"], {"a": "abc"}]
)
def test__an_axis_field_the_engine_does_not_read__is_left_alone(
    value, us_system
):
    axis = {"name": "employment_income", "min": 0, "max": 9, "count": 2}
    household = {"axes": [[axis | {"target": value}]]}
    given = copy.deepcopy(household)

    assert read_number_inputs(household, us_system) == given
    assert household == given


@pytest.mark.parametrize("field", ["min", "max", "count", "index"])
def test__text_in_an_axis_number_field__must_write_a_number(field, us_system):
    axis = {
        "name": "employment_income",
        "period": "2026",
        "min": 0,
        "max": 9,
        "count": 2,
    }

    result = read_number_inputs({"axes": [[axis | {field: "3"}]]}, us_system)

    assert result == {"axes": [[axis | {field: 3}]]}
    for refused in ("abc", ["abc"], {"2026": "abc"}):
        with pytest.raises(NumberInputError) as error:
            read_number_inputs(
                {"axes": [[axis | {field: refused}]]}, us_system
            )
        assert "abc" not in str(error.value)
