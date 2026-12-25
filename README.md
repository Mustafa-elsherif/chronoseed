# ChronoSeed

**A memory for AI assistants that knows when things were true, fits in one encrypted file, and moves with you from one model to another.**

[Architecture](docs/ARCHITECTURE.md) · [The file format](docs/SEED_FORMAT.md) · [Security](SECURITY.md) · [Release notes](docs/RELEASE_100_RC1.md)

In 2024 you said that you write Python. In 2026 you said Rust. Most assistants either forget one or mix them up. ChronoSeed keeps both with their dates, answers with the one that holds now, and can still say what came before.

```mermaid
flowchart LR
    A[What you say] --> B[Events with dates]
    B -->|consolidation| C[Facts, each with the time it held]
    C -->|export| D[(One encrypted file)]
    D -->|load| E[Any other computer or model]
    B -.->|unimportant and never repeated| F[Forgotten]
```

- **It keeps time.** A new fact closes the old one and does not erase it. Events that arrive late are put in their right place.
- **It forgets.** What was not important and never came up again fades, by a formula that is written down.
- **It is yours.** Everything runs on your computer. The memory leaves only as a file locked with AES-256-GCM and your passphrase.
- **It works with any model**, through a local HTTP interface, a command line and an MCP server.

## Try it

Python 3.11 or newer.

```sh
git clone https://github.com/Mustafa-elsherif/chronoseed && cd chronoseed
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt && pip install -e .

python -m examples.temporal_demo                  # a preference that changes, and what is remembered
python -m api.main --root .chronoseed --owner me --port 8765
```

The server listens on this computer only and prints a token to use with it.

```sh
curl -X POST localhost:8765/ingest -H "Authorization: Bearer $TOKEN" -H "content-type: application/json" -d '{
  "id": "event-1", "timestamp": "2024-01-01T00:00:00Z", "modality": "preference",
  "content": "I prefer Python", "salience_score": 0.85, "confidence": 0.9,
  "claim": {"subject": "user", "predicate": "programming_language", "value": "Python"}}'
```

| Endpoint | What it does |
|---|---|
| `POST /ingest` | Take in an event, and say if it contradicts another |
| `POST /reinforce` | This came up again |
| `POST /consolidate` | Turn events into facts, and forget what has faded |
| `POST /query` | Answer from what holds now |
| `POST /seed/export`, `/seed/load`, `/seed/unload` | Write, open and close the encrypted file |
| `GET /status`, `/health` | How much is remembered, and whether it runs |

## What was measured

On forty invented events with fourteen changes of mind ([report](benchmarks)):

| | |
|---|---:|
| Changes resolved to the fact that holds now | 14 of 14 |
| Questions with the right fact among the first three | 14 of 14 |
| The same questions in other words | 13 of 14 |
| Mean time to answer, with a small language model checking on a processor | 0.75 s |

The set is small and made up. It shows that the parts work together, not how the memory does on years of real life. Tests also cover a wrong passphrase, a file that was tampered with, and loading on a computer that never saw the events.

## How forgetting works

`S = clamp(S0 · exp(−λ · days) + α · log(1 + r), 0, 1)`

`S0` is how important the event was, `r` how often it came up again. A fact that never came up again and falls below the threshold is erased. A contradicted fact is kept as history.

## What to know before relying on it

- It understands facts that are given to it as claims, and only a small set of English sentences by itself. Other notes are counted and dropped, not guessed at.
- Identifiers, times and numbers in the local database are not encrypted, and the key lies beside it by default. Whoever takes the whole folder can read it.
- A lost passphrase cannot be recovered.
- It has had no outside security review. Read [SECURITY.md](SECURITY.md) before putting real personal information in it.

Made by [Mustafa ElSherif](https://github.com/Mustafa-elsherif).
