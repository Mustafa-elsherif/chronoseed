# CSEED v1 envelope and schema

All integers in the magic are literal bytes, not platform-native structures. File max 16 MiB. Version 1 uses a fixed KDF cost to avoid untrusted parameters controlling resource use.

| Byte offset | Length | Meaning |
|---|---:|---|
| 0 | 7 | `43 53 45 45 44 00 01` (`CSEED`, zero, version 1) |
| 7 | 16 | Random PBKDF2 salt |
| 23 | 12 | Random AES-GCM nonce |
| 35 | remaining | Ciphertext with appended 16-byte GCM tag |

KDF: PBKDF2-HMAC-SHA256, 600,000 iterations, UTF-8 passphrase, 32-byte key. AES-256-GCM AAD is the complete 35-byte header. All metadata and graph/adapter data are encrypted. No executable serialization or untrusted pickle. Plaintext is canonical UTF-8 JSON (sorted keys, compact separators, no NaN). SHA-256 of the canonical object with only `metadata.integrity_hash` omitted is stored as that field, then the complete payload is authenticated and encrypted. SHA-256 is not a signature; GCM provides integrity under the passphrase-derived key.

Payload:
- `metadata`: schema_version `1.0`, created_at, as_of (UTC), owner_id, integrity_hash.
- `anchors`: distilled graph edge records. Each contains anchor_id, subject, predicate, value, valid_from, valid_to, last_seen, weight, authority, status, reinforcement, observations, 96 signed int8 centroid entries and scalar centroid_scale. Node IDs are deterministically reconstructed from the subject/slot/value. Quantization is symmetric; original values are approximated by `centroid * centroid_scale`.
- `micro_adapter`: kind `lexical-low-rank-projection-v1`, dimension 96, rank 4, alpha, A (4×96), B (96×4). Projection derived from active semantic-anchor centroids using SVD. Not LLM-trained.

Import authenticates before JSON parsing, validates the integrity hash, version, dimensions, temporal intervals, duplicate anchors, one current value per slot, finite numeric values and canonical serialization. Decrypted seed is not saved to any file by the importer. Export uses a private temporary ciphertext file then an atomic link or replacement. No overwrite unless requested. The format offers confidentiality and integrity but not rollback prevention, trusted identity, public-key signing, or key recovery. Future format versions require an explicit migration design.
