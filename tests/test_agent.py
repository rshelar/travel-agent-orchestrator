"""Concepts: testing an agent without calling the model.

A real model is slow, costs money and can answer differently each time. FakeClient plays back
scripted replies instead, so these tests check our code (the loops, tool handling and errors)
the same way on every run. They do not check how good the model's answers are.
"""

import importlib
import json
from types import SimpleNamespace as NS

import openai
import pytest

import agent
import search_log
import tools
from travel_tools import CATALOG

PLAN = {
    "user_name": "Blake",
    "destination": "Half Moon Bay",
    "activities": ["Hiking"],
    "accommodation": "Hostel",
    "transportation": "Bus",
    "estimated_budget": "$300",
    "travel_dates": None,
    "notes": None,
}


def text(value):
    return NS(type="message", content=[NS(type="output_text", text=value)])


def refusal(value):
    return NS(type="message", content=[NS(type="refusal", refusal=value)])


def call(name, args="{}", call_id="c1"):
    arguments = args if isinstance(args, str) else json.dumps(args)
    return NS(type="function_call", name=name, arguments=arguments, call_id=call_id)


def reply(*output, status="completed", reason=None, error=None):
    return NS(
        output=list(output),
        status=status,
        incomplete_details=NS(reason=reason) if reason else None,
        error=NS(message=error) if error else None,
    )


class FakeClient:
    """Returns scripted responses in order and records every call."""

    def __init__(self, script):
        self.script = iter(script)
        self.calls = []
        self.responses = NS(create=self.create)

    def create(self, **kwargs):
        self.calls.append(kwargs)
        response = next(self.script)
        response.id = f"r{len(self.calls)}"
        return response


