# 1. Separate the session loop from the turn loop

- **Status:** Accepted. What happens at the 20-call limit is superseded by [record 4](0004-stop-after-repeated-failures.md).
- **Date:** 2026-12-20
- **Implemented in:** [PR #1](https://github.com/rshelar/travel-agent-orchestrator/pull/1)
- **Concepts:** the agent loop, tool calling, multi-turn conversation

## Context

The first version of the agent had one loop: call the model, run the tools it asked for, send
back the results, repeat. Talking to the user was itself a tool, `read_user_input`, and the
system prompt told the model to use it for every message.

This had three problems:

1. **A plain-text reply ended the program.** The loop treated "no tool call" as "finished". If
   the model forgot the instruction and simply asked a question, the user could not answer.
2. **A bad tool call crashed the program.** Invalid JSON or a plan that failed validation
   raised an exception, so the model never had a chance to correct it.
3. **Nothing limited the loop.** A model that kept calling tools would run, and cost money,
   forever.

The first problem is the important one. The program worked only if the model always followed
an instruction, and a prompt is a request, not a guarantee.

## Options

**A. Keep one loop, and word the prompt more strongly.** The smallest change, but it only makes
the failure rarer.

**B. Keep one loop, and force a tool call on every response** with the API's
`tool_choice="required"` setting. This closes the gap in code and keeps every reply structured.
But ordinary conversation still has to go through a tool, and waiting for a person happens in
the middle of a tool call.

**C. Use two loops, and let the model reply in plain text.** The inner loop handles one agent
turn and the outer loop handles the conversation.

## Decision

We chose option C.

- **The turn, `run_turn()`:** call the model, run its tools and send back the results, until it
  replies without a tool call. That ends the turn, not the session.
- **The session, `run()`:** read the user's next message and start another turn, until a plan
  is saved or the user leaves.

Two safeguards go with it:

- **Tool errors go back to the model** as `{"error": "..."}`, so it can correct its call.
- **A turn stops with an error after 20 model calls** (`MAX_STEPS_PER_TURN`).

Both loops are in [agent.py](../../agent.py).

## Consequences

**Better**

- A plain-text reply is now the normal way to talk to the user, not a failure.
- Each loop answers one question: "does the model need another tool?" and "is the conversation
  finished?"
- Reading user input is separate from running a turn, so a web interface could replace the
  command line without changing how a turn works. Printing would still need to move out of
  `run_turn()`.

**Worse, or still open**

- Chat replies are no longer structured JSON, which the original brief asked for. Only tool
  calls are. We accepted this because people read the replies and code reads the tool calls.
- A successful save ends the session, so the user cannot revise a saved plan.
- The limit of 20 is a starting guess, not a measured value.
- A failed API call, such as a network outage, still stops the program with a traceback.
