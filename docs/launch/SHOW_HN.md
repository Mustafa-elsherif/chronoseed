# Show HN: ChronoSeed – encrypted, portable temporal memory for AI assistants

I built ChronoSeed because I wanted AI memory to belong to the user, not a particular model. It is a Python local-first research project: capture events, consolidate changing facts and preferences, export an encrypted `.cseed`, and mount it in another process or MCP client. It uses SQLite, a temporal knowledge graph, AES-256-GCM and optional local MiniLM models. A CLI and mobile web interface support transferring encrypted memory and deliberately sharing a compact active-state kernel.

On the RC1 fictional benchmark, a quantized ONNX embedding model with a warm LRU cache gave 2.02 ms mean rank-plus-mock-response latency (472.12 ms uncached PyTorch, same CPU runner), with 13/14 Recall@3. This is not generative inference latency. On 30 held-out NLI pairs, neutral false positives were 0/10, overall contradiction FPR was 10%, and contradiction recall was 80%. Compact Zstd was 2,175 bytes vs 34,032 bytes for uncompressed full history (15.65x; compact omits history and projection). RC1 passed 37/37 local tests.

This is not a brain upload, lossless human identity, a security-audited product, or a universal LLM weight adapter. I would especially appreciate feedback on temporal conflict handling, encrypted handoff and local MCP ergonomics. The mobile interface is a PWA, not a native app. Model downloads are optional. No cloud inference is required for the reference adapter.

Code and setup: https://github.com/Mustafa-elsherif/chronoseed
Evidence: https://github.com/Mustafa-elsherif/chronoseed/blob/main/docs/RELEASE_100_RC1.md

Before posting: verify the package is published if you mention `pip install chronoseed`. Until then use the repository installation instructions. Do not claim the release is independently audited.
