# ChronoSeed: local encrypted memory that can move between MCP clients

I've been working on a local-first temporal memory layer for LLM applications. Instead of sending chat logs to a vector database, ChronoSeed stages events, consolidates structured claims over time and exports an AES-256-GCM encrypted `.cseed` with active anchors and optional history. It supports stdio MCP, a local CLI and an optional on-device semantic provider. The mobile PWA can inspect supported encrypted files without network inference, or pair with a private desktop bridge for capture and commit.

RC1 numbers, with caveats: 2.02 ms warm-cache rank + mock response (same runner 472.12 ms uncached Torch), 13/14 Recall@3 on paraphrased questions, 0/10 neutral false positives on a small hand-written NLI test (overall FPR 10%, contradiction recall 80%), 15.65x compact-vs-full uncompressed artifact reduction (history omitted). 37/37 original RC1 local tests passed. These are not large-corpus or real LLM latency results.

The project uses quantized ONNX MiniLM, optional NLI, a low-rank embedding projection, and a separate PEFT fine-tuning script. LoRA training was only smoke-tested; it is not model-independent weight injection. I would love reproducible feedback from local-model users, especially on false conflict resolution and MCP compatibility. Please use fictional test memories, not private seeds, in issue reports.

Repository: https://github.com/Mustafa-elsherif/chronoseed
Benchmarks: https://github.com/Mustafa-elsherif/chronoseed/tree/main/benchmarks

Disclosure: I built this project. No claim of a security audit, PyPI availability before publication, or native app-store distribution.
