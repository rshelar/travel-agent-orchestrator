"""Concepts: observability, collecting data for evals.

Records every search_tools call the model makes, so you can see what it searched for and why.
Each line of the log file is one JSON object. Watch it from a second terminal while you chat:

    tail -f search_log.jsonl

Is this an eval? Not yet. A log says what happened. An eval also knows what should have
happened, and scores the difference. Real prompts from this log make good eval cases once a
person has added the right answer to each.

What to look for:

    Bad query:     the query does not fit the user's message. Improve the search_tools
                   description or the system prompt.
    Bad match:     the query is sensible, but the wrong tools were loaded. Improve the tool
                   descriptions or the ranking in Toolbox.search().
    Missed search: the model answered from memory. This log CANNOT show it, because no search
                   means no line. Finding those needs an eval that expects a search.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

# Holds what users typed, which can be personal, so .gitignore excludes it. A real product
# would also limit who can read it, remove personal data and delete old entries.
LOG_FILE = Path(__file__).parent / "search_log.jsonl"


def log_search(
    *, model: str, response_id: str, user_message: str | None, arguments: str, output: str
) -> None:
    """Append one search to the log."""
    result = json.loads(output)
    entry = {
        "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": model,  # results are only comparable for the same model
        "response_id": response_id,  # finds the full conversation in OpenAI's logs
        "user_message": user_message,
        # Exactly what the model wrote. It may not be valid JSON, and that is worth seeing.
        "arguments": arguments,
        "loaded": [tool["name"] for tool in result.get("loaded", [])],
        "error": result.get("error"),
    }
    with LOG_FILE.open("a", encoding="utf-8") as file:
        file.write(json.dumps(entry, ensure_ascii=False) + "\n")
