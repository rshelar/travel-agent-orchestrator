"""Concepts: tool search, progressive disclosure, tool calling.

Why search for tools?

    The model can only call tools whose definitions it has been sent, and every definition
    costs tokens on every model call. A travel company may have hundreds of tools. Sending
    them all is slow and expensive, and the model gets worse at picking the right one.

    So the agent starts with a few core tools. One of them, search_tools, looks through a
    catalog of the rest. This is progressive disclosure: show the model a little, and let it
    ask for more when it needs it.

Two sets of tools:

    Core tools:        sent on every call, from the first.
    Discovered tools:  sent on every call after a search finds them, for the whole session.

    user: "Will it rain in Kyoto this week?"
      -> model call 1: search_tools("weather forecast")   -> get_weather_forecast is loaded
      -> model call 2: get_weather_forecast("Kyoto", ...) -> the real forecast
      -> model call 3: "Pack an umbrella for Tuesday"

    Discovery costs one extra model call. That is the price of the smaller starting set.
"""

import json
import re
from collections.abc import Callable
from typing import NamedTuple

MAX_RESULTS = 3


class Tool(NamedTuple):
    """Both halves of a tool: what the model reads, and what this program runs."""

    definition: dict
    run: Callable[..., str]

    @property
    def name(self) -> str:
        return self.definition["name"]


# The model cannot search for something it does not know exists. The description therefore
# names the kinds of tool in the catalog. Update it when a new kind is added.
SEARCH_TOOLS_TOOL = {
    "type": "function",
    "name": "search_tools",
    "description": (
        "Find and load more tools. The catalog has tools for live travel facts: weather "
        "forecasts, past weather by month, currency conversion and public holidays. "
        "Search when no tool you already have can answer. Matching tools are loaded, and "
        "you can call them from your next step until the end of the session."
    ),
    "strict": True,
    "parameters": {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "Keywords for one capability, such as 'currency exchange rate'.",
            },
        },
        "required": ["query"],
        "additionalProperties": False,
    },
}

_IGNORED_WORDS = set("a an and any for from get in is it of on or the to tool what will with".split())


def _words(text: str) -> set[str]:
    """Split text into lowercase words, dropping a final 's' so 'holidays' finds 'holiday'."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {w.removesuffix("s") for w in words if w not in _IGNORED_WORDS}


class Toolbox:
    """The tools one session can use: the core set, plus whatever it has discovered.

    Discovered tools belong to a session, so each session needs its own Toolbox. A shared
    global would leak one user's discoveries into another user's session.
    """

    def __init__(self, core: list[Tool], catalog: list[Tool]):
        search_tool = Tool(definition=SEARCH_TOOLS_TOOL, run=self.search)
        self._catalog = {tool.name: tool for tool in catalog}
        # Starts as the core set and grows. A dict keeps insertion order, so new tools
        # always go at the end and finding the same tool twice changes nothing.
        self._loaded = {tool.name: tool for tool in [*core, search_tool]}

    def definitions(self) -> list[dict]:
        """The definitions to send with the next model call."""
        return [tool.definition for tool in self._loaded.values()]

    def find(self, name: str) -> Tool:
        """Return a loaded tool, or raise an error that tells the model what to do."""
        if name in self._loaded:
            return self._loaded[name]
        if name in self._catalog:
            # The model guessed the name without seeing the definition, so its arguments
            # are guesses too. Make it load the tool first.
            raise LookupError(f"Tool {name} is not loaded. Call search_tools to load it.")
        raise LookupError(f"Unknown tool: {name}")

    def search(self, query: str) -> str:
        """Load the best matches, and tell the model which tools it can now call.

        Tools are ranked by how many query words appear in their name and description. This
        is easy to follow, but it matches words, not meaning: "umbrella" does not find the
        weather tool. Larger catalogs use BM25 (better keyword ranking) or embeddings
        (matching by meaning).
        """
        wanted = _words(query)
        # Score every tool in the catalog. `&` on two sets keeps the words found in both, and
        # len() counts them, so the score is the number of query words the tool mentions.
        # For the query "rain forecast for Kyoto", wanted is {"rain", "forecast", "kyoto"}:
        #
        #     get_weather_forecast   shares rain, forecast   score 2
        #     get_past_weather       shares forecast         score 1
        #     convert_currency       shares nothing          score 0
        #     get_public_holidays    shares nothing          score 0
        #
        # This is not all-or-nothing: no tool mentions "kyoto", and the right one still wins.
        # Nothing is selected here. The lines below sort by score, drop the zeros and keep
        # the top MAX_RESULTS.
        #
        # The weakness is that one shared word is enough to match, and every word counts the
        # same. "flight prices" finds convert_currency, whose description mentions "prices".
        scored = [
            (len(wanted & _words(f"{tool.name} {tool.definition['description']}")), tool)
            for tool in self._catalog.values()
        ]
        # sorted() is stable, so tools with equal scores stay in catalog order.
        ranked = sorted(scored, key=lambda pair: pair[0], reverse=True)
        matches = [tool for score, tool in ranked if score > 0][:MAX_RESULTS]

        if not matches:
            # Finding nothing is a normal answer, not an error. Say what to do next, or the
            # model may fill the gap by inventing the fact it was looking for.
            return json.dumps({
                "loaded": [],
                "message": "No tools matched. Try other keywords once. If there is still no "
                           "match, tell the user you cannot look this up.",
            })

        for tool in matches:
            self._loaded[tool.name] = tool
        # Only names and descriptions go in the result. The full definitions reach the model
        # through definitions(), because the API lets it call only what is in `tools`.
        return json.dumps({
            "loaded": [
                {"name": t.name, "description": t.definition["description"]} for t in matches
            ]
        })
