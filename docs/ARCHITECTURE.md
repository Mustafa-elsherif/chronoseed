# Architecture

```mermaid
flowchart TD
 E[MemoryEvent / explicit claim] --> I[Ingestion / UTC / idempotency]
 I --> S[SQLite raw + observations]
 S --> C[Sleep / order episodes / decay]
 C --> G[NetworkX temporal graph persisted in SQLite]
 G --> P[Anchor centroids / int8 / rank-4 projection]
 P --> A[AES-256-GCM encrypted .cseed]
 A --> M[Fresh in-memory mount]
 M --> K[Active-state kernel / budget]
 K --> Q[Offline mock or configured LLM]
 M --> L[Optional compatible PyTorch projection hook]
```

## State and consistency

SQLite uses a single transaction for observation updates and graph consolidation. The event table holds full event bodies only until a sleep cycle. A unique ID fingerprint prevents replays and conflicting ID reuse. A compound index supports predecessor/successor queries. The graph is a NetworkX MultiDiGraph saved as node-link JSON in SQLite, avoiding a separately committed graph file. Ingestion updates indexed observations immediately; graph queries expose the most recent consolidated snapshot. Event-time ordering is deterministic, even for backfilled observations and same-time conflicting assertions. Future events are left pending and prevent export until consolidated. Sleep time cannot move backward. A forgotten-slot cutoff protects against late resurrection but may reject legitimate old backfills; this is a documented privacy-first trade-off.

## Memory representation

A claim is an explicit `(subject,predicate,value)` slot assertion; mutually independent values need distinct slots. Each maximal consecutive same-value episode becomes an anchor, with time range, last observation, weight, authority, number of observations, reinforcement count, and centroid. Contradicted history remains in the encrypted artifact, not in current prompt context. Superseded edges carry a closed `valid_to`; current edges have null `valid_to`. Intervals are half-open by design. Equal-time assertions are ordered by confidence and ID, possibly creating zero-duration historical episodes. Active and dormant current episodes are distinguished. Only active episodes are used for inference. The algorithm does not infer truth from confidence or support multi-valued temporal logic.

## Forgetting model

Days are the time unit. Default lambda=0.0015/day, alpha=0.18, threshold=0.12, authority boost=0.10. Repetition and explicit access use a logarithmic reinforcement term. The clamp prevents weights above one. Isolated unreinforced episodes below threshold are deleted, while contradictory history is preserved. Raw events without retained structured observations are expired rather than distilled by an untrusted language model. The local SQLite stores observation-level history to support event-time recomputation, so consolidation is not a bounded-storage guarantee. Seed export removes raw event bodies, event embeddings and observation rows, retaining only episodes and structured centroids. The benchmark uses repetition-heavy input, where this representation is especially compact.

## Provider independence

The adapter never queries the local event store. It consumes a verified seed only, ranks active anchors, and packs a bounded identity kernel. A byte-count budget is conservative for byte-based tokenizers; custom exact counters are supported. The mock uses deterministic lexical matching and may return unknown. The OpenAI-compatible provider is optional, no tools or agent execution, loopback-only by default. The projection is rank-four in the memory embedding space; the PEFT-style dictionary and compatible linear hook are not trained model adapters.
