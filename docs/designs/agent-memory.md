# Design: agent memory

- **Status:** Proposed. None of this is built. We plan to use DynamoDB, starting with DynamoDB Local.
- **Date:** 2026-12-29
- **Issues:** [#19, remember traveler preferences](https://github.com/rshelar/travel-agent-orchestrator/issues/19)
  and [#20, keep long sessions within a token budget](https://github.com/rshelar/travel-agent-orchestrator/issues/20)
- **Background:** [Persistent memory in AI agents](../concepts/agent-memory.md) explains the ideas
  used here.

This describes how memory could work in a large travel service. It assumes high traffic where most
requests are about one user. That is an assumption, not a measurement of this project.

## Storage: DynamoDB

**Proposal:** use DynamoDB as the source of truth for user memory and conversations, with a separate
index for semantic search that is updated in the background.

Why it fits:

- The user ID spreads data evenly, because there are many different users.
- Most requests need a few records for one user, not joins across users.
- Preferences are open-ended, so flexible attributes help.
- Conversations grow all the time, and memory is read while the user is waiting for a reply.

| | PostgreSQL | DynamoDB | Cassandra |
|---|---|---|---|
| **Data model** | Relational, plus JSONB | Key-value and document | Wide-column, typed schema |
| **Scaling** | Depends on the deployment | Managed partitioning and capacity | Distributed cluster |
| **Queries** | Flexible SQL and joins | Designed around keys | One table per kind of query |
| **Consistency** | Transactions | Strong reads where supported, conditional writes | Tunable, with lightweight transactions |
| **Operations** | Depends on the deployment | Managed by AWS | More control, more work if self-managed |

We prefer DynamoDB to Cassandra so that we can focus on the agent and not on running a cluster.
Cassandra is a valid choice when portability, control over replication or existing infrastructure
matters. PostgreSQL remains a good choice for relational queries and transactions. NoSQL is not
better in general.

### Why DynamoDB in this project

**To learn it.** One user with a few preferences would fit easily in SQLite, which we plan to use for
eval results in [decision record 3](../decisions/0003-trace-and-eval-storage.md). We choose DynamoDB
to get hands-on experience with a NoSQL database: designing keys around queries, conditional writes,
expiry and, later, partitions under load.

The example load below is not proof that DynamoDB is required. PostgreSQL may also handle a few
thousand simple operations per second.

To keep the project easy to run:

- All database code sits behind one small `MemoryStore` class.
- The agent still runs without DynamoDB, but does not remember anything between sessions.
- `python -m pytest` needs no database. Tests against DynamoDB Local run separately.

**What DynamoDB Local cannot teach.** It is good for keys, queries and conditional writes. According
to its [usage notes](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/DynamoDBLocal.UsageNotes.html),
it has no table partitioning, ignores throughput settings, and does not report conflicts between
transactions. Uneven keys, throttling and cost need a short experiment on AWS, with generated users
and a budget alert. There, one partition handles up to
[3,000 read units and 1,000 write units per second](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/bp-partition-key-design.html).

## Architecture

```mermaid
flowchart TD
    A[Agent orchestrator] --> M["Memory service<br/>auth, retrieval, validation"]
    M --> D["DynamoDB, the source of truth<br/>profiles, preferences, episodes,<br/>sessions, messages"]
    M --> V["Vector or hybrid search index<br/>candidate IDs, filtered by user<br/>may lag behind"]
    D --> S["DynamoDB Streams<br/>reports changes"]
    S --> W["Embedding worker<br/>safe to retry"]
    W --> V
```

**Reading**

1. Authenticate the user, and load their relevant preferences and task state.
2. If older history is needed, search the index (OpenSearch or Qdrant) for memory IDs.
3. Fetch those records from DynamoDB. Check the owner, the version and that they are not deleted.
4. Assemble the context. Use strongly consistent reads from the base table when the latest value
   matters.

**Writing**

1. Save conversation events.
2. Extract and combine candidate memories when the session ends, or in the background.
3. Apply updates conditionally, based on the record's version.
4. DynamoDB Streams sends each change to a worker, which updates or removes the index entry.
5. Handle duplicates, retries, ordering and failed events. Regularly compare the index with
   DynamoDB and repair differences.

**Corrections and deletions** must take effect before an outdated index entry can be used. Filter out
stale results, and pass the change on to caches, summaries and indexes.

**Optional parts:** Redis if measurements show a need for caching, S3 for large files, queue-backed
workers or Lambda for extraction and indexing, and OpenTelemetry for traces.

Booking approvals and task state are authoritative records. They are never inferred memories.

## Data model

| Partition key | Sort key | Purpose |
|---|---|---|
| `USER#david` | `PROFILE` | Core profile, limited in size |
| `USER#david` | `PREF#diet` | One preference |
| `USER#david` | `PREF#flight_type` | One preference, under a standard key |
| `USER#david` | `MEM#timestamp#id` | Past episode, in time order |
| `SESSION#123` | `MSG#000001` | Message, in order (separate table) |
| `USER#david` | `SESSION#timestamp#123` | List of a user's sessions (separate table) |

Each memory has a value or content, `scope`, `source_session_id`, `source_type`, `version`,
`updated_at` and an optional expiry.

**Shape of the records**

- Store each preference and episode as its own record: the same outer fields, with a flexible value.
  Do not add a column for every possible preference, or let one JSON document grow without limit.
- Small records also avoid DynamoDB's 400 KB item limit, reduce conflicts between updates, and can
  expire individually.
- Use one standard key for equivalent preferences, such as "nonstop flights" and "avoid layovers".
- A compact profile can be generated from the preference records. Do not update both separately.

**Access**

- Use `GetItem` for an exact key, `Query` with `begins_with` for preferences, and range queries for
  recent episodes. Paginate the results.
- The application supplies the user ID. Never trust one that comes from the model.
- Expired records are removed with a delay, so check the expiry when reading.
- Use conditional writes for concurrency and idempotency. Use transactions when several
  authoritative records must change together.
- Avoid partitions that grow without limit or get most of the traffic. Split up long sessions or
  large histories if measured traffic calls for it.

## Example sizing

| Assumption | Value |
|---|---|
| Registered users | 10 million |
| Active each day | 10% |
| Turns per active user each day | 20 |
| Peak compared with average | 5 times |
| Per turn | 2 message writes, 3 memory reads |

This gives about 1,160 turns, 2,300 writes and 3,500 reads per second at peak. These are logical
operations, not DynamoDB capacity units. Check them against measured item sizes, retries and traces.

## Steps

Build the core parts by hand before adopting a memory framework, and build on the tool loop and the
evals from [#10](https://github.com/rshelar/travel-agent-orchestrator/issues/10).

**Features**

| Phase | What to build and learn |
|---|---|
| 1. Durable history | Save sessions, messages, tool calls and responses. Test restarts and user isolation. |
| 2. Structured memory | Extract when the session ends. Validate scoped updates, and load relevant preferences in a new session. |
| 3. Semantic retrieval | Embed summaries of past sessions. Add a `search_memory` tool and compare it with keyword search. |
| 4. Shorter context | Count tokens, summarize, inject selectively and keep hard constraints. |
| 5. Background processing | Durable events, idempotency, conflict resolution, retries and fresh indexes. |

**Infrastructure**

| Phase | What to build and check |
|---|---|
| 1. Local | DynamoDB Local with `boto3`: schema, reads and writes, persistence, isolation and integration tests. No AWS account needed. |
| 2. Cloud | AWS account with MFA, least-privilege IAM and budget alerts. Start with on-demand capacity, and check how the real service behaves. |
| 3. Indexing | Streams, a worker that is safe to retry, a vector index and `search_memory`. Test stale updates and deletes. |
| 4. Scale | Simulate many users. Measure p50, p95 and p99 latency, throttling, capacity used, cost, index lag and correctness. |

Suggested modules, all in `memory/`: `models.py`, `store.py`, `extractor.py`, `retriever.py`,
`consolidator.py` and `context_builder.py`. Tests would go in `tests/memory/` and evals in
`evals/memory/`.

## Open questions

Answer these before building, and record the choice in `docs/decisions/`.

1. **Should messages and preferences share a store?** Messages are many and rarely read again.
   Preferences are few and read often.
2. **Does saved history repeat the session trace** in
   [#8](https://github.com/rshelar/travel-agent-orchestrator/issues/8)?
3. **Which semantic search index, if any?** Decide only after keyword search has been measured.
   The DynamoDB Local notes say vector indexes are not supported there, which suggests the AWS
   service has them. Check this before adding OpenSearch or Qdrant.

## References

- [DynamoDB data modeling building blocks](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/data-modeling-blocks.html)
- [DynamoDB Local](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/DynamoDBLocal.html)
- [Cassandra documentation](https://cassandra.apache.org/doc/latest/)