@pytest.fixture
def model(monkeypatch, tmp_path):
    monkeypatch.setattr(tools, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(search_log, "LOG_FILE", tmp_path / "search_log.jsonl")

    def install(*script):
        fake = FakeClient(script)
        monkeypatch.setattr(agent, "client", fake)
        return fake

    return install


@pytest.fixture
def user(monkeypatch):
    """Script what the user types. An exception instance is raised instead."""

    def install(*lines):
        lines = iter(lines)

        def fake_input(_prompt=""):
            line = next(lines)
            if isinstance(line, BaseException):
                raise line
            return line

        monkeypatch.setattr("builtins.input", fake_input)

    return install


# --- inner loop -------------------------------------------------------------


def test_text_reply_ends_turn(model, capsys):
    fake = model(reply(text("Hello")))
    assert agent.run_turn([], agent.new_toolbox()) == "r1"
    assert len(fake.calls) == 1
    assert "Assistant: Hello" in capsys.readouterr().out


def test_tool_call_loops_and_text_alongside_it_is_printed(model, capsys):
    fake = model(
        reply(text("Let me check"), call("load_user_profiles", call_id="abc")),
        reply(text("Pick one")),
    )
    assert agent.run_turn([], agent.new_toolbox()) == "r2"

    second = fake.calls[1]
    assert second["previous_response_id"] == "r1"
    (result,) = second["input"]
    assert result["type"] == "function_call_output"
    assert result["call_id"] == "abc"
    assert [p["name"] for p in json.loads(result["output"])] == ["Blake", "Daniel", "David", "Luca"]
    assert "Assistant: Let me check" in capsys.readouterr().out


def test_every_tool_call_in_a_response_gets_a_result(model):
    fake = model(
        reply(call("load_user_profiles", call_id="a"), call("nope", call_id="b")),
        reply(text("ok")),
    )
    agent.run_turn([], agent.new_toolbox())
    assert [r["call_id"] for r in fake.calls[1]["input"]] == ["a", "b"]


def test_invalid_plan_is_returned_and_can_be_resubmitted(model, tmp_path):
    bad = {**PLAN, "activities": "Hiking"}
    fake = model(reply(call("save_travel_plan", bad)), reply(call("save_travel_plan", PLAN)))
    assert agent.run_turn([], agent.new_toolbox()) is None
    assert "ValidationError" in json.loads(fake.calls[1]["input"][0]["output"])["error"]
    assert (tmp_path / "travel_plan_blake.json").exists()


def test_tool_calls_after_a_save_still_run(model, tmp_path):
    second = {**PLAN, "user_name": "Luca"}
    model(reply(call("save_travel_plan", PLAN), call("save_travel_plan", second)))
    assert agent.run_turn([], agent.new_toolbox()) is None
    assert (tmp_path / "travel_plan_blake.json").exists()
    assert (tmp_path / "travel_plan_luca.json").exists()


def tools_off(request):
    return request.get("tool_choice") == "none"


def test_step_limit_ends_with_a_reply_not_a_crash(model):
    # These calls all succeed, so only the step limit can stop them.
    fake = model(*(reply(call("load_user_profiles")) for _ in range(19)), reply(text("Help?")))
    assert agent.run_turn([], agent.new_toolbox()) == "r20"
    assert len(fake.calls) == agent.MAX_STEPS_PER_TURN == 20
    assert [tools_off(c) for c in fake.calls] == [False] * 19 + [True]


def test_repeated_failures_stop_the_turn_and_the_session_continues(model, user, capsys):
    fail = call("save_travel_plan", "{bad", call_id="x")
    fake = model(
        reply(text("Hi")),
        *(reply(fail) for _ in range(agent.MAX_FAILED_ROUNDS)),
        reply(text("I couldn't do that. What should I change?")),
        reply(text("Thanks, that works")),
    )
    user("Save it", "Try this instead", "exit")
    agent.run()

    last_try, wrap_up, next_turn = fake.calls[3:]
    assert not tools_off(last_try)
    assert tools_off(wrap_up)
    # The failed call still gets its result, followed by the reason for stopping.
    result, note = wrap_up["input"]
    assert result["call_id"] == "x"
    assert "save_travel_plan failed 3 times in this turn" in note["content"]
    # The next turn carries on from the wrap-up reply, with tools on again.
    assert next_turn["previous_response_id"] == "r5"
    assert not tools_off(next_turn)
    assert "What should I change?" in capsys.readouterr().out


def test_failures_in_one_response_count_once(model):
    # The model wrote all three before seeing an error, so it has had no chance to correct them.
    bad = [call("save_travel_plan", "{bad", call_id=i) for i in "abc"]
    fake = model(reply(*bad), reply(text("Sorry")))
    agent.run_turn([], agent.new_toolbox())
    assert not tools_off(fake.calls[1])


def test_failures_are_counted_for_each_tool_and_a_success_does_not_reset_them(model):
    good, bad = call("load_user_profiles"), call("load_user_profiles", "{bad")
    other = call("save_travel_plan", "{bad")
    fake = model(*(reply(c) for c in [bad, other, bad, good, other, bad]), reply(text("Help?")))
    agent.run_turn([], agent.new_toolbox())
    # load_user_profiles fails for the third time in call 6. save_travel_plan only failed twice.
    assert [tools_off(c) for c in fake.calls] == [False] * 6 + [True]
    assert fake.calls[6]["input"][-1]["content"].startswith("load_user_profiles failed 3 times")


def test_every_call_gets_a_result_when_the_limit_is_reached(model):
    bad = call("save_travel_plan", "{bad", call_id="a")
    fake = model(
        reply(bad), reply(bad), reply(bad, call("load_user_profiles", call_id="b")),
        reply(text("Help?")),
    )
    agent.run_turn([], agent.new_toolbox())
    assert [r["call_id"] for r in fake.calls[3]["input"][:-1]] == ["a", "b"]


def test_incomplete_response_names_reason(model):
    model(reply(text("Hel"), status="incomplete", reason="max_output_tokens"))
    with pytest.raises(RuntimeError, match="incomplete: max_output_tokens"):
        agent.run_turn([], agent.new_toolbox())


def test_failed_response_names_error(model):
    model(reply(status="failed", error="server exploded"))
    with pytest.raises(RuntimeError, match="failed: server exploded"):
        agent.run_turn([], agent.new_toolbox())


def test_refusal_is_printed(model, capsys):
    model(reply(refusal("I can't help with that")))
    agent.run_turn([], agent.new_toolbox())
    assert "I can't help with that" in capsys.readouterr().out


# --- session loop -----------------------------------------------------------


def test_session_continues_after_text_until_plan_saved(model, user, tmp_path, capsys):
    fake = model(
        reply(text("Which profile?")),
        reply(text("Beach or hills?")),
        reply(call("save_travel_plan", PLAN)),
    )
    user("Blake", "Hills, save it")
    agent.run()

    assert json.loads((tmp_path / "travel_plan_blake.json").read_text()) == PLAN
    out = capsys.readouterr().out
    assert "Travel plan saved to travel_plan_blake.json" in out
    assert "without a saved plan" not in out

    assert [c["previous_response_id"] for c in fake.calls] == [None, "r1", "r2"]
    assert [c["input"][0]["role"] for c in fake.calls] == ["system", "user", "user"]
    # No search was made, so every call carries just the core tools.
    core = ["load_user_profiles", "save_travel_plan", "search_tools"]
    assert all([t["name"] for t in c["tools"]] == core for c in fake.calls)


@pytest.mark.parametrize("leave", ["exit", " QUIT ", EOFError(), KeyboardInterrupt()])
def test_user_can_leave(model, user, capsys, leave):
    fake = model(reply(text("Hi")))
    user(leave)
    agent.run()
    assert len(fake.calls) == 1
    assert "Session ended without a saved plan." in capsys.readouterr().out


def test_empty_input_is_not_sent(model, user):
    fake = model(reply(text("Hi")), reply(text("Sure")))
    user("", "   ", "Blake", "exit")
    agent.run()
    assert len(fake.calls) == 2
    assert fake.calls[1]["input"] == [{"role": "user", "content": "Blake"}]


# --- tools ------------------------------------------------------------------


@pytest.mark.parametrize(
    "name, arguments, expected",
    [
        ("nope", "{}", "Unknown tool: nope"),
        ("load_user_profiles", "{bad", "JSONDecodeError"),
        ("load_user_profiles", "[1]", "TypeError"),
        ("save_travel_plan", "{}", "TypeError"),
    ],
)
def test_bad_tool_calls_return_errors(name, arguments, expected):
    output, ok = agent._dispatch(agent.new_toolbox(), name, arguments)
    assert not ok
    assert expected in json.loads(output)["error"]


def test_unsafe_user_name_stays_in_output_dir(model, tmp_path):
    message = tools.save_travel_plan(**{**PLAN, "user_name": "a/../../x"})
    assert message == "Travel plan saved to travel_plan_a_x.json"
    assert (tmp_path / "travel_plan_a_x.json").exists()


def test_user_name_without_letters_is_rejected():
    with pytest.raises(ValueError):
        tools.save_travel_plan(**{**PLAN, "user_name": "../"})


ALL_DEFINITIONS = agent.new_toolbox().definitions() + [t.definition for t in CATALOG]


@pytest.mark.parametrize("tool", ALL_DEFINITIONS, ids=lambda t: t["name"])
def test_tool_schemas_meet_strict_mode_rules(tool):
    params = tool["parameters"]
    assert tool["strict"] is True
    assert params["additionalProperties"] is False
    assert set(params["required"]) == set(params["properties"])


# --- demo -------------------------------------------------------------------


def test_importing_demo_makes_no_api_call(monkeypatch):
    def fail(*_args, **_kwargs):
        raise AssertionError("client created at import time")

    monkeypatch.setattr(openai, "OpenAI", fail)
    importlib.import_module("examples.structured_output_demo")
