# ChronoSeed v1.0.0 — local-first portable AI memory

## Quick Start (30 seconds)

**After PyPI publication is confirmed** (not yet published by this repository update):

```bash
pip install chronoseed
```

For now, clone the repository and run `pip install .`, or install the built wheel. Then:

```bash
chronoseed init
chronoseed ingest "I prefer Rust" --modality preference --salience 0.9
chronoseed commit
chronoseed query "Which language do I prefer?"
chronoseed mcp-config
chronoseed mobile
```

Choose a private passphrase (12+ characters). Open `http://127.0.0.1:8767` and enter the displayed bearer token to connect to the same desktop identity. Use `chronoseed mcp-config` for a local MCP client; supply the passphrase in the local client's environment, never in public config. For a phone, serve the bridge through a **private HTTPS** reverse proxy (e.g. Tailscale Serve), passing the exact allowed proxy hostname to `chronoseed mobile --host YOUR-HOSTNAME`; never expose the desktop API publicly. Use the browser's Add to Home Screen option. Browser-side mount supports uncompressed/zlib seeds; the trusted bridge converts other supported codecs using its configured passphrase (install `chronoseed[zstd]` for Zstd). Offline read/query/copy and encrypted backup work after caching the shell; capture is staged on the desktop when connected, offline drafts stay in RAM only. Voice is on-device only where supported. Context sharing is deliberate plaintext disclosure to the selected app.

### Optional encrypted handoff

Run `chronoseed-relay --origin https://YOUR-PRIVATE-PWA-HOST` behind a trusted HTTPS proxy (default loopback port 8766). Then `chronoseed pair --relay https://YOUR-RELAY-HOST` uploads the existing encrypted seed and prints a single-use pull JSON for the phone. For reverse handoff: `chronoseed pair --relay https://YOUR-RELAY-HOST --receive`, paste the push JSON into the PWA, then `chronoseed pair --pull` to receive `received.cseed` separately; review before replacing any identity. Never paste capabilities into public chats. Relay state is volatile, single-process, and expires after 15 minutes. No passphrase is sent; the relay can inspect framing but cannot prove encryption or authenticity. Recipient verifies AES-GCM and integrity. No retry guarantee after successful pull or interrupted response. See [distribution checklist](docs/DISTRIBUTION.md).

## Performance and release evidence

See [v1.0.0 verification](docs/RELEASE_100_VERIFICATION.md) and [RC1 measured benchmarks](docs/RELEASE_100_RC1.md). New: quantized ONNX, bounded cache, NLI gate, recoverable live MCP commit, compressed full/compact seeds and `chronoseed` CLI. Install with `pip install -e .`.

# ChronoSeed

**Portable Dynamic Temporal Neural Memory Protocol** — a local-first research foundation for time-aware AI identity memory.

ChronoSeed is not a chat-history RAG system. It ingests validated events, consolidates structured observations into time-bounded semantic anchors, forgets low-salience unreinforced isolated trivia, preserves contradictory historical episodes, and exports a portable AES-256-GCM encrypted seed. The reference adapter answers from active anchors in a mounted seed without accessing the source database. A low-rank embedding-space projection is included; it is not a trained LLM LoRA.

## Start offline

Python 3.11+; dependencies must be installed once (from a local wheelhouse if fully offline).

```sh
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python -m pytest -q
python -m examples.temporal_demo
python -m api.main --root .chronoseed --owner local-user --port 8765
```

The CLI binds only `127.0.0.1`. It prints a generated bearer token if `CHRONOSEED_API_TOKEN` is not set; keep it private. Set a strong token in the process environment to avoid printing it. Automatic sleep runs every 3600 seconds while the server process runs; `--sleep-interval 0` disables it. The scheduler is not an operating-system daemon. `create_app()` defaults to manual sleep for deterministic library tests. Do not expose this service to the public internet.

## Local API

Except `/health`, requests require `Authorization: Bearer <local token>`. JSON bodies are limited to 64 KiB. The `.cseed` filename is restricted to the private `seeds/` directory under the configured root. Passphrases are not logged by the application, and validation errors do not echo input. Use a long unique randomly generated passphrase; lost passphrases cannot be recovered.

| Endpoint | JSON body / response |
|---|---|
| GET `/health` | Service readiness |
| POST `/ingest` | `MemoryEvent`; returns conflict notices |
| POST `/reinforce` | `{"event_id":"event-1"}` |
| POST `/consolidate` | `{}` or `{"as_of":"2026-12-25T00:00:00Z","config":{"decay_per_day":0.0015,"reinforcement_factor":0.18,"prune_threshold":0.12}}` |
| POST `/seed/export` | `{"filename":"identity.cseed","passphrase":"<unique passphrase>"}`; optional `overwrite:true` |
| POST `/seed/load` | Same filename and passphrase; decrypts into process RAM |
| POST `/seed/unload` | No body |
| POST `/query` | `{"query":"Which programming language do I prefer?"}` |
| GET `/status` | Store counts, mounted state and automatic sleep status |

