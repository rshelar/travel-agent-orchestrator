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
    the user to approve it. Here it runs any tool that is loaded; see tool_search.py for how
    the model loads more.

The two loops:

    Outer loop, run():       the session, like the whole game. The user and the
                             agent alternate turns until the plan is saved or the
                             user leaves.
    Inner loop, run_turn():  one agent turn. Call the model, run the tools it asks
                             for, send back the results, and repeat until it replies
                             without asking for a tool.
"""

import json
from collections import defaultdict

from dotenv import load_dotenv
from openai import OpenAI

from search_log import log_search
from tool_search import Tool, Toolbox
from tools import (
    LOAD_USER_PROFILES_TOOL,
    SAVE_TRAVEL_PLAN_TOOL,
    load_user_profiles,
    save_travel_plan,
)
from travel_tools import CATALOG

load_dotenv()
client = OpenAI()

MODEL = "gpt-4.1"
MAX_STEPS_PER_TURN = 20
MAX_FAILED_ROUNDS = 3  # for one tool, in one turn. A starting guess, not a measured value.
EXIT_WORDS = {"exit", "quit"}

SYSTEM_PROMPT = """You are a friendly and knowledgeable travel assistant.

1. Call load_user_profiles to retrieve the available user profiles.
2. Show the profiles to the user and ask which one to use.
3. Talk with the user to brainstorm travel ideas based on their profile.
   Ask follow-up questions about destination, activities, accommodation and timing.
4. When the user says they are ready, call save_travel_plan with the final plan.
   If it returns an error, fix the plan and call it again.

You start with a few tools. For live facts such as weather, exchange rates or public
holidays, call search_tools to load a tool that can look them up, then use that tool.
Do not state such facts from memory. No tool can look up prices or availability of flights,
hotels or activities, so call any you mention estimates.

Talk to the user directly in plain text. Ask one or two questions at a time."""

# Sent on every model call. Keep this short: only tools that nearly every session needs.
# Toolbox adds search_tools, which finds the tools in CATALOG.
CORE_TOOLS = [
    Tool(LOAD_USER_PROFILES_TOOL, load_user_profiles),
    Tool(SAVE_TRAVEL_PLAN_TOOL, save_travel_plan),
]


def new_toolbox() -> Toolbox:
    return Toolbox(CORE_TOOLS, CATALOG)


def _dispatch(toolbox: Toolbox, tool_name: str, arguments: str) -> tuple[str, bool]:
    """Run one tool. Returns (output, ok). Errors go back to the model, never raise."""
    try:
        tool = toolbox.find(tool_name)
        return str(tool.run(**json.loads(arguments))), True
    except Exception as exc:  # bad arguments, a tool that is not loaded, a failed API call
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


def _wrap_up(turn_input: list[dict], toolbox: Toolbox, previous_id: str, reason: str) -> str:
    """End a turn that is going nowhere: make one last model call, with tools turned off.

    This is graceful degradation: when the agent cannot finish, it stops cheaply, says so and
    asks for help. Raising an error instead would end the program and lose the conversation.

    Asking the model to stop would only be a request. tool_choice="none" makes the API enforce
    it, so the model can only reply, and the turn is sure to end here.
    """
    note = (
        f"{reason} Tools are off for this reply, and work again after the user's next message. "
        "Tell the user plainly what you could not do. Do not fill the gap with a guess. "
        "Ask for what would help, such as a different place."
    )
    response = client.responses.create(
        model=MODEL,
        # Keep the tool results: the API expects one for every call the model made.
        input=[*turn_input, {"role": "system", "content": note}],
        previous_response_id=previous_id,
        # tool_choice is what stops tool calls. Leaving the tools out would stop them too, but
        # the definitions are part of the prompt prefix that OpenAI caches, so keep them the same.
        tools=toolbox.definitions(),
        tool_choice="none",
    )
    _check_status(response)
    _print_messages(response)
    return response.id


def run_turn(
    turn_input: list[dict], toolbox: Toolbox, previous_id: str | None = None
) -> str | None:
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
    lower cap, so a model that never stops asking for tools cannot run forever. A tool that
    keeps failing ends the turn sooner, after MAX_FAILED_ROUNDS. Either way the user gets a
    reply, from _wrap_up().

    Returns the id of the turn's last response, which the next turn continues from,
    or None if the plan was saved and the session is finished.
    """
    # Keep the user's message for the search log, because turn_input is replaced by tool results
    # after the first model call. The opening turn has only a system prompt, so it is None.
    user_message = next((m["content"] for m in turn_input if m.get("role") == "user"), None)

    tool_failure_count = defaultdict(int)  # tool name -> responses in which it failed

    for _ in range(MAX_STEPS_PER_TURN - 1):  # the last call is kept for _wrap_up()
        # previous_response_id carries the history, but not the tool definitions,
        # so tools are passed on every call. Ask the toolbox each time, because a search in
        # the previous step may have added some.
        response = client.responses.create(
            model=MODEL,
            input=turn_input,
            previous_response_id=previous_id,
            tools=toolbox.definitions(),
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
        failed_tools = set()  # in this response
        plan_saved = False
        for tc in tool_calls:
            output, ok = _dispatch(toolbox, tc.name, tc.arguments)
            results.append(
                {"type": "function_call_output", "call_id": tc.call_id, "output": output}
            )
            # An error gives the model a chance to correct itself, but not endless chances.
            # Count a tool once per response: the model wrote all of these calls before it saw
            # an error. If it asks about Maui, Oahu and Kauai together and all three fail, that
            # is one attempt, and it should still get to try again with towns.
            if not ok and tc.name not in failed_tools:
                failed_tools.add(tc.name)
                tool_failure_count[tc.name] += 1
            if tc.name == "search_tools":
                log_search(
                    model=MODEL,
                    response_id=response.id,
                    user_message=user_message,
                    arguments=tc.arguments,
                    output=output,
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

        # Check only now, not inside the loop above: every call needs a result, even if an
        # earlier one used up the last chance.
        stuck = [name for name, count in tool_failure_count.items() if count >= MAX_FAILED_ROUNDS]
        if stuck:
            reason = f"{', '.join(stuck)} failed {MAX_FAILED_ROUNDS} times in this turn."
            return _wrap_up(turn_input, toolbox, previous_id, reason)

    reason = "This turn reached its limit of model calls."
    return _wrap_up(turn_input, toolbox, previous_id, reason)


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
    fails, run_turn() raises an error instead.
    """
    # The system prompt is sent once; previous_response_id carries it from here on.
    # Tools are not carried, so the toolbox lives here and remembers what was discovered.
    toolbox = new_toolbox()
    response_id = run_turn([{"role": "system", "content": SYSTEM_PROMPT}], toolbox)

    while True:
        if response_id is None:
            return  # plan saved; run_turn() already printed the confirmation

        message = _read_user_message()
        if message is None:
            print("\nSession ended without a saved plan.")
            return
        response_id = run_turn([{"role": "user", "content": message}], toolbox, response_id)


if __name__ == "__main__":
    run()
