"""Concepts: grounding answers in real data, tool design.

The catalog of tools that search_tools can find. Each one calls a free public API that needs
no key, so the agent can look a fact up instead of recalling or inventing it.

These tools only read. Anything that books or spends money must ask the user first.

Every function returns JSON for the model to read, and raises an error if it cannot answer.
_dispatch() in agent.py sends the error to the model. Results are trimmed to what is useful,
because everything a tool returns stays in the conversation and is paid for on later calls.
"""

import calendar
import json
import re
from datetime import date
from statistics import mean

# The OpenAI package already includes this HTTP client, so no new dependency is needed.
from openai import DefaultHttpxClient

from tool_search import Tool

# Always set a timeout: without one, a slow API would hang the whole agent.
http = DefaultHttpxClient(timeout=10, headers={"User-Agent": "travel-agent-code-lab/0.1"})


def _get(url: str, **params):
    """GET a URL and return its JSON, or None if the API has no data (204 No Content)."""
    response = http.get(url, params=params)
    if response.status_code == 204:
        return None
    if response.status_code != 200:
        # Include the API's own explanation, so the model can correct its arguments.
        raise RuntimeError(f"API returned {response.status_code}: {response.text[:200]}")
    return response.json()


def _code(value: str, length: int, kind: str) -> str:
    """Check a country or currency code. It becomes part of a URL, so don't trust it."""
    code = value.strip().upper()
    if not re.fullmatch(rf"[A-Z]{{{length}}}", code):
        raise ValueError(f"{kind} must be {length} letters, got {value!r}")
    return code


# The model reads this in the error and tries again, so say what to do next. Naming the towns
# matters because one town cannot speak for a whole region.
_PICK_A_TOWN = (
    "For an island or region, call again with one or two popular tourist towns there, "
    "and tell the user which towns you used."
)


def _find_city(city: str, country_code: str) -> dict:
    """Turn a city name into coordinates, which the weather APIs need.

    The API returns one point per place. That can stand for a town, but not for an island: the
    point for Maui is 1,619 m up a volcano, far colder and wetter than the coast.

    So refuse anything that is not a town, and let the model choose one. It knows the
    conversation, and this code does not. Don't use the next result instead: results share a
    name, not a location. For Bali, the next one is Balikpapan, a city on another island.
    """
    data = _get(
        "https://geocoding-api.open-meteo.com/v1/search",
        name=city, countryCode=_code(country_code, 2, "country_code"), count=1,
    )
    if not data.get("results"):
        raise ValueError(f"No city called {city!r} found in {country_code}. {_PICK_A_TOWN}")
    place = data["results"][0]
    # Codes for towns and cities all start with PPL ("populated place"). An island is ISL.
    if not place.get("feature_code", "").startswith("PPL"):
        raise ValueError(f"{place['name']!r} is not a town or city. {_PICK_A_TOWN}")
    return place


def _place_name(place: dict) -> str:
    """The place that was matched. The model can then notice if it is the wrong Paris."""
    return ", ".join(filter(None, [place["name"], place.get("admin1"), place.get("country")]))


def get_weather_forecast(city: str, country_code: str, days: int) -> str:
    # The schema asks for 1 to 16, but check it here too: model output is untrusted input.
    if not 1 <= days <= 16:
        raise ValueError("days must be from 1 to 16. For later dates use get_past_weather.")
    place = _find_city(city, country_code)
    daily = _get(
        "https://api.open-meteo.com/v1/forecast",
        latitude=place["latitude"], longitude=place["longitude"], timezone="auto",
        forecast_days=days,
        daily="temperature_2m_max,temperature_2m_min,precipitation_probability_max",
    )["daily"]
    return json.dumps({
        "place": _place_name(place),
        "days": [
            {"date": day, "high_c": high, "low_c": low, "rain_chance_percent": rain}
            for day, high, low, rain in zip(
                daily["time"], daily["temperature_2m_max"], daily["temperature_2m_min"],
                daily["precipitation_probability_max"],
            )
        ],
        "source": "Open-Meteo",
    })


