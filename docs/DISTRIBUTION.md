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

## Static PWA on GitHub Pages
1. Open https://github.com/Mustafa-elsherif/chronoseed/settings/pages and choose GitHub Actions under Build and deployment → Source.
2. Open https://github.com/Mustafa-elsherif/chronoseed/actions/workflows/pages.yml and run the workflow on main, or push a commit. Verify https://mustafa-elsherif.github.io/chronoseed/ before sharing. All shell assets and the service-worker scope are relative.

## Optional Render relay
1. Open https://dashboard.render.com/blueprints and choose New Blueprint. Connect the ChronoSeed repository and main branch.
2. Review render.yaml, keep the free plan, and deploy. The blueprint serves only the relay Docker container, not the private desktop bridge. Health check: /health; PORT is supplied by Render. CHRONOSEED_RELAY_ORIGINS is an exact comma-separated list of origins, default blueprint value https://mustafa-elsherif.github.io (no project path). Never use *. Configure upstream abuse controls if exposing publicly. Check the service health before pairing.

The QR contains a one-time capability in a URL fragment (never the passphrase); do not publish screenshots of real pairing sessions. Scan it only on a trusted phone. The public PWA asks for explicit transfer approval; the recipient must mount and authenticate the downloaded encrypted file. The free relay can sleep, lose transfers on restart, and has no production availability guarantee.

## Hosted Render frontend
The static UI is deployed independently at https://chronoseed-app.onrender.com/ and the optional relay at https://chronoseed-relay.onrender.com/health. The relay root is not an application UI. Both GitHub Pages and Render frontend origins are explicitly allowed in relay CORS. QR links default to the Render frontend. Public sites do not accept desktop bearer tokens; use the private desktop bridge for capture and commit. No decrypted seed is sent to the relay.
