# ChronoSeed 1.0.0-rc1 — performance, reliability and distribution

Owner: Mustafa Elsherif. Research release candidate, not independently security audited.

## Local tests
The original 28 tests remain unchanged. 9 new tests cover cache isolation/LRU, gating, four compression choices, old envelope import, atomic commit, pre/post replace failure recovery, CLI, discovery and cross-instance refresh. Local run: 37 passed in 29.30 seconds (Python 3.13). Optional runtime dependencies are not bundled. CI verifies actual pretrained ONNX and NLI, not just a mock.

## Model and calibration
The CPU graph is `all-MiniLM-L6-v2/onnx/model_quint8_avx2.onnx` with attention-mask mean pooling and L2 normalization, a 512-entry LRU in RAM, and local tokenizer. Cache clearing on seed unload is best effort, not RAM erasure. The NLI gate requires topical similarity before inference and then both minimum contradiction probability and margin over other classes. The measured calibration selected .50 similarity, .80 margin, .95 probability, now the shipped defaults; configurable through the `NLIGate` interface; evaluation grid selects only on 30 calibration examples, evaluates once on 30 disjoint pairs. No promise of zero false positives. Prior v0.2 learned benchmark: 749.60 ms mean rank + mock query; a separate three-pair NLI smoke misclassified its one neutral pair. Neither is a population estimate. Same-runner ONNX, NLI and compression results below are from completed CI.

## Seed envelope
Legacy `CSEED\0\1` uncompressed remains readable. New `CSEED\0\2` uses authenticated header and an encrypted compression marker (`Z`, `L`, `S` for zlib, LZMA, optional Zstd). Zstd export falls back to zlib if optional module unavailable; Zstd import requires it. Expanded payload bounded to 16 MiB. Full profile retains history and low-rank projection; compact retains active only and zero projection in the compatible schema. Compact discards superseded/dormant history and cannot restore it later. Both retain canonical schema 1.0 inside the envelope. New compressed artifacts require RC1 readers; use `compression=none` to export legacy-compatible artifacts. Compression is applied before AES-GCM; ciphertext sizes may leak approximate information. Do not mix attacker-controlled and secret data in a shared export oracle.

## Live commit
`--live-commit` exposes four MCP tools (legacy invocation exposes three to preserve client compatibility). `--auto-commit N` optionally commits after N events. SQLite writer lock and encrypted intent journal coordinate same-seed writers with a single staging root. Pending events are retained on pre-replace failure; post-replace recovery recognizes the new ciphertext hash and acknowledges exactly the staged event IDs. Temp file is fsynced then atomically replaced; parent directory fsync on POSIX. Does not claim distributed atomicity, filesystem durability under all power-loss cases, or protection against a malicious local OS. Do not use a separate writer or move a bound seed without a deliberate migration. The seed is a distilled state: bootstrap uses the previous current anchors, preserves superseded history, reconstructs bounded salience from aggregate weights (saturated scores cannot recover original observations), and rejects backdated staged events. Raw event deletion is best effort. No permanent plaintext working DB. Cache contents remain process-local. A failure after replace can have committed the seed; status/restart reconciles the journal.

## CLI
`pip install -e .` then `chronoseed init`, `chronoseed ingest "I prefer Rust" --modality preference --salience .99`, `chronoseed commit`, `chronoseed query "Which language?"`, `chronoseed status`, `chronoseed mcp-config`. Use `--root PATH` before subcommands. Passphrase from `CHRONOSEED_SEED_PASSPHRASE` or interactive prompt. Config includes a placeholder, never the user's password; replace locally, preferably via secret injection. Desktop clients may store configuration as plaintext. New live staging stores use the passphrase by default; existing convenience-key stores keep their existing key. No public cloud service.

## Verified measured results (GitHub Actions)
Source commit: 5e5cc4f3077fb8d9bf0ae88737c256e1b323b81a; [model and MCP workflow](https://github.com/Mustafa-elsherif/chronoseed/actions/runs/51770502368); [offline tests](https://github.com/Mustafa-elsherif/chronoseed/actions/runs/51770502314).

| CPU rank + mock query | Mean ms | p95 ms | Recall@3 |
|---|---:|---:|---:|
| Uncached Torch | 472.116 | 487.671 | 13/14 |
| Uncached quantized ONNX | 142.150 | 157.323 | 13/14 |
| Warm ONNX LRU | 2.023 | 2.324 | 39/42 |

The same-runner warm speedup is 233.4x. Torch/ONNX cosine on one sanity-check sentence: 0.991714. Warm results exclude model load and are not full LLM generation or cold end-to-end CLI timing. The older 749.60 ms measurement was from a different evaluation/run and is not a controlled baseline.

| NLI test (30 held-out pairs) | Contradiction precision | Recall | Non-contradiction FPR | Neutral-only FPR |
|---|---:|---:|---:|---:|
| Raw argmax | 58.82% | 100% | 35% | 50% |
| v0.2 threshold | 66.67% | 100% | 25% | 30% |
| RC1 provisional | 75% | 90% | 15% | 10% |
| Calibrated RC1 | 80% | 80% | 10% | 0% |

Calibrated confusion matrix (rows true, columns predicted; entailment, neutral, contradiction): [[6,2,2],[0,10,0],[0,2,8]]. All three classes have 10 test examples. Two entailments still falsely predicted contradiction; two true contradictions abstained. The gate reduces false positives at a recall cost, not general zero-error NLI. Calibration on 30 different fictional examples selected the thresholds without using held-out labels.

| Encrypted artifact | None | zlib | LZMA | Zstd |
|---|---:|---:|---:|---:|
| Full | 34032 | 8713 | 8552 | 8485 |
| Compact | 16107 | 2213 | 2344 | 2175 |

Sizes in bytes on same fictional dataset, not a universal compression guarantee. Full Zstd versus uncompressed full: 4.01x; compact Zstd versus uncompressed full: 15.65x (also discards history/projection).

Original-release seed compatibility: local test generated encrypted fixtures using actual v0.1.0 and v0.2.0 tagged implementations and imported both in RC1 (4657 bytes each, schema 1.0). GitHub core jobs (Python 3.11, 3.12 and Torch projection) and installed CLI/official MCP client smoke completed successfully on the source commit. The calibrated-default follow-up runs core CI again.
