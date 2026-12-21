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
| A turn uses 20 model calls (`MAX_STEPS_PER_TURN`) | Error |

A tool error does not stop the agent. It is returned to the model as `{"error": "..."}` so the model can correct its call.

Conversation history is kept by OpenAI and linked through `previous_response_id`, so the system prompt is sent only once.

For why the agent uses two loops, see [decision record 1](docs/decisions/0001-session-and-turn-loops.md).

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

## `load_user_profiles()`

Loads available traveler profiles from disk.

## `save_travel_plan(user_name, destination, activities, ...)`

Validates the final plan and writes it to `travel_plan_<name>.json`. See [examples/sample_travel_plan.json](examples/sample_travel_plan.json) for a sample.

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

The tests use a fake client, so they need no API key and make no API calls.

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
