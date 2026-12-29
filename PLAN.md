# Plan

Where this project is going, and in what order. The goal is a travel agent whose quality is
measured, whose behavior can be inspected, and whose design can be explained.

This file holds the order and the reasons. Details and progress live in
[GitHub Issues](https://github.com/rshelar/travel-agent-orchestrator/issues), so they are not
repeated here. Update this file when a milestone is finished or the order changes.

## How we work

Measure before fixing. For each problem: learn the concept, build the simplest version, run
realistic sessions, sort the failures into groups, record how often they happen, fix one thing,
and measure again.

We do not add major features before milestone 1 is finished. Without a starting measurement, we
could not tell whether a later change helped.

## Milestones

| # | Milestone | Issues | Finished when |
|---|---|---|---|
| 1 | **Observe and measure** | [#8](https://github.com/rshelar/travel-agent-orchestrator/issues/8), [#9](https://github.com/rshelar/travel-agent-orchestrator/issues/9), [#10](https://github.com/rshelar/travel-agent-orchestrator/issues/10) | We can say how often each kind of failure happens |
| 2 | **Reliable behavior** | [#11](https://github.com/rshelar/travel-agent-orchestrator/issues/11) to [#17](https://github.com/rshelar/travel-agent-orchestrator/issues/17) | The same eval shows fewer failures than in milestone 1 |
| 3 | **Grounded research** | [#18](https://github.com/rshelar/travel-agent-orchestrator/issues/18) | Recommendations cite a real source, and hidden instructions in web pages are not followed |
| 4 | **Memory and context** | [#19](https://github.com/rshelar/travel-agent-orchestrator/issues/19), [#20](https://github.com/rshelar/travel-agent-orchestrator/issues/20) | A long session keeps the user's requirements and stays within a token budget |
| 5 | **Safe actions** | [#21](https://github.com/rshelar/travel-agent-orchestrator/issues/21) | A simulated booking cannot happen without approval, or happen twice |
| 6 | **Usable product** | [#24](https://github.com/rshelar/travel-agent-orchestrator/issues/24), [#25](https://github.com/rshelar/travel-agent-orchestrator/issues/25) | Someone else can run a full demo in a browser |
| 7 | **Experiments** (optional) | [#22](https://github.com/rshelar/travel-agent-orchestrator/issues/22), [#23](https://github.com/rshelar/travel-agent-orchestrator/issues/23), [#27](https://github.com/rshelar/travel-agent-orchestrator/issues/27) | Each choice is backed by a comparison on our eval |

Milestones 1 to 6 are roughly 8 to 14 weeks at 5 to 8 hours a week. This is a guess, not a
deadline.

**Next:** [#8](https://github.com/rshelar/travel-agent-orchestrator/issues/8), then [#9](https://github.com/rshelar/travel-agent-orchestrator/issues/9), then [#10](https://github.com/rshelar/travel-agent-orchestrator/issues/10).

## Notes on the larger issues

- **[#10](https://github.com/rshelar/travel-agent-orchestrator/issues/10), evals.** Start with the failures found in [#9](https://github.com/rshelar/travel-agent-orchestrator/issues/9), about 10 to 20 cases, and grow from there.
  A few cases taken from real failures teach more than many invented ones.
- **[#12](https://github.com/rshelar/travel-agent-orchestrator/issues/12), tool search.** Compare sending every tool, keyword matching, BM25 and embeddings. This
  needs a larger catalog first. A search returns up to three of only four tools, so today almost
  any method would look good. "Tool search is not worth it at this size" is a valid result.
- **[#14](https://github.com/rshelar/travel-agent-orchestrator/issues/14), saved plan.** First add the missing fields and let code add up the costs. Consider a
  `TripState`, which code keeps up to date during the whole conversation, only if the eval shows
  requirements still being lost.
- **[#21](https://github.com/rshelar/travel-agent-orchestrator/issues/21), booking.** Test the hard cases: a timeout after the booking succeeded, a changed price,
  a repeated request, and text that tries to talk the agent out of asking for approval.

## Targets

These are not results. Rules that code enforces can have a target now:

- Every model call and tool call appears in the trace.
- Budget totals in saved plans are always correct.
- No simulated booking happens without approval, and none happens twice.

Behavior that depends on the model gets a target after milestone 1, once we know the starting
point: tasks completed, false claims, requirements kept, correct tool found, and cost and time
per successful task. Report the number of cases and runs with every result.

## Not planned yet

These matter in production, and get an issue when a milestone needs them: user accounts and
permissions, resuming a session after a crash, running tools in parallel, a spending limit per
session, and hosting for several users.
