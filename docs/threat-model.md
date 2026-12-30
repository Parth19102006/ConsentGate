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

P1 limits raw service access to loopback and verifies scanner credentials. Tests cover role substitution, missing and duplicate headers, and direct partner access. The [demo guide](../demo/README.md) describes the trusted-host assumption. The remaining transfer and audit controls are future requirements.

P4 uses distinct provisioned random tokens and short-lived sessions. Only SHA-256 digests of high-entropy tokens are stored. The browser holds the bearer token in memory and uses no cookies or browser storage. Requests resolve roles from the server, and duplicate authorization headers are rejected. Grant and revoke events commit in the same transaction as state changes. SQLite serializes writes before version checks. The partner check reads fresh state on the next request. This local control plane requires a trusted host. P5 must verify the deployed boundary and the final release check.
