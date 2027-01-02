# Travel Agent Orchestrator

A multi-turn conversational travel planning agent built using OpenAI function/tool calling, structured JSON outputs, and schema-driven orchestration.

This project explores how to design deterministic LLM workflows that combine:
- conversational reasoning
- structured tool invocation
- profile-aware planning
- persistent output generation

The system simulates a lightweight agent runtime where the LLM orchestrates tools to iteratively gather context, brainstorm travel ideas, and generate finalized travel plans.

---

# Problem Overview

The objective of this project is to build a conversational travel assistant that can:

1. Hold multi-turn conversations with users
2. Load and interpret user travel preference profiles
3. Brainstorm travel ideas interactively
4. Generate structured travel plans
5. Persist generated plans to storage

The implementation focuses heavily on:
- deterministic orchestration
- schema validation
- structured outputs
- clean separation between orchestration logic and LLM reasoning

---

# High-Level Architecture

```text
User
  ↓
Agent Orchestrator
  ↓
LLM + Tool Calling
  ↓
Tool Execution Layer
```

The agent acts as the orchestration layer responsible for:
- maintaining conversation flow
- exposing tools to the LLM
- validating tool arguments
- coordinating execution between user interactions and backend functions

---

# Agent Loop

The agent ([agent.py](agent.py)) is two nested loops:

- **Outer loop, the session (`run`)**: show the reply, read the next user message, run another turn.
- **Inner loop, one turn (`run_turn`)**: call the model, run every tool it asks for, send the results back, and repeat until it replies without calling a tool. That ends the turn, not the session.

```text
user message -> model -> tool calls? -- yes --> run tools, send results back to the model
                              |
                              no --> show reply, wait for the next user message
```

How things stop:

| Event | Result |
|---|---|
| Plan saved | Confirmation is printed and the session ends |
| User types `exit` or `quit`, or presses Ctrl-D or Ctrl-C at the prompt | Session ends without a saved plan |
| Response is incomplete or failed | Error naming the reason |
| The same tool fails in 3 responses in one turn (`MAX_FAILED_ROUNDS`) | The agent says what it could not do and asks the user for help. The session continues |
| A turn reaches 20 model calls (`MAX_STEPS_PER_TURN`) | Same as above |

A tool error does not stop the agent. It is returned to the model as `{"error": "..."}` so the model can correct its call. If it keeps failing, the last model call of the turn has tools turned off, so the model has to reply. See [decision record 4](docs/decisions/0004-stop-after-repeated-failures.md).

Conversation history is kept by OpenAI and linked through `previous_response_id`, so the system prompt is sent only once.

For why the agent uses two loops, see [decision record 1](docs/decisions/0001-session-and-turn-loops.md).

---

# Tool Search

The agent sends the model two sets of tools:

- **Core tools**, on every call: `load_user_profiles`, `save_travel_plan` and `search_tools`.
- **Discovered tools**, from the moment a search finds them until the session ends.

```text
"Will it rain in Kyoto this week?"
  -> search_tools("weather forecast")    loads get_weather_forecast
  -> get_weather_forecast("Kyoto", ...)  real data from Open-Meteo
  -> reply
```

Search is simple keyword matching, written by hand in [tool_search.py](tool_search.py). For the
trade-offs, including why an agent this small does not strictly need it, see
[decision record 2](docs/decisions/0002-tool-search.md).

Each search is recorded in `search_log.jsonl` with the user's message, the model's query and the
tools it loaded. To watch searches while you chat, run `tail -f search_log.jsonl` in a second
terminal. The file contains what users typed, so git ignores it.

---

# Core Workflow

```text
Agent starts
    ↓
LLM loads available user profiles
    ↓
User selects a profile
    ↓
LLM gathers travel preferences through multi-turn interaction
    ↓
Conversation continues iteratively
    ↓
User requests final itinerary
    ↓
LLM generates structured travel plan
    ↓
Travel plan persisted to output file
```

---

# Features

## Multi-Turn Conversational Flow

Supports iterative brainstorming and refinement of travel ideas across multiple conversational turns.

## Structured Tool Calling

Uses function/tool calling patterns to allow the LLM to invoke backend operations deterministically.

## Schema Validation

Tool calls use strict JSON schemas, and the final travel plan is validated with Pydantic before it is saved. Conversational replies are plain text.

## Profile-Aware Planning

User preferences are loaded dynamically from profile files and incorporated into planning decisions.

## Persistent Output Generation

Generated travel plans are saved as structured artifacts for downstream processing or review.

---

# Tools

## Core tools

### `load_user_profiles()`

Loads available traveler profiles from disk.

### `save_travel_plan(user_name, destination, activities, ...)`

Validates the final plan and writes it to `travel_plan_<name>.json`. See [examples/sample_travel_plan.json](examples/sample_travel_plan.json) for a sample.

### `search_tools(query)`

Finds tools in the catalog and loads them for the rest of the session.

## Catalog tools

Found through `search_tools`. All use free public APIs that need no key.

| Tool | What it looks up | API |
|---|---|---|
| `get_weather_forecast` | Daily forecast, up to 16 days | [Open-Meteo](https://open-meteo.com/) |
| `get_past_weather` | Last year's weather for a given month | [Open-Meteo](https://open-meteo.com/) |
| `convert_currency` | Latest reference exchange rate | [Frankfurter](https://frankfurter.dev/) |
| `get_public_holidays` | Public holidays by country and year | [Nager.Date](https://nagerholidays.com/) |

Weather data is by Open-Meteo.com under CC BY 4.0. Its free service is for non-commercial use.
Not every country has holiday data.

The weather tools need a town or city. For an island or region such as Maui, they return an error
that tells the model to try a popular tourist town there, because one point cannot represent the
whole area.

No tool looks up flights, hotels or prices, so those are estimates.

---

# Design Goals

This project intentionally focuses on orchestration and workflow reliability rather than UI complexity.

Key engineering goals include:
- deterministic LLM interactions
- explicit orchestration boundaries
- structured state transitions
- schema-driven validation
- extensible tool integration patterns

---

# Concepts Explored

- OpenAI tool/function calling
- Tool search and progressive disclosure
- Grounding answers in live data
- Multi-turn conversational agents
- Structured JSON outputs
- Schema enforcement
- Agent orchestration loops
- Stateful interaction management
- Workflow-driven LLM systems
- Human-in-the-loop execution flows

---

# Tech Stack

- Python
- OpenAI API
- JSON Schema and Pydantic validation
- Command-Line Interface (CLI)

---

# Running the Project

Requires Python 3.10 or later.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export OPENAI_API_KEY=...   # or put it in a .env file
python agent.py
```

The agent will:
1. Load available user profiles
2. Begin interactive conversation flow
3. Generate a structured travel plan
4. Save the final output to disk

Type `exit` or `quit` to leave without saving a plan.

## Tests

The tests use a fake model client and fake travel APIs, so they need no API key or network.

```bash
pip install -r requirements-dev.txt
python -m pytest
```

## Structured output demo

A standalone example that the agent does not use:

```bash
python -m examples.structured_output_demo
```

---

# Future Improvements

Potential future enhancements include:
- memory persistence across sessions
- retrieval-augmented profile enrichment
- streaming responses
- async tool execution
- multi-agent planning flows
- web-based interaction interfaces

---

# Purpose of the Project

This repository was built as an exploration of modern LLM orchestration patterns and deterministic conversational workflow design.

The focus is not simply generating text responses, but designing reliable agent execution flows where:
- tools
- structured outputs
- user interaction
- orchestration logic

work together cohesively.
