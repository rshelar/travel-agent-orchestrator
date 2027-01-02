# AGENTS.md

Guidance for coding agents, such as Codex and Claude Code, when working in this repository.
Codex reads this file directly. Claude Code reads `CLAUDE.md`, which imports it. Edit the rules
here only.

## Goal

This project is a code lab for learning AI agent engineering by building. It has two aims:

1. **Learn the foundations.** Apply agent concepts here as the owner reads about them.
2. **Grow into a real product.** Evolve the demo, step by step, into a travel agent that a
   large travel service such as Expedia or Priceline could deploy.
   It should also be a resume-worthy portfolio project: easy to run, clearly documented, and
   backed by tests and design decisions the owner can explain in an interview.

When the two pull in different directions, choose the smallest version that teaches the
concept correctly, and say what production would need beyond it.

## How to work here

- **One concept per change.** Keep each PR small enough to read and learn from in one sitting.
- **Let a real problem lead.** Add a concept when the agent needs it, and show the failure it
  fixes. Don't add layers, frameworks or multiple agents for hypothetical needs.
- **Explain before building.** For a new concept, first say briefly what it is, why it matters
  in production, and which options were considered. Recommend one.
- **Build the core pieces by hand first.** The agent loop is hand-written so it can be
  understood. Ask before adding an agent framework or any other new dependency.
- **Teach in the comments.** Explain the concept and the reason behind control-flow decisions,
  not what the syntax does. Use plain language. Update comments when the code changes.
- **Name the concept at the top of each core file.** Start the module docstring with a
  `Concepts:` line listing the one to three agent engineering concepts the file illustrates,
  main one first. Skip files that don't illustrate one, and don't invent one to fill the line.
- **Be candid.** If an idea is not how production agents work, say so and explain why.

## Commands

Requires Python 3.10 or later.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt   # includes requirements.txt

python -m pytest                      # no API key or network needed
python agent.py                       # interactive; makes paid OpenAI API calls
```

`agent.py` reads `OPENAI_API_KEY` from the environment or from `.env`.

## Code map

- `agent.py`: system prompt, tool dispatch and the two loops. `run()` is the session;
  `run_turn()` is one agent turn, which may take many model calls.
- `tools.py`: the core tools' definitions and implementations.
- `tool_search.py`: `search_tools`, and the `Toolbox` holding one session's loaded tools.
- `search_log.py`: records each `search_tools` call in `search_log.jsonl`, which git ignores.
- `travel_tools.py`: `CATALOG`, the tools found by searching. They call free public APIs.
- `schemas/`: Pydantic models. `TravelPlan` validates a plan before it is saved.
- `tests/test_agent.py`: tests that use a scripted `FakeClient` in place of OpenAI.
- `tests/test_tool_search.py`: tests for search and the catalog tools, with the APIs faked.
- `user_profiles.txt`: sample traveler profiles.
- `examples/`: a sample plan and a standalone demo. The agent uses neither.
- `README.md`: the project overview and current design.
- `docs/concepts/`: notes on agent engineering concepts. They describe ideas and proposals, not
  what the code does. State at the top whether the concept is built yet.
- `docs/designs/`: proposed designs for features, one file each. Read the matching one before
  building a feature. A proposal is not a decision: check its status and open questions first.
- `docs/decisions/`: why major design choices were made. Read the relevant record before
  changing the agent loop or another design it covers.

The agent uses the OpenAI Responses API. OpenAI stores the conversation, and
`previous_response_id` links each call to the last. Keep OpenAI as the provider unless asked
to change it.

## Design rules

- **Treat model output as untrusted input.** Validate tool arguments in code. A prompt is a
  request, not a guarantee.
- **Return tool errors to the model** as `{"error": "..."}` so it can correct itself. A bad
  tool call must not crash the agent.
- **Answer every tool call** with a result matching its `call_id` whenever the turn continues.
- **Put a limit on every loop** that the model controls, such as `MAX_STEPS_PER_TURN`. At the
  limit, reply to the user and keep the session. Don't crash.
- **Plain text for conversation, structured data for actions.** A reply without a tool call
  ends the agent's turn, not the session.
- **Never invent travel facts.** Prices, availability and bookings must come from a tool.
  Until such a tool exists, present them as estimates.
- **Require explicit user confirmation, enforced in code,** before any tool that spends money,
  books, cancels or shares personal data.

The last two rules describe where the project is heading. The code does not enforce them yet.

### Adding or changing a tool

1. Update the definition, in `travel_tools.py` for most tools or `tools.py` for a core tool.
   Strict mode needs every property in `required` and `additionalProperties: false`; make
   optional fields nullable.
2. Update the implementation, and the matching Pydantic model if there is one.
3. Register new tools in `CATALOG`. Use `CORE_TOOLS` in `agent.py` only if nearly every session
   needs the tool. Put the words a search would use in the description, and name any new kind
   of tool in the `search_tools` description.
4. Test success, invalid arguments and failure.

## Testing

- Run `python -m pytest` before calling a change done. Add tests for new behavior.
- Automated tests must never call a real API, OpenAI or travel. Script the model's
  replies with `FakeClient`.
- These tests check the code around the model, not the quality of its answers. After changing
  the prompt, model or tool descriptions, also ask for a live multi-turn run, and say plainly
  if one has not been done.

## Git

- Branch from `main` and open a PR. Do not commit directly to `main`.
- Commit, push and merge only when asked. Use squash and merge, so one PR becomes one commit.
- Write PR descriptions that explain the problem, the approach and the concept being applied.
- Never commit or print secrets. `.env` and generated `travel_plan_*.json` files are ignored.

## Keeping docs current

Update `README.md` when behavior or design changes. Update this file when a command, rule or
the code map changes. Keep it short, and leave out anything that is easy to see in the code.

For a major design choice, add a short numbered record in `docs/decisions/` covering the
context, options, decision and consequences. Don't rewrite an accepted record when the design
changes. Add a new one, and mark the old one as superseded.
