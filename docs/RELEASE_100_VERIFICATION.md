# ChronoSeed 1.0.0 — release verification

Source commit: `901712689c349d87de622d174242680022e35b76`.

## Verified evidence

- [Core regression CI](https://github.com/Mustafa-elsherif/chronoseed/actions/runs/51826721344): Python 3.11: 41 passed, 1 optional Torch skip (21.75 s); Python 3.12: 41 passed, 1 optional Torch skip (22.45 s); dedicated PyTorch job: 42 passed (27.39 s). Each recorded one warning. The 37 original tests are unchanged.
- [Launch packaging and mobile verification](https://github.com/Mustafa-elsherif/chronoseed/actions/runs/51826721290): 41 passed, 1 optional skip (21.92 s); actual Node WebCrypto authenticated uncompressed and zlib Python-generated seeds, rejected incorrect passwords and tampering; actual Chromium 390x844 mobile viewport test mounted a fictional seed after offline reload, returned Rust and cleared the displayed kernel on lock. Wheel and source distribution built, Twine checks passed, wheel installed outside the repository and packaged PWA assets validated. The CI artifacts include the mobile screenshot and distributions.
- Locally, the five new launch tests passed (13.88 s). A full local test run timed out in the execution environment; the completed GitHub PyTorch suite establishes the 42/42 result.
- Relay tests exercised expiry, one-time push/pull, invalid framing rejection, both CLI handoff directions and decryption on receipt. The relay is a bounded volatile ciphertext buffer, not a distributed sync system. It cannot verify AES-GCM without a key; the recipient authenticates.

## Distribution status

Version 1.0.0 is in the repository, and CI produced installable distributions. ChronoSeed 1.0.0 was published to [PyPI](https://pypi.org/project/chronoseed/) on 25 December 2026 by the [release workflow](https://github.com/Mustafa-elsherif/chronoseed/actions/runs/51842919213), through a trusted publisher and after the full test run. The subsequent UI and distribution polish adds an explicit MIT license for project code; third-party assets retain their terms.

## Mobile limitations

Chromium mobile emulation is not a physical iOS/Android device test. Browser-only mount and query support uncompressed and zlib seed envelopes; LZMA/Zstd require trusted desktop conversion. Standalone query uses lexical ranking; the desktop bridge uses configured local semantic models. Offline capture drafts are volatile and ingestion/commit require the trusted desktop. Voice is supported only where on-device recognition and an installed language pack are available. Copy/share deliberately disclose plaintext to the selected application. Private HTTPS is required for phone access and PWA secure-context features. Neither an independently audited production security claim nor a public relay deployment is made.

## RC1 measured performance

Use the earlier [verified RC1 benchmark](RELEASE_100_RC1.md) with the original qualifications: 2.02 ms warm-cache ranking plus mock response, 13/14 Recall@3, 0/10 neutral false positives (overall contradiction FPR 10%, recall 80%), 15.65x compact Zstd vs uncompressed full artifact (also omits history/projections), 37/37 RC1 local tests. These are not production-scale or full LLM-generation results.
