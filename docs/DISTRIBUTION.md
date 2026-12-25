# Distribution and operational checklist

- Run `python -m pytest -q` and inspect CI and browser smoke logs.
- Run the wheel installation smoke test outside the repository. Confirm PWA assets are included.
- Confirm the PyPI project name and owner in the authenticated PyPI UI. A missing search result does not prove availability.
- In PyPI Trusted Publishing configure project `chronoseed`, GitHub owner `Mustafa-elsherif`, repository `chronoseed`, workflow `release.yml`, environment `pypi`. Protect the GitHub environment with a required reviewer. The manual workflow has a publish flag; leave it false for validation. See https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/.
- Project code is licensed under MIT; third-party dependencies and model weights retain their own terms. Review their licenses before redistribution.
- Use `chronoseed mobile` on loopback. For mobile access, use a private HTTPS reverse proxy with exact hostname allowlist, no public exposure; e.g. Tailscale Serve. Install on home screen via browser. Offline viewing requires first loading and caching shell plus a compatible encrypted file. Mount only from a trusted origin. The browser supports uncompressed and zlib envelopes; desktop export converts supported LZMA/Zstd envelopes to zlib.
- Voice requires browser-local speech recognition and an installed language pack. No automatic cloud speech. No persistent plaintext drafts. Ingest/commit uses the trusted desktop bridge. Copy/share intentionally discloses selected plaintext.
- Relay is optional and single-process, RAM-only with expiring capabilities and bounded storage. It validates framing, not encryption authenticity. Deploy privately behind HTTPS with rate limits. Transfer is one-time and does not guarantee delivery if the response is interrupted. Validate the downloaded file before replacing an identity. No background synchronization or merge guarantee.
- Physical iOS/Android device testing and independent security auditing remain required before production certification.
