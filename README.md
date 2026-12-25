# ChronoSeed

**A memory for AI that knows when each fact was true, and travels in one encrypted file that you own.**

[![PyPI](https://img.shields.io/pypi/v/chronoseed?color=6152c8)](https://pypi.org/project/chronoseed/) [![Tests](https://github.com/Mustafa-elsherif/chronoseed/actions/workflows/ci.yml/badge.svg)](https://github.com/Mustafa-elsherif/chronoseed/actions/workflows/ci.yml) [![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776ab)](https://www.python.org/) [![MIT licence](https://img.shields.io/badge/licence-MIT-2f8f83)](https://github.com/Mustafa-elsherif/chronoseed/blob/main/LICENSE)

[**Open the demo**](https://chronoseed-app.onrender.com/) · [Architecture](https://github.com/Mustafa-elsherif/chronoseed/blob/main/docs/ARCHITECTURE.md) · [File format](https://github.com/Mustafa-elsherif/chronoseed/blob/main/docs/SEED_FORMAT.md) · [Security](https://github.com/Mustafa-elsherif/chronoseed/blob/main/SECURITY.md) · [Changelog](https://github.com/Mustafa-elsherif/chronoseed/blob/main/CHANGELOG.md)

[![ChronoSeed in the browser, with an invented person: 7 facts that hold now and 3 from the past. Python is shown as replaced by Rust.](https://raw.githubusercontent.com/Mustafa-elsherif/chronoseed/main/docs/images/demo.webp)](https://chronoseed-app.onrender.com/)

Assistants remember what you said, not when it stopped being true, and each one keeps its memory to itself. ChronoSeed stores facts with the period in which they held. When you change your mind, the new fact closes the old one and does not erase it. The result is a small file, locked with your passphrase, that any assistant on your machine can read.

## Start in a minute

```sh
pip install chronoseed
chronoseed init                 # asks for a passphrase

chronoseed ingest "I prefer Python" --modality preference --salience 0.9
chronoseed commit
chronoseed ingest "I prefer Rust" --modality preference --salience 0.9
chronoseed commit

chronoseed query "Which language do I prefer?"
```

```json
"answer": "According to your active memory, your programming language is Rust."
```

Python is still in the file, marked as replaced, with the dates between which it held. To look at a memory without installing anything, open the [demo](https://chronoseed-app.onrender.com/) and choose *Try live demo*.

## How a memory grows old

![How it works. Event: what was said, and when. Fact: with the time in which it held. Contradiction: a new fact closes the old one and does not erase it. Forgetting: what was unimportant and never came up again. Seed: one file, locked with AES-256-GCM.](https://raw.githubusercontent.com/Mustafa-elsherif/chronoseed/main/docs/diagrams/how-it-works.webp)

Nothing changes your identity by itself. `ingest` puts a statement aside, and `commit` works out what it closes, what it repeats and what has faded, then writes a new file in one step.

## Give it to your assistant

`chronoseed mcp-config` prints the settings for any client that speaks the Model Context Protocol. It connects over standard input and output, opens no port, and never prints your passphrase: you put that into the client's own environment.

The assistant receives only the facts that hold now, within a size limit, as data and not as instructions.

## Take it to your phone

```sh
chronoseed pair --relay https://chronoseed-relay.onrender.com
```

Scan the code that appears. The file crosses encrypted, can be fetched once, and expires after 15 minutes. The relay sees only ciphertext and keeps it in memory. The web app then works offline. `chronoseed export mobile.cseed` writes a copy by hand.

## What was measured

![Does it find the right memory? Fourteen questions over forty invented events, among the first three answers. Asked in the same words: 14 of 14. Asked in other words, plain install: 1 of 14. Asked in other words, with a language model: 13 of 14. A fact that changed, the newer one wins: 14 of 14.](https://raw.githubusercontent.com/Mustafa-elsherif/chronoseed/main/docs/diagrams/results.webp)

| Question | Result |
|---|---|
| Finds the memory when asked in the same words | 14 of 14 |
| Finds it when asked in other words, plain install | 1 of 14 |
| Finds it when asked in other words, with the [optional language model](https://github.com/Mustafa-elsherif/chronoseed/blob/main/docs/UPGRADE_020.md#local-learned-models) | 13 of 14 |
| Keeps the newer of two facts that disagree | 14 of 14 |
| Notices a contradiction in free text, with the optional model | 8 of 10 found, 2 of 20 raised by mistake |

The plain install compares words, so ask it in the words you used. For questions in any words, install `chronoseed[models]` and point it to a model on your disk. The tests are small and the people in them are invented. Reports: [plain](https://github.com/Mustafa-elsherif/chronoseed/blob/main/benchmarks/realistic-eval.json), [with the model](https://github.com/Mustafa-elsherif/chronoseed/blob/main/benchmarks/learned-realistic-eval.json), [contradictions](https://github.com/Mustafa-elsherif/chronoseed/blob/main/benchmarks/nli-calibration.json).

## What keeps it private

- The whole file is encrypted with AES-256-GCM. The key comes from your passphrase through 600,000 rounds of PBKDF2. One changed byte and it will not open.
- Everything runs on your machine. The only network step is pairing, and only when you ask for it.
- The browser opens the same file with WebCrypto and keeps nothing in clear on the disk.

There is no way back from a lost passphrase. Nobody outside the project has audited the security yet, so do not trust it with what you cannot afford to leak. The limits are written down in [SECURITY.md](https://github.com/Mustafa-elsherif/chronoseed/blob/main/SECURITY.md).

## Commands

| Command | What it does |
|---|---|
| `init` | Makes a new identity in `~/.chronoseed` (or `--root PATH`) |
| `ingest`, `commit` | Puts a statement aside, then folds what is waiting into the file |
| `query`, `status` | Answers from the facts that hold now, and counts them |
| `mcp-config` | Prints the settings for an MCP client |
| `export`, `pair` | Writes a copy, or sends one to a phone |
| `mobile` | Serves the web app from your own computer |

`CHRONOSEED_SEED_PASSPHRASE` replaces the prompt in scripts.

## Work on it

```sh
git clone https://github.com/Mustafa-elsherif/chronoseed.git && cd chronoseed
pip install -r requirements-dev.txt
python -m pytest -q
python -m examples.temporal_demo
```

`chronoseed/` holds the package and `mobile/pwa/` the web app. `python -m chronoseed.api.main --root .chronoseed --owner me --port 8765` starts the local HTTP API, with a bearer token.

Made by [Mustafa ElSherif](https://github.com/Mustafa-elsherif). Code under the [MIT licence](https://github.com/Mustafa-elsherif/chronoseed/blob/main/LICENSE). Libraries and model weights keep their own.
