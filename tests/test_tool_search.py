"""Concepts: testing tool search, testing tools without the network.

Two things need checking: that a search loads the right tools for the rest of the session, and
that each catalog tool copes with what its API returns. FakeHttp stands in for the APIs, so
these tests cannot fail because a website is down.
"""

import json
from types import SimpleNamespace as NS

import pytest

import agent
import travel_tools
from test_agent import call, model, reply, text, user  # noqa: F401  (model, user: fixtures)


def names(definitions):
    return [d["name"] for d in definitions]


def loaded_by(query):
    return names(json.loads(agent.new_toolbox().search(query))["loaded"])


@pytest.fixture
def api(monkeypatch):
    """Script API replies as (status, body) pairs, and record the requests."""

    def install(*replies):
        replies, requests = iter(replies), []

        def get(url, params):
            requests.append((url, params))
            status, body = next(replies)
            return NS(status_code=status, text=json.dumps(body), json=lambda: body)

        monkeypatch.setattr(travel_tools, "http", NS(get=get))
        return requests

    return install


KYOTO = (200, {"results": [
    {"name": "Kyoto", "admin1": "Kyoto", "country": "Japan", "latitude": 35, "longitude": 135,
     "feature_code": "PPLA"},
]})
# The real reply for Maui: one point on the side of a volcano, 1,619 m up.
MAUI = (200, {"results": [
    {"name": "Maui", "admin1": "Hawaii", "country": "United States", "latitude": 20.77024,
     "longitude": -156.26816, "elevation": 1619, "feature_code": "ISL"},
]})
RATE = (200, {"date": "2026-12-28", "rate": 150.0})
CONVERT = {"amount": 300, "from_currency": "USD", "to_currency": "JPY"}


# --- search -----------------------------------------------------------------


@pytest.mark.parametrize(
    "query, expected",
    [
        ("weather forecast", "get_weather_forecast"),
        ("best season to visit", "get_past_weather"),
        ("currency exchange rate", "convert_currency"),
        ("National HOLIDAY", "get_public_holidays"),
    ],
)
def test_search_ranks_the_right_tool_first(query, expected):
    assert loaded_by(query)[0] == expected


@pytest.mark.parametrize("query", ["", "the", "submarine", "umbrella"])
def test_search_without_a_match_loads_nothing(query):
    toolbox = agent.new_toolbox()
    before = toolbox.definitions()
    assert "No tools matched" in toolbox.search(query)
    assert toolbox.definitions() == before


def test_discovered_tool_is_callable_and_stays_for_later_turns(model, user, api):  # noqa: F811
    api(RATE)
    fake = model(
        reply(text("Hi")),
        reply(call("search_tools", {"query": "currency"})),
        reply(call("convert_currency", CONVERT)),
        reply(text("45,000 yen")),
        reply(text("You're welcome")),
    )
    user("What is $300 in yen?", "Thanks", "exit")
    agent.run()

    has_tool = ["convert_currency" in names(c["tools"]) for c in fake.calls]
    assert has_tool == [False, False, True, True, True]
    assert json.loads(fake.calls[3]["input"][0]["output"])["converted"] == 45000


def test_searching_twice_does_not_duplicate_tools():
    toolbox = agent.new_toolbox()
    toolbox.search("currency")
    once = toolbox.definitions()
    toolbox.search("currency")
    assert toolbox.definitions() == once


def test_discoveries_do_not_leak_between_sessions():
    agent.new_toolbox().search("currency")
    assert "convert_currency" not in names(agent.new_toolbox().definitions())


def test_catalog_tool_must_be_loaded_before_use(api):
    requests = api()
    output, ok = agent._dispatch(agent.new_toolbox(), "convert_currency", json.dumps(CONVERT))
    assert not ok
    assert "Call search_tools" in json.loads(output)["error"]
    assert requests == []


# --- search log -------------------------------------------------------------


def test_each_search_is_logged_with_the_message_that_led_to_it(model, user, tmp_path):  # noqa: F811
    model(
        reply(text("Hi")),
        # The second search comes after tool results have replaced the user's message.
        reply(call("search_tools", {"query": "currency"})),
        reply(call("search_tools", {"query": "submarine"})),
        reply(call("search_tools", "{bad")),
        reply(call("load_user_profiles")),
        reply(text("Done")),
    )
    user("What is $300 in yen?", "exit")
    agent.run()

    entries = [json.loads(x) for x in (tmp_path / "search_log.jsonl").read_text().splitlines()]
    assert [e["user_message"] for e in entries] == ["What is $300 in yen?"] * 3
    assert [e["arguments"] for e in entries] == [
        '{"query": "currency"}', '{"query": "submarine"}', "{bad"
    ]
    assert [e["loaded"] for e in entries] == [["convert_currency"], [], []]
    assert [e["response_id"] for e in entries] == ["r2", "r3", "r4"]
    assert entries[0]["error"] is None
    assert "JSONDecodeError" in entries[2]["error"]


