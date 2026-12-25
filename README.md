<div align="center">

# ChronoSeed

**Your memory. Your identity. Any AI.**

Portable Dynamic Temporal Neural Memory Protocol

[![Live demo](https://img.shields.io/badge/Live%20Demo-Render-6152c8)](https://chronoseed-app.onrender.com/) [![CI](https://github.com/Mustafa-elsherif/chronoseed/actions/workflows/ci.yml/badge.svg)](https://github.com/Mustafa-elsherif/chronoseed/actions/workflows/ci.yml) [![Python](https://img.shields.io/badge/Python-3.11%2B-3776ab)](https://www.python.org/) [![License](https://img.shields.io/badge/License-MIT-green)](https://github.com/Mustafa-elsherif/chronoseed/blob/main/LICENSE) [![Version](https://img.shields.io/badge/version-1.0.0-6152c8)](https://github.com/Mustafa-elsherif/chronoseed/blob/main/pyproject.toml)

[Architecture](https://github.com/Mustafa-elsherif/chronoseed/blob/main/docs/ARCHITECTURE.md) · [Security](https://github.com/Mustafa-elsherif/chronoseed/blob/main/SECURITY.md) · [Measured results](https://github.com/Mustafa-elsherif/chronoseed/blob/main/docs/RELEASE_100_VERIFICATION.md) · [Deployment](https://github.com/Mustafa-elsherif/chronoseed/blob/main/docs/DISTRIBUTION.md)

</div>

ChronoSeed is a local-first research system for portable, time-aware AI memory. It consolidates structured observations into an evolving identity, preserves superseded facts, and exports an authenticated encrypted `.cseed` file. No mandatory cloud service.

[![ChronoSeed in the browser, with a fictional identity: 7 active anchors and 3 historical states. Python is shown as superseded.](https://raw.githubusercontent.com/Mustafa-elsherif/chronoseed/main/docs/images/demo.webp)](https://chronoseed-app.onrender.com/)

## Why ChronoSeed?

| Conventional RAG (typical) | ChronoSeed |
| --- | --- |
| Retrieves passages from a corpus or chat logs | Builds active semantic anchors with temporal validity |
| Stale facts may compete with newer passages | Explicit supersession and mathematical forgetting |
| Persistence usually depends on an index/store | Portable AES-256-GCM encrypted artifact |
| Retrieval context may contain raw passages | Bounded identity kernel; no raw transcripts in the seed |
| Model/application integration varies | Local MCP, provider adapters and browser inspection |

These are design distinctions, not a claim that all RAG systems lack these capabilities or that ChronoSeed outperforms every alternative.

## 30-second quick start

**Try in browser.** Open the [PWA](https://chronoseed-app.onrender.com/) and choose **Try live demo**. The fictional timeline requires no account, seed, or backend. For sensitive memory, prefer the locally served copy and trust the deployment origin.

**Install the CLI.** Python 3.11 or newer:

```bash
pip install chronoseed
chronoseed init
chronoseed ingest "I prefer Rust" --modality preference --salience 0.9
chronoseed commit
chronoseed query "Which language do I prefer?"
```

**Connect MCP to Claude Desktop or Cursor.** Run `chronoseed mcp-config`, review the generated configuration, and install it in your client's local MCP settings. Supply the passphrase locally in the client's environment, never in shared config. Compatibility has been tested with the official MCP SDK; individual desktop clients are not independently certified.

**Pair mobile via QR.** Start a trusted relay (see [deployment](https://github.com/Mustafa-elsherif/chronoseed/blob/main/docs/DISTRIBUTION.md)), then:

```bash
chronoseed pair --relay https://chronoseed-relay.onrender.com
```

Scan the terminal QR on your phone, confirm the encrypted transfer, download the file and mount it with your passphrase. Use `--qr` to force QR output when stderr is redirected; JSON remains on stdout. QR capabilities are private and expire. For a browser-compatible standalone backup: `chronoseed export mobile.cseed --compression zlib`.

**Private desktop capture.** Run `chronoseed mobile`, open its displayed loopback URL and enter the local bearer token. On a phone use a private HTTPS proxy with an exact host allowlist. The public static site is not a desktop API proxy.

## Verified benchmarks snapshot

| Metric | Measured result |
| --- | ---: |
| Warm-cache quantized ONNX rank + mock query | 2.02 ms |
| Paraphrased Recall@3 | 92.86% (13/14) |
| Neutral-only false positives | 0% (0/10) |
| Compact Zstd vs uncompressed full seed | 15.65× smaller |
| v1.0.0 regression tests | 42/42 passed |

The measurements are from RC1 and the verified 1.0.0 release, on small fictional datasets. They are **not** full LLM-generation latency, universal NLI accuracy or production throughput. Overall contradiction FPR was 10%, recall 80%; compact export also discards history/projections. See [ONNX](https://github.com/Mustafa-elsherif/chronoseed/blob/main/benchmarks/onnx-performance.json), [NLI](https://github.com/Mustafa-elsherif/chronoseed/blob/main/benchmarks/nli-calibration.json), and [release verification](https://github.com/Mustafa-elsherif/chronoseed/blob/main/docs/RELEASE_100_VERIFICATION.md).

## How a memory grows old

![How it works. Event: what was said, and when. Fact: with the time in which it held. Contradiction: a new fact closes the old one and does not erase it. Forgetting: what was unimportant and never came up again. Seed: one file, locked with AES-256-GCM.](https://raw.githubusercontent.com/Mustafa-elsherif/chronoseed/main/docs/diagrams/how-it-works.webp)

## Architecture

```mermaid
flowchart TD
    A[Local ingestion] --> B[Encrypted SQLite and temporal graph]
    B --> C[Semantic NLI and sleep consolidation]
    C --> D[Semantic anchors and compression]
    D --> E[Encrypted .cseed]
    E --> F[Local MCP]
    E --> G[OpenAI-compatible adapter]
    E --> H[Web PWA / WebCrypto]
    E --> I[Optional ciphertext relay]
    I --> H
```

The optional local semantic stack uses MiniLM embeddings, quantized ONNX and NLI. A deterministic fallback works offline without model weights. A separate PEFT training pathway was tested on Qwen2.5-0.5B; the portable projection is not universally trained LLM LoRA.

## Development and verification

Python 3.11+. Install dependencies once (use a local wheelhouse for air-gapped environments).

```bash
pip install -r requirements-dev.txt
python -m pytest -q
python -m examples.temporal_demo
python -m examples.benchmark_realistic
python -m api.main --root .chronoseed --owner local-user --port 8765
```

The core API binds loopback, uses bearer authentication and supports ingestion, reinforcement, consolidation, seed import/export, and query. Automatic sleep runs only while the server is running. The CLI commands include init, status, ingest, commit, query, mcp-config, pair, export and mobile. See [architecture](https://github.com/Mustafa-elsherif/chronoseed/blob/main/docs/ARCHITECTURE.md) and [seed format](https://github.com/Mustafa-elsherif/chronoseed/blob/main/docs/SEED_FORMAT.md) for details.

## Security & scope

- AES-256-GCM protects seed payloads and sensitive database fields. Metadata and equality patterns can remain visible. Use strong unique passphrases and OS full-disk encryption.
- The hosted PWA caches only static assets. The browser supports uncompressed/zlib seeds, read-only offline inspection and lexical queries. Capture and commit require the trusted desktop; voice requires on-device recognition support. Clipboard/share explicitly disclose selected plaintext.
- The optional relay stores only opaque framed blobs in RAM, with single-use capabilities and 15-minute TTL. It cannot authenticate ciphertext; the recipient does. Free-tier sleep/restart loses pending transfers. It is not an abuse-resistant public service.
- Keep the desktop API private. A trusted HTTPS origin, browser and device are required. No forensic erasure, independent security audit, physical mobile-device certification or universal personalization claim.

See [SECURITY.md](https://github.com/Mustafa-elsherif/chronoseed/blob/main/SECURITY.md), [release verification](https://github.com/Mustafa-elsherif/chronoseed/blob/main/docs/RELEASE_100_VERIFICATION.md), and [distribution guide](https://github.com/Mustafa-elsherif/chronoseed/blob/main/docs/DISTRIBUTION.md).

## License

[MIT](https://github.com/Mustafa-elsherif/chronoseed/blob/main/LICENSE) for project code. Third-party libraries and model weights retain their own licenses. Maintained by Mustafa Elsherif.
