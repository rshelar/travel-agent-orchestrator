# 4. Ask the user for help when a turn is stuck

- **Status:** Accepted
- **Date:** 2027-01-02
- **Concepts:** graceful degradation, bounded retries

## Context

Tool errors go back to the model so it can correct its call. Nothing limited how often it could
try, except the limit of 20 model calls per turn. At that limit, `run_turn()` raised an error.

We simulated a model that never finds a valid town for the weather tool. It made 19 lookups, then
the program crashed and the conversation was lost. We have not seen a real model do this.

## Options

**A. Tell the model, in the prompt or the error, to stop after a few tries.** The smallest change,
but it is a request, not a guarantee.

**B. Count attempts inside each tool.** Every tool would need its own counter, and tools do not
know when a turn starts.

**C. Count failures in the agent loop, then turn tools off for one last model call.** This works
for every tool, and the API enforces it with `tool_choice="none"`.

## Decision

We chose option C. The turn ends with a last, tool-free reply when either:

- **one tool has failed in 3 responses** during the turn (`MAX_FAILED_ROUNDS`), or
- **the turn has used 19 model calls.** The last reply is the 20th, so `MAX_STEPS_PER_TURN` still
  holds.

The last call includes a note telling the model to say what it could not do, not to guess, and to
ask the user for what would help. Tools work again in the next turn.

Several failed calls to a tool in one response count once, because the model wrote them all before
it saw an error. If it asks about Maui, Oahu and Kauai together and all three fail, it still gets to
try again with towns. A success does not reset the count, which keeps the rule simple and the cost
of a turn bounded.

## Consequences

**Better**

- A stuck turn costs a few model calls instead of 20, and the user can continue.
- New tools get this protection without any extra code.

**Worse, or still open**

- The limit of 3 is a starting guess, not a measured value.
- All errors count the same. A network timeout might deserve a retry by our code, without using a
  model call. See [#17](https://github.com/rshelar/travel-agent-orchestrator/issues/17).
- What the last reply says still depends on the model. It could ignore the note and guess.
- One failing tool ends the turn, even if the model was making progress or could have carried on
  with other tools.
