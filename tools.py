"""Concepts: tool design, validating model output.

A tool has two halves. The definition is what the model reads to decide when and how to
call it. The implementation is ordinary Python that this program runs. The model never runs
code itself: it only asks, so the implementation checks what it asked for before acting.
"""

import json
import re
from pathlib import Path

from schemas.profile import UserProfile
from schemas.travel_plan import TravelPlan

# ---------------------------------------------------------------------------
# Tool definitions (passed to OpenAI)
# ---------------------------------------------------------------------------

LOAD_USER_PROFILES_TOOL = {
    "type": "function",
    "name": "load_user_profiles",
    "description": (
        "Load all user profiles. "
        "Returns a list of profiles containing each user's name, location, "
        "travel preferences, budget, and available time."
    ),
    "strict": True,
    "parameters": {
        "type": "object",
        "properties": {},
        "required": [],
        "additionalProperties": False,
    },
}

SAVE_TRAVEL_PLAN_TOOL = {
    "type": "function",
    "name": "save_travel_plan",
    "description": (
        "Validate and save the final travel plan to a file. "
        "Call this only when the user has confirmed they are ready for their final plan."
    ),
    "strict": True,
    "parameters": {
        "type": "object",
        "properties": {
            "user_name":        {"type": "string", "description": "Name of the user this plan is for."},
            "destination":      {"type": "string", "description": "Travel destination."},
            "activities":       {"type": "array", "items": {"type": "string"}, "description": "List of recommended activities."},
            "accommodation":    {"type": "string", "description": "Lodging recommendation."},
            "transportation":   {"type": "string", "description": "How the user will get there and get around."},
            "estimated_budget": {"type": "string", "description": "Total estimated cost."},
            "travel_dates":     {"type": ["string", "null"], "description": "Suggested travel dates or timeframe. Null if not discussed."},
            "notes":            {"type": ["string", "null"], "description": "Personalised tips based on the user profile. Null if none."},
        },
        # Strict mode needs every field listed here; optional ones are nullable instead.
        "required": [
            "user_name", "destination", "activities",
            "accommodation", "transportation", "estimated_budget",
            "travel_dates", "notes",
        ],
        "additionalProperties": False,
    },
}

# ---------------------------------------------------------------------------
# Tool implementations
# ---------------------------------------------------------------------------

USER_PROFILES_FILE = Path(__file__).parent / "user_profiles.txt"
OUTPUT_DIR = Path(__file__).parent


def _parse_profile_block(block: str) -> UserProfile:
    fields: dict[str, str] = {}
    for line in block.strip().splitlines():
        if ": " in line:
            key, _, value = line.partition(": ")
            fields[key.strip()] = value.strip()
    return UserProfile(
        name=fields["Name"],
        current_location=fields["Current Location"],
        preferences=fields["Prefer"],
        budget=fields.get("Budget"),
        available_time=fields.get("Available Time"),
    )


def _slug(name: str) -> str:
    """Make a model-supplied name safe to use in a filename."""
    slug = re.sub(r"[^\w-]+", "_", name.lower()).strip("_")
    if not slug:
        raise ValueError("user_name must contain at least one letter or digit")
    return slug


def save_travel_plan(
    user_name: str,
    destination: str,
    activities: list[str],
    accommodation: str,
    transportation: str,
    estimated_budget: str,
    travel_dates: str | None = None,
    notes: str | None = None,
) -> str:
    """Validate and persist the final travel plan. Returns a confirmation message."""
    plan = TravelPlan(
        user_name=user_name,
        destination=destination,
        activities=activities,
        accommodation=accommodation,
        transportation=transportation,
        estimated_budget=estimated_budget,
        travel_dates=travel_dates,
        notes=notes,
    )

    filename = f"travel_plan_{_slug(user_name)}.json"
    (OUTPUT_DIR / filename).write_text(plan.model_dump_json(indent=2))
    return f"Travel plan saved to {filename}"


def load_user_profiles() -> str:
    """Load user profiles and return them as a JSON string."""
    raw = USER_PROFILES_FILE.read_text()
    blocks = [b for b in raw.strip().split("\n\n") if b.strip()]
    profiles = [_parse_profile_block(b) for b in blocks]
    return json.dumps([p.model_dump() for p in profiles], indent=2)
