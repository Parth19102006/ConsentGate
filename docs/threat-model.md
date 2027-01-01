# Threat model

Protect personal values, subject bindings, consent and policy versions, credentials, audit integrity and the private upstream. Treat upstream data, caller headers, dynamic keys and uploaded specifications as untrusted. Use synthetic inputs for all demonstrations.

| Threat | Required control and verification |
| --- | --- |
| Partner bypass or forged identity | Keep the raw service private. Bind authenticated partner, route, purpose and subject access. Test cross-role requests and direct access. |
| Scanner reaches unauthorized targets | Restrict origin and GET cases. Reject redirects, external schema references and caller-supplied URLs. Test malformed contracts and timeouts. |
| Hidden fields or unsafe payloads | Bound size, depth, paths and time. Validate content type and schema. Test unknown children, arrays, malformed bodies and ambiguous masks. |
| Withdrawal during fetch | Serialize the final version check and decision commit against revocation. Test concurrent requests. Data already released cannot be recalled. |
| Sensitive logs or altered evidence | Sanitize keys and use opaque references. Reject raw values and tokens. Verify sequence and hash chain against a trusted checkpoint. Deny on mandatory write failure. |
| Misleading proof | Compare equivalent successful cases only. Mark incomplete runs inconclusive. |
| Receiver replay or substitution | Check signature, audience, expiry, replay state and manifest before storage. Quarantine metadata only. |

P1 limits raw service access to loopback and verifies scanner credentials. Tests cover role substitution, missing and duplicate headers, and direct partner access. The [demo guide](../demo/README.md) describes the separate P1 and P5 topologies.

P4 uses distinct provisioned random tokens and short-lived sessions. Only SHA-256 digests of high-entropy tokens are stored. The browser holds the bearer token in memory and uses no cookies or browser storage. Requests resolve roles from the server, and duplicate authorization headers are rejected. Grant and revoke events commit in the same transaction as state changes. SQLite serializes writes before version checks. The partner check reads fresh state on the next request.

## P5 release ordering

The gateway first authorizes a fixed loan operation in a short read transaction. Only authorized calls contact the private worker. No sender transaction spans the fetch. The gateway then locks the external checkpoint and begins an immediate sender write transaction. It revalidates the session, object access, current grant and published policy, including versions, IDs and scope. A change or failure discards the projection. The audit decision and its redacted metadata commit before the external checkpoint. Only after both commits can the gateway return a successful response.

The sender transaction is the authorization ordering point relative to revocation. A revocation committed before that point denies release. An already committed decision can have bytes in flight when a later withdrawal commits. Audit events describe authorization decisions and cannot establish delivery.

## P5 integrity and failure boundaries

Each organization's chain begins with a 64-zero previous hash. SHA-256 covers sorted compact JSON of the entry excluding its current hash. The verified sequence, previous hashes and final digest must match a separately stored HMAC-authenticated head. Keyed UUIDs map trusted organization, partner, subject, service, policy and grant identifiers. Unknown paths use separate scope-bound HMAC labels. The journal excludes payload values and credentials.

If the sender transaction fails, the pending head update rolls back. A checkpoint failure after the sender commit leaves the stores inconsistent. The request fails closed and further verification and release remain blocked. Preserve both stores for independent reconciliation. Never reinitialize a missing head to make verification pass.

This design detects changes relative to the trusted checkpoint. A privileged actor controlling both stores and the signing secret could replace evidence. Restoring both stores together can also hide rollback. The local demo puts the checkpoint in a separate database and assumes a trusted host. Independent protection of that database, its backups and the secret is a deployment responsibility. Production network and filesystem isolation remain unverified.

## Receiver and evidence boundaries

The receiver verifies both HMACs, the exact audience, operation, purpose, schema and validity window before claiming a transfer ID. The shared key permits either holder to sign. A repeated claim within the window denies delivery. A valid envelope still requires a published receiver manifest. A required-field failure rejects the whole message. A projection mismatch can pass only the approved part. Quarantine retains paths, reasons and predefined review notes. The review action keeps fields withheld.

The scanner processes raw data transiently. Unapproved keys use scoped opaque labels. No payload enters the decision journal, receiver database or dashboard export. The gateway delivers approved values to the authenticated partner, while the dashboard renders field names. Only the dedicated exchange key authenticates the canonical payload digest. Keep credentials, keys, payloads and complete envelopes out of diagnostic logs. The synthetic fixture files deliberately contain test inputs.

The local launcher assumes a trusted host and synchronized clock. The private pipes limit network exposure. A local administrator with access to the processes and their files can inspect data. The earlier isolated sender topology covers its own container test only. The integrated demo uses temporary files and a single instance. Reset invalidates sessions and retires old data until orderly shutdown. A crash can leave temporary databases behind. Production retention, deletion, backup and restoration require separate controls and a tested reconciliation process.
