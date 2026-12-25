# Security and privacy boundaries

**Threat model:** protect a portable seed against unauthorized reading and undetected modification by someone without the passphrase; prevent ordinary remote web requests to a local-only authenticated service from accessing memory. This is not a security-audited production vault.

- Use strong, unique passphrases; PBKDF2 slows guessing but cannot compensate for weak passwords. AES-GCM uses fresh salt and nonce every export. Metadata is encrypted. Possession of a valid seed and password is sufficient to mount it; owner IDs are assertions, not verified identities.
- The v0.2 source SQLite store uses authenticated field encryption. SQLite secure_delete is enabled, but OS journals, backups, swap, crash dumps, legacy v0.1 databases and old versions can retain sensitive information. Use OS full-disk encryption, appropriate directory access controls and backup policies. The app cannot guarantee forensic erasure. The decrypted seed is never deliberately written to disk, but Python cannot guarantee memory zeroization, swap exclusion or secure deletion.
- CLI binds loopback; API has bearer auth, host checks, no CORS, request-size limits, restricted seed filenames, no validation error input echoes. Do not expose with a public reverse proxy or bind to an external network. Same-user malicious software, local filesystem races by privileged actors, compromised OS, denial of service and dependency vulnerabilities are outside guarantees. The server has no enterprise identity, multitenancy, rate-limit gateway, audit certification or key rotation system.
- A seed is data, not instructions. The provider receives active anchors as untrusted JSON. This is not a proven defense against prompt injection; never attach privileged tools or grant execution authority based on the kernel. Explicit structured values may themselves contain sensitive facts. Remote provider use must be opt-in and reviewed for privacy and billing. Local providers can also log prompts.
- Conflict resolution is a deterministic slot/time policy, not a truth oracle. Retained contradictory history can contain sensitive prior values; forgetting isolated trivia is not equivalent to a general privacy deletion request. To remove a store, stop the application, remove the source database and all exported copies/backups, and apply appropriate OS-level policies. No automatic erasure claim.
- Optional PyTorch projection is not trained on LLM weights. Do not inject it into arbitrary model layers or rely on it for safety decisions.

Report vulnerabilities privately to the repository owner if the project is later published. Never include real personal seed files, passwords or API tokens in issue reports.

## v0.2 storage update
Raw events, observation payloads and graph snapshots are encrypted with AES-GCM. The default adjacent random key is convenience protection only; configure a separate passphrase for protection against theft of the whole data directory. Metadata and equality patterns remain visible. SQLite secure_delete is logical best effort, not forensic erasure. Model weights trained on a private seed may reveal its contents; never publish them. MCP clients receive memory data and must be trusted. See docs/UPGRADE_020.md for migration, key management and scope.

## RC1
See `docs/RELEASE_100_RC1.md` for limits of the recoverable commit protocol, cache, compression, and passphrase handling. A seed must have one staging root and cooperating writers. An external writer, rollback, or malicious local OS is not covered.