# --- catalog tools ----------------------------------------------------------


def test_weather_forecast(api):
    requests = api(KYOTO, (200, {"daily": {
        "time": ["2026-12-29"], "temperature_2m_max": [9], "temperature_2m_min": [2],
        "precipitation_probability_max": [45],
    }}))
    result = json.loads(travel_tools.get_weather_forecast("Kyoto", "jp", 1))
    assert result["place"] == "Kyoto, Kyoto, Japan"
    assert result["days"] == [
        {"date": "2026-12-29", "high_c": 9, "low_c": 2, "rain_chance_percent": 45}
    ]
    assert requests[0][1]["countryCode"] == "JP"
    assert requests[1][1]["latitude"] == 35


def test_past_weather_summarizes_the_month(api):
    requests = api(KYOTO, (200, {"daily": {
        "temperature_2m_max": [10, 20], "temperature_2m_min": [0, 5],
        "precipitation_sum": [0.2, 7],
    }}))
    result = json.loads(travel_tools.get_past_weather("Kyoto", "JP", 4))
    assert (result["average_high_c"], result["average_low_c"]) == (15, 2.5)
    assert result["days_with_rain"] == 1
    assert requests[1][1]["end_date"].endswith("-04-30")


def test_public_holidays(api):
    api((200, [{"date": "2027-01-01", "name": "New Year's Day", "nationalHoliday": True}]))
    result = json.loads(travel_tools.get_public_holidays("JP", 2027))
    assert result["holidays"] == [
        {"date": "2027-01-01", "name": "New Year's Day", "nationwide": True}
    ]


def test_missing_holiday_data_is_not_reported_as_no_holidays(api):
    api((204, None))
    with pytest.raises(LookupError, match="no data for IN"):
        travel_tools.get_public_holidays("IN", 2027)


def test_unknown_city_is_an_error(api):
    api((200, {}))
    # Some regions, such as Tuscany, are not found at all, so this error must help too.
    with pytest.raises(ValueError, match="No city called 'Nowhere'.*popular tourist towns"):
        travel_tools.get_weather_forecast("Nowhere", "JP", 1)


@pytest.mark.parametrize(
    "name, arguments",
    [
        ("get_weather_forecast", {"city": "Maui", "country_code": "US", "days": 1}),
        ("get_past_weather", {"city": "Maui", "country_code": "US", "month": 4}),
    ],
)
def test_island_is_refused_and_the_model_is_told_to_pick_a_town(api, name, arguments):
    requests = api(MAUI)
    toolbox = agent.new_toolbox()
    toolbox.search("weather")
    output, ok = agent._dispatch(toolbox, name, json.dumps(arguments))
    assert not ok
    error = json.loads(output)["error"]
    assert "'Maui' is not a town" in error
    assert "popular tourist towns" in error
    assert len(requests) == 1  # only the place lookup: no weather was fetched


def test_place_of_unknown_kind_is_refused(api):
    place = {"name": "Somewhere", "latitude": 1, "longitude": 1}  # no feature_code
    requests = api((200, {"results": [place]}))
    with pytest.raises(ValueError, match="not a town"):
        travel_tools.get_past_weather("Somewhere", "US", 4)
    assert len(requests) == 1


@pytest.mark.parametrize(
    "tool, args",
    [
        (travel_tools.get_weather_forecast, ("Kyoto", "JP", 17)),
        (travel_tools.get_past_weather, ("Kyoto", "JP", 13)),
        (travel_tools.get_public_holidays, ("../x", 2027)),
        (travel_tools.convert_currency, (1, "USD", "JPY/x")),
    ],
)
def test_invalid_arguments_are_rejected_before_any_request(api, tool, args):
    requests = api()
    with pytest.raises(ValueError):
        tool(*args)
    assert requests == []


def test_api_failure_goes_back_to_the_model(api):
    api((422, {"message": "invalid currency: ZZZ"}))
    toolbox = agent.new_toolbox()
    toolbox.search("currency")
    output, ok = agent._dispatch(
        toolbox, "convert_currency", json.dumps({**CONVERT, "to_currency": "ZZZ"})
    )
    assert not ok
    assert "invalid currency: ZZZ" in json.loads(output)["error"]