Example event:

```json
{"id":"event-1","timestamp":"2024-01-01T00:00:00Z","modality":"preference","content":"I prefer Python","salience_score":0.85,"confidence":0.9,"entities":["Python"],"claim":{"subject":"user","predicate":"programming_language","value":"Python"}}
```

`embedding` is optional (96 finite floats); a stable signed lexical hash is used when omitted. UTC offsets are normalized. Explicit claims are the reliable interface for arbitrary facts and decisions. The fallback extractor intentionally recognizes only a small set of unambiguous English patterns, such as programming-language preferences, favorite attributes, names and residence. Unsupported free-form notes are discarded at sleep and counted, not hallucinated into identity. The raw embedding is validated and stored temporarily, but the portable centroid is recomputed from structured labels to avoid packing raw chat representations. Case-insensitive consecutive values merge; an optional local NLI model can route bounded atomic statements to existing slots. No general semantic equivalence or arbitrary contradiction detection is claimed.

### Portability and provider adapters

Export from one process, copy the encrypted `.cseed` to a fresh process's seed directory, and load with the same passphrase. The destination database can be empty. The reference `MockAdapter` needs no network. A configured local OpenAI-compatible endpoint can be used with `create_app(adapter=OpenAICompatibleAdapter('http://127.0.0.1:11434/v1', 'your-installed-model'))`. The adapter sends the question and a bounded active-state JSON kernel, not raw transcripts or superseded facts. Use an actual tokenizer callback to enforce model-specific token limits; the default uses conservative UTF-8 bytes and excludes chat framing. Remote HTTPS is disabled unless explicitly enabled in code (`allow_remote=True`), which sends the kernel to that provider and may incur charges. No remote provider is contacted by the reference test suite.

Optional `torch` allows `peft_state_dict` and `attach_projection` on a compatible 96×96 layer with explicit `allow_untrained_projection=True`. The rank-four SVD projection is derived from active anchor centroids and applies a real numerical transformation. It is **not** a model-aligned or trained behavioral LoRA; attaching it to arbitrary transformer layers is invalid. A trained, model-specific adapter and independent behavior evaluation are required for that claim.

## Mathematical engine

`S = clamp(S0 * exp(-lambda * elapsed_days) + alpha * log(1+r), 0, 1)`.

The latest observation resets recency within a same-value episode; `S0` is maximum episode salience. `r` counts repeats plus explicit access reinforcement. Conflicting observations are ordered by event time (then confidence and event ID for exact ties), not arrival time. Prior episodes get a `valid_to` and `superseded` state; newer episodes receive a bounded authority boost. Old low-salience isolated slots are erased from the observation table with a minimal time watermark against stale resurrection. Contradicted history is retained; weak current episodes in such slots may become dormant and are excluded from the active kernel. Queries do not implicitly reinforce memories. A fresh sleep is required after pending events or access reinforcement before export.

## Tests and benchmark

```sh
python -m pytest -q
python -m examples.benchmark --events 1000
```

Tests cover the 2024→2026 lifecycle, encrypted portability, pruning, conflict resolution, out-of-order events and reversions, explicit reinforcement, graph restart persistence, tampering, incorrect passwords, path validation, request bounds, host checking, automatic sleep, local-provider payload, and optional PyTorch projection. The benchmark uses fictional repeated events; it measures local processing and compression, not LLM inference or production throughput. See [architecture](docs/ARCHITECTURE.md), [seed format](docs/SEED_FORMAT.md), [security](SECURITY.md), and the checked-in benchmark report.

## Scope

This is a tested foundational prototype, not a production security certification, a learned universal memory model, or a new standard already adopted by providers. The v0.2 database encrypts event bodies, structured observations and graph snapshots; IDs, timestamps, owner and numerical metadata remain visible. The default adjacent key does not defend against theft of the whole directory. The encrypted seed is portable but remains a sensitive identity artifact; its owner metadata is self-asserted, not a signed identity certificate. Python and the OS cannot promise secure erasure of RAM, swap, filesystem remnants or backups. See SECURITY.md before using real personal information.

## v0.2.0 upgrades
See [Upgrade guide](docs/UPGRADE_020.md) for encrypted local storage, model configuration, MCP stdio, optional PEFT training, backward compatibility and security boundaries. Run `python -m examples.benchmark_realistic` for the diverse fictional benchmark. The wire schema remains 1.0. Independent production security auditing and broad pretrained-model validation remain incomplete; focused pretrained-model experiments are documented in the benchmark reports.
