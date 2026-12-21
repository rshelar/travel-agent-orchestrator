import json

from dotenv import load_dotenv
from openai import OpenAI

from tools import (
    LOAD_USER_PROFILES_TOOL,
    SAVE_TRAVEL_PLAN_TOOL,
    load_user_profiles,
    save_travel_plan,
)

load_dotenv()
client = OpenAI()

MODEL = "gpt-4.1"
MAX_STEPS_PER_TURN = 20
EXIT_WORDS = {"exit", "quit"}

SYSTEM_PROMPT = """You are a friendly and knowledgeable travel assistant.

1. Call load_user_profiles to retrieve the available user profiles.
2. Show the profiles to the user and ask which one to use.
3. Talk with the user to brainstorm travel ideas based on their profile.
   Ask follow-up questions about destination, activities, accommodation and timing.
4. When the user says they are ready, call save_travel_plan with the final plan.
   If it returns an error, fix the plan and call it again.

Talk to the user directly in plain text. Ask one or two questions at a time."""

TOOLS = [LOAD_USER_PROFILES_TOOL, SAVE_TRAVEL_PLAN_TOOL]

TOOL_DISPATCH = {
    "load_user_profiles": load_user_profiles,
    "save_travel_plan": save_travel_plan,
}


def _dispatch(tool_name: str, arguments: str) -> tuple[str, bool]:
    """Run one tool. Returns (output, ok). Errors go back to the model, never raise."""
    fn = TOOL_DISPATCH.get(tool_name)
    if fn is None:
        return json.dumps({"error": f"Unknown tool: {tool_name}"}), False
    try:
        return str(fn(**json.loads(arguments))), True
    except Exception as exc:  # includes JSONDecodeError and pydantic ValidationError
        return json.dumps({"error": f"{type(exc).__name__}: {exc}"}), False


def _check_status(response) -> None:
    """Raise unless the model finished its response normally."""
    if response.status == "completed":
        return
    if response.status == "incomplete":
        reason = response.incomplete_details.reason if response.incomplete_details else "unknown"
    else:
        reason = response.error.message if response.error else "unknown"
    raise RuntimeError(f"Model response {response.status}: {reason}")


def _print_messages(response) -> None:
    """Show any text the model wrote, including text sent alongside tool calls."""
    for item in response.output:
        if item.type == "message":
            for block in item.content:
                text = block.refusal if block.type == "refusal" else block.text
                print(f"\nAssistant: {text}")


def run_turn(turn_input: list[dict], previous_id: str | None = None) -> str | None:
    """Inner loop: call the model and run its tools until it replies without a tool call.

    Returns the id of the turn's last response, or None if the plan was saved.
    """
    for _ in range(MAX_STEPS_PER_TURN):
        # previous_response_id carries the history, but not the tool definitions,
        # so tools are passed on every call.
        response = client.responses.create(
            model=MODEL,
            input=turn_input,
            previous_response_id=previous_id,
            tools=TOOLS,
        )
        _check_status(response)
        _print_messages(response)

        tool_calls = [item for item in response.output if item.type == "function_call"]
        if not tool_calls:
            return response.id  # turn over: the user speaks next

        results = []
        plan_saved = False
        for tc in tool_calls:
            output, ok = _dispatch(tc.name, tc.arguments)
            results.append(
                {"type": "function_call_output", "call_id": tc.call_id, "output": output}
            )
            if tc.name == "save_travel_plan" and ok:
                print(f"\n{output}")
                plan_saved = True

        if plan_saved:
            return None  # task done: end the session

        turn_input, previous_id = results, response.id

    raise RuntimeError(f"Turn exceeded {MAX_STEPS_PER_TURN} model calls")


def _read_user_message() -> str | None:
    """Read a non-empty message. Returns None if the user wants to leave."""
    while True:
        try:
            text = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return None
        if text.lower() in EXIT_WORDS:
            return None
        if text:
            return text


def run() -> None:
    """Outer loop: the session. Ends when a plan is saved or the user leaves."""
    # The system prompt is sent once; previous_response_id carries it from here on.
    response_id = run_turn([{"role": "system", "content": SYSTEM_PROMPT}])

    while response_id is not None:
        message = _read_user_message()
        if message is None:
            print("\nSession ended without a saved plan.")
            return
        response_id = run_turn([{"role": "user", "content": message}], response_id)


if __name__ == "__main__":
    run()
