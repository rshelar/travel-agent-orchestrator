# 3. Store traces in files and eval results in SQLite

- **Status:** Accepted
- **Date:** 2026-12-28
- **Implemented in:** not built yet. Traces are [issue #8](https://github.com/rshelar/travel-agent-orchestrator/issues/8)
  and evals are [issue #10](https://github.com/rshelar/travel-agent-orchestrator/issues/10).
- **Concepts:** observability, evals

## Context

We want to measure the agent's quality and see whether a change made it better or worse. That
needs three kinds of data to outlive a single run:

- **Eval cases:** a prompt or conversation, and the behavior we expect.
- **Traces:** everything that happened in a session, in order.
- **Eval results:** the score, cost and time of each case in each run.

They are used differently. People write and review cases. Traces are written once and read from
top to bottom. Results are compared across many runs, which needs queries such as "pass rate by
model".

One developer runs this project on one computer. We expect thousands of rows, not millions. It
should stay easy for someone else to clone and run.

## Options

**A. Files only.** Nothing to set up, but every comparison across runs needs its own code.

**B. SQLite for results, files for the rest.** SQLite is a SQL database in one local file, and
Python includes it. Only one process can write at a time.

**C. Postgres.** Handles many writers and a hosted product, and `pgvector` adds vector search.
Everyone who runs the project would need a database server. MySQL is similar, with no advantage
for us.

**D. Cloud Spanner.** Built for very large scale and strong consistency across regions. We need
neither. It costs money while idle, and others could not run the project without a cloud account.

**E. A hosted or open-source eval product,** such as Langfuse, LangSmith or Braintrust. Common in
industry, and it includes a user interface. It would hide the parts we want to learn.

## Decision

We chose option B.

| Data | Where | In git? |
|---|---|---|
| Eval cases | Text files | Yes, reviewed in PRs like tests |
| Traces | One JSONL file per session | No, they contain what users typed |
| Eval results | One SQLite file | No, it is generated and changes on every run |

Two rules go with it:

- **Every result records what produced it:** the case, the model, the git commit, and whether
  there were uncommitted changes. Without these, we can see that a score changed but not why.
  The prompt and tool descriptions are in git, so the commit covers them.
- **Use plain SQL,** so that moving to Postgres later is a small job.

## Consequences

**Better**

- No server, account, cost or new dependency.
- A change to an eval case is visible in review, so nobody can quietly make the test easier.
- Traces can be opened and read in any editor.

**Worse, or still open**

- Traces and results exist on one computer, with no backup. Important numbers, such as the
  failure rate before and after a fix, must be written in the PR.
- If eval cases run in parallel, one process should do all the writing.
- Real sessions contain personal data. Remove it before turning a session into an eval case,
  because cases are public. We have not decided how long to keep traces.
- There is no dashboard. We will query the results by hand at first.

**When to look at this again:** several people or servers need to write results, the agent is
hosted for other users, or we want to score live sessions continuously. Postgres or an eval
product would then be the likely choice.
