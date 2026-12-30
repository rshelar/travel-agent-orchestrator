# Persistent memory in AI agents

- **Status:** Design notes. None of this is built yet.
- **Issues:** [#19, remember traveler preferences](https://github.com/rshelar/travel-agent-orchestrator/issues/19)
  and [#20, keep long sessions within a token budget](https://github.com/rshelar/travel-agent-orchestrator/issues/20)
- **Design:** [how we might build it](../designs/agent-memory.md)
- **Concepts:** long-term memory, context engineering, memory lifecycle
- **Source:** a discussion with ChatGPT, starting from Chip Huyen, *AI Engineering: Building
  Applications with Foundation Models*, p. 503. These are recommendations. They have not been
  checked against what the industry actually does.

This note is a foundation for remembering a traveler between sessions, choosing what the model
sees, and managing memories over time.

## 1. Core principle

The application, or a managed agent service, keeps durable memory and gives the model only the
relevant parts. Do not replay every past conversation on every request.

Continuing a conversation with a response ID is not the same as long-term user memory that can be
searched.

## 2. Kinds of memory

| Kind | Purpose | Travel example |
|---|---|---|
| **Short-term, or working** | Messages, tool calls and results in the current session | Maui was chosen in this session |
| **Semantic** | Lasting facts and preferences about the user | Dietary restrictions, a preference for nonstop flights |
| **Episodic** | Past experiences and decisions | An earlier Maui itinerary |
| **Procedural** | Reusable ways of working | Verify travel logistics before finalizing a plan |
| **Task state** (separate) | The authoritative itinerary, budget, booking and approval records | This is more than model memory |

## 3. Storage

Memory needs a durable store that is the source of truth. Searching past memories by meaning also
needs a search index, which is built from that store and can be rebuilt. Caching and storage for
large files are optional.

These are logical roles. They do not mean that several databases must be deployed. The
[design doc](../designs/agent-memory.md) compares specific databases and proposes one.

## 4. Two paths

| Read path (the user is waiting) | Write path (often in the background) |
|---|---|
| Authenticate the user. Load their profile and task state. | Save conversation events durably. |
| Retrieve relevant past memories, using the query and metadata. | Extract candidate facts, preferences and episodes. |
| Rank, filter and assemble context within the token budget. | Check source, scope, conflicts and duplicates. |
| Call the model and run tools. Retrieve more context if needed. | Apply idempotent updates. Refresh indexes and record audit events. |

Updates the user asks for explicitly, and authoritative task changes, may need to be saved
immediately. Background extraction can be eventually consistent. Use durable events and processing
that is safe to retry, so that memories are not lost.

## 5. When to extract memories

| When | Trade-off |
|---|---|
| **After each turn** | Fresh but repetitive. Adds model cost, and possibly latency. |
| **When the session ends** | Simple and inexpensive, but needs a way to recover abandoned sessions. **Recommended first.** |
| **In a background worker** | Does not slow down replies, but needs a queue, retries, ordering and consistency handling. |

## 6. How to retrieve memories

- **Automatic injection:** always load a compact set of relevant, structured preferences. Optionally
  add the top few memories for the current query. Useful for preferences that apply often.
- **Retrieval by the model:** offer `search_memory(query, top_k)` as a tool. The application supplies
  the authenticated user ID and enforces access, so the model cannot choose another user.
- **Both, which is recommended:** inject stable, relevant preferences, and let the model search for
  historical details when it needs them.

Use keyword or vector search, metadata filters, recency and reranking as evaluation justifies them.
This is a specialized form of RAG over the user's history.

## 7. What deserves to be remembered

These examples come from the session in
[#7](https://github.com/rshelar/travel-agent-orchestrator/issues/7).

| The user says | Treat it as |
|---|---|
| "I eat non-veg but only chicken." | Candidate lasting dietary preference |
| "I prefer comfortable travel." | Candidate lasting travel preference |
| "I want to visit Maui in May 2027." | State of the current trip |
| "Spend at most $1,000 on surfing and hiking." | Hard constraint for this trip |
| "I visited Maui ten years ago." | Episodic memory |
| "I want an SUV for this trip." | Preference for this trip only. Do not generalize. |

## 8. Extracting and combining memories

Use a specialized extraction prompt with structured output. The model proposes operations, and
application code validates and applies them. Support `ADD`, `UPDATE`, `MERGE`, `SUPERSEDE`,
`DELETE`, `EXPIRE` and `NO_OP`. Avoid a memory that only ever grows.

Suggested fields for each record:

- **Identity:** `memory_id`, `user_id`, `version`
- **Content:** `category`, content or typed value, `scope`, optional embedding
- **Source:** `source_session_id`, `source_message_id`, and whether it was stated or inferred
- **Time:** `created_at`, `updated_at`, validity period

**Example:** a user first prefers Airbnb and later prefers hotels. They then explain that Airbnb is
for family trips and hotels are for solo trips. Combine these by scope instead of overwriting every
preference. Recent explicit statements generally outrank older inferences. Ask the user when an
important conflict is still unclear.

## 9. Shortening the context

Keep the original conversation records, subject to the retention policy. In the context sent to the
model, combine:

- a summary of older turns
- recent messages in their original form
- relevant retrieved memories
- the authoritative task state

Keep hard constraints, and keep each tool call together with its result. Reserve room for the
model's output and reasoning.

## 10. Reliability, security and privacy

| Concern | Control |
|---|---|
| **User isolation** | Authenticate and authorize every read and write. Filter by user in both storage and retrieval. |
| **Privacy and deletion** | Let users inspect, correct and delete memories, and set how long they are kept. Apply deletions to indexes, caches and summaries too. |
| **Prompt injection and poisoning** | Treat retrieved text as untrusted data. Never turn outside instructions into lasting user policy. Check where a memory came from. |
| **Consistency** | Use versioned updates and resolve conflicts by scope. Stop slow workers from overwriting newer facts. |
| **Reliability** | Idempotent writes, processing that is safe to retry, durable checkpoints and failure recovery. |
| **Observability** | Trace memory IDs, retrieval decisions, updates, token cost and latency. Redact sensitive content in logs. |
| **Resource limits** | Limit how often memories are extracted, how much is retrieved, and the size of the context. |

## 11. Evaluating memory across sessions

| Scenario | Expected result |
|---|---|
| Dietary preference given in session 1 | Applied in session 2 when relevant |
| Accommodation preference changes | The new preference wins, within its scope |
| Budget for one trip | Not carried over to another trip |
| User mentions an old vacation | The relevant episode is retrieved |
| Different user, or deleted memory | Nothing unauthorized or deleted is retrieved |
| Unrelated request | Irrelevant memories are not injected |

Compare three versions: no memory, a structured profile, and a structured profile with semantic
retrieval. Measure how well constraints are kept, retrieval precision and recall, stale memories,
leaks between users, task success, token cost and latency.

Establish baselines before optimizing, and report measured results, not assumed improvements.

## 12. Further reading

These solve different problems. Compare them after building a baseline.

- **Mem0:** personalized memory
- **Graphiti:** knowledge graphs that change over time
- **Letta:** agents that keep state
- **LangGraph:** checkpoints and stores
- **pgvector:** vector search in PostgreSQL