def get_past_weather(city: str, country_code: str, month: int) -> str:
    if not 1 <= month <= 12:
        raise ValueError("month must be from 1 to 12")
    place = _find_city(city, country_code)
    year = date.today().year - 1  # the latest year that is sure to have the whole month
    last_day_of_month = calendar.monthrange(year, month)[1]
    daily = _get(
        "https://archive-api.open-meteo.com/v1/archive",
        latitude=place["latitude"], longitude=place["longitude"], timezone="auto",
        start_date=f"{year}-{month:02}-01", end_date=f"{year}-{month:02}-{last_day_of_month}",
        daily="temperature_2m_max,temperature_2m_min,precipitation_sum",
    )["daily"]
    return json.dumps({
        "place": _place_name(place),
        "month": f"{year}-{month:02}",
        "average_high_c": round(mean(daily["temperature_2m_max"]), 1),
        "average_low_c": round(mean(daily["temperature_2m_min"]), 1),
        "days_with_rain": sum(mm >= 1 for mm in daily["precipitation_sum"]),
        "note": "What happened in one past year. A guide, not a forecast.",
        "source": "Open-Meteo",
    })


def convert_currency(amount: float, from_currency: str, to_currency: str) -> str:
    source = _code(from_currency, 3, "from_currency")
    target = _code(to_currency, 3, "to_currency")
    data = _get(f"https://api.frankfurter.dev/v2/rate/{source}/{target}")
    # Do the arithmetic here. Models make mistakes with it, and code does not.
    return json.dumps({
        "amount": amount, "from": source, "to": target,
        "converted": round(amount * data["rate"], 2),
        "rate": data["rate"], "rate_date": data["date"],
        "note": "Reference rate. Banks and cards charge more.",
        "source": "Frankfurter",
    })


def get_public_holidays(country_code: str, year: int) -> str:
    country = _code(country_code, 2, "country_code")
    holidays = _get(f"https://nagerholidays.com/api/v4/Holidays/{country}/{int(year)}")
    if holidays is None:
        # "No data" is not "no holidays". Say so, or the model may report the second.
        raise LookupError(f"The holiday service has no data for {country}")
    return json.dumps({
        "country": country,
        "holidays": [
            {"date": h["date"], "name": h["name"], "nationwide": h["nationalHoliday"]}
            for h in holidays
        ],
        "source": "Nager.Date",
    })


def _definition(name: str, description: str, properties: dict) -> dict:
    """Build a strict-mode definition, where every property must be required."""
    return {
        "type": "function",
        "name": name,
        "description": description,
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        },
    }


# This asks for a town, but the model may still send an island. _find_city() enforces it.
_CITY = {
    "type": "string",
    "description": (
        "Name of one town or city only, such as 'Kyoto'. Not an island or region: for those, "
        "choose a popular tourist town there, such as 'Kihei' for Maui."
    ),
}
_COUNTRY = {"type": "string", "description": "Two-letter ISO country code, such as 'JP'."}
_CURRENCY = {"type": "string", "description": "Three-letter ISO currency code, such as 'JPY'."}

# search_tools matches the words in these descriptions, so a description now has two jobs:
# help the model use the tool, and help the search find it. Use the words a search would use.
CATALOG = [
    Tool(
        definition=_definition(
            name="get_weather_forecast",
            description=(
                "Get the daily weather forecast for a city: temperature and chance of rain. "
                "Covers today and up to 15 days ahead. For later trips use get_past_weather."
            ),
            properties={
                "city": _CITY,
                "country_code": _COUNTRY,
                "days": {"type": "integer", "description": "Days to return, from 1 to 16."},
            },
        ),
        run=get_weather_forecast,
    ),
    Tool(
        definition=_definition(
            name="get_past_weather",
            description=(
                "Get the weather a city had in a given month last year: average temperature and "
                "rainy days. Shows the climate to expect, or the best season to visit, for trips "
                "too far ahead to forecast."
            ),
            properties={
                "city": _CITY,
                "country_code": _COUNTRY,
                "month": {"type": "integer", "description": "Month number, from 1 to 12."},
            },
        ),
        run=get_past_weather,
    ),
    Tool(
        definition=_definition(
            name="convert_currency",
            description=(
                "Convert an amount of money between currencies at the latest exchange rate. "
                "Useful for budgets and prices abroad."
            ),
            properties={
                "amount": {"type": "number", "description": "Amount to convert."},
                "from_currency": _CURRENCY,
                "to_currency": _CURRENCY,
            },
        ),
        run=convert_currency,
    ),
    Tool(
        definition=_definition(
            name="get_public_holidays",
            description=(
                "List the public holidays in a country for a year, such as national and bank "
                "holidays. Useful for avoiding crowds and closures when choosing travel dates."
            ),
            properties={
                "country_code": _COUNTRY,
                "year": {"type": "integer", "description": "Four-digit year."},
            },
        ),
        run=get_public_holidays,
    ),
]
