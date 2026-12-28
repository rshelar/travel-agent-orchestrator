# 2. Find tools by searching a catalog

- **Status:** Accepted
- **Date:** 2026-12-28
- **Concepts:** tool search, progressive disclosure, grounding answers in real data

## Context

The agent had two tools and no source of live facts, so anything it said about weather,
exchange rates or holidays came from the model's memory.

Adding tools fixes that but creates a second problem. Every definition is sent on every model
call, so each tool adds cost, and a long list makes it harder for the model to pick the right
one. A real travel service could have hundreds.

**We do not have the second problem yet.** Six tools fit easily in every call. Anthropic
suggests tool search from about 10 tools. We are adding it early to learn the pattern.

## Options

**A. Send every tool on every call.** Simplest, and the right choice for a product this size.

**B. Use OpenAI's built-in tool search.** It needs `gpt-5.4` or later, and the agent uses
`gpt-4.1`. It also hides the part we want to learn. It is the likely choice for production.

**C. Build a hybrid by hand.** Always send a few core tools, including `search_tools`. Send
other tools only after a search finds them.

## Decision

We chose option C.

- `Toolbox` in [tool_search.py](../../tool_search.py) holds one session's tools. It starts with
  the core tools and adds what each search finds, until the session ends.
- [travel_tools.py](../../travel_tools.py) is the catalog: four tools that call free public
  APIs without a key.
- Search counts matching words, and loads at most three tools.
- A catalog tool that has not been loaded cannot run. The model would be guessing its arguments.

## Consequences

**Better**

- The agent can look up weather, exchange rates and holidays instead of recalling them.
- The catalog can grow without making the first model call larger.

**Worse, or still open**

- Discovery costs an extra model call the first time a tool is needed.
- Loading a tool changes the `tools` list, which comes before the conversation in the prompt.
  That loses the prompt cache for that call. Built-in tool search avoids this by adding new
  definitions at the end of the context instead.
- Search matches words, not meaning, so "umbrella" does not find the weather tool, and "flight
  prices" finds the currency converter. A larger catalog needs BM25 or embeddings, and a test
  set of real queries.
- Nothing forces the model to search. The prompt asks it to, and a prompt is not a guarantee.
- Discovered tools are never unloaded, so a very long session could collect the whole catalog.
- The free Open-Meteo service is for non-commercial use only. A product would need a paid plan.
- There are no retries or caching for the travel APIs. An error goes back to the model.
