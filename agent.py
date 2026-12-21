"""Concepts: the agent loop, tool calling, multi-turn conversation.

A small travel-planning agent, built the way production agents are: two nested loops.

What is a turn?

    Think of chess. A turn is your move, and then the other side's. While you are
    taking your turn the other player waits, however long you take.

    Here the two players are the user and the agent. The agent's turn starts when it
    receives the user's message and ends when it replies. In between it can:

    - think: the model reasons about what to do. This changes nothing outside.
    - act: the model asks for tools, and this program runs them. Unlike thinking,
      this can affect the outside world. A tool can read a file, but it can also
      write one or send an email. That is why many agents ask for approval before
      running some tools.

    So a turn is "think, act as needed, then hand over". It is not one model call:
    a single turn may take many.

Who calls the tools?

    Only the model asks for tools, and only during the agent's turn. In their turn, the
    user just provides a message. That message may lead to many tool calls or none, but
    it never runs a tool directly.

    The model cannot run anything either. It asks, and this program decides what to do:

        user message -> model asks for a tool -> program runs it -> result goes to the model

    That middle step, _dispatch(), is where an agent can check a request, refuse it or ask
    the user to approve it. Here it runs any tool it knows.

The two loops:

    Outer loop, run():       the session, like the whole game. The user and the
                             agent alternate turns until the plan is saved or the
                             user leaves.
    Inner loop, run_turn():  one agent turn. Call the model, run the tools it asks
                             for, send back the results, and repeat until it replies
                             without asking for a tool.
"""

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
    """Inner loop: run one agent turn, from the user's message to the agent's reply.

    A turn is NOT one model call. Each response from the model may ask for tools, and
    each batch of tool results needs another model call. If the model asks for tools
    99 times and then replies, that is 100 model calls but still one turn, because the
    user was not involved in between:

        user message
          -> model call 1: "run tool A"     -> run it, send the result back
          -> model call 2: "run tool B"     -> run it, send the result back
          -> model call 3: "Here's my idea" -> no tool call, so the turn is over

    In principle a turn can be that long. In this program MAX_STEPS_PER_TURN sets a much
    lower cap, so a model that never stops asking for tools cannot run forever.

    Returns the id of the turn's last response, which the next turn continues from,
    or None if the plan was saved and the session is finished.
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
            # No tool_calls in the response means the model is done fetching all the
            # information it needs by running tools and has constructed a response that
            # should be shown to the user (printed above). This marks the end of a turn.
            return response.id

        # One response can hold several tool calls. The model writes them all before it
        # sees any of their results, so they should not depend on each other. Run every
        # one, and only then decide what to do next. If the conversation continues, the
        # API expects a result for each call, matched by call_id.
        results = []
        plan_saved = False
        for tc in tool_calls:
            output, ok = _dispatch(tc.name, tc.arguments)
            results.append(
                {"type": "function_call_output", "call_id": tc.call_id, "output": output}
            )
            if tc.name == "save_travel_plan" and ok:
                print(f"\n{output}")
                # Why not return here? Saving is the final step, so this should be the
                # only tool call in the response. But the model decides that, and nothing
                # enforces it. Returning now would silently skip any calls after this one.
                # Treat model output like any outside input: expect the sensible case, but
                # don't depend on it. (Passing parallel_tool_calls=False to the API would
                # enforce at most one call per response.)
                plan_saved = True

        if plan_saved:
            # The final result of the task is ready, so the turn is over. There is
            # nothing left to discuss, so None tells run() to end the session too.
            # The results are not sent back, because no model call follows.
            return None

        # The turn is not over: the model asked for tools and is waiting for the results.
        # Send them, including any errors, as the input of the next model call.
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
    """Outer loop: the session, where the user and the agent take turns.

    Why two loops? They answer different questions:

    - The inner loop, run_turn(), asks "does the model need another tool?" The model
      decides when it ends, by replying without a tool call.
    - This outer loop asks "is the conversation finished?" A reply ends only the
      agent's turn, so the user can answer, change their mind or ask for more.

    With a single loop, a plain reply from the model would end the whole program.

    The session ends when the plan is saved or the user leaves. If a model response
    fails or a turn hits its step limit, run_turn() raises an error instead.
    """
    # The system prompt is sent once; previous_response_id carries it from here on.
    response_id = run_turn([{"role": "system", "content": SYSTEM_PROMPT}])

    while True:
        if response_id is None:
            return  # plan saved; run_turn() already printed the confirmation

        message = _read_user_message()
        if message is None:
            print("\nSession ended without a saved plan.")
            return
        response_id = run_turn([{"role": "user", "content": message}], response_id)


if __name__ == "__main__":
    run()
