# API contract

## P0 live surface

`GET /api/health` returns HTTP 200 and `{"status":"ok"}` when the process responds. It reports liveness only. All planned transfer and management routes are absent.

## P1 private upstream

The [intended OpenAPI fixture](../demo/openapi/lending.json) describes `GET /loans/{subject_ref}` on the private lending service. Only the demo scanner credential can read its synthetic responses. See [saved cases](../demo/cases/loans.json) for the deliberate deviations. The public application still exposes only health.

## Planned sender contract

The [roadmap](../ROADMAP.md) section 4 lists the planned routes for identity, services, scans, policies, consent, transfers, audit and proof. Keep organization and subject boundaries on every read and write. Use typed errors with a trace ID and stable reason code. Never include raw payloads, exception strings or credentials.

The synthetic staging case uses `GET /gateway/loans/{subject_ref}` with an authenticated partner bound to `loan_processing`. The documented response and permitted projection contain only the two approved fields.

```json
{"name":"Demo Applicant","loan_status":"pending"}
```

The private upstream fixture will intentionally exceed the contract.

```json
{"name":"Demo Applicant","loan_status":"pending","phone":"0000000000","pan":"ABCDE0000X","internal_notes":"Synthetic review"}
```

A marketing request must be denied before fetching upstream data. An authorized request must satisfy subject access, current consent and the published policy. Strip unknown fields. Mask only under an explicit approved rule and valid scope. Deny malformed responses, missing required fields and failed mandatory audit writes. Recheck consent and policy after fetching. A request authorized after revocation commits must be denied.

## Paths and events

Use ordered JSON segments. Strings are literal keys and null denotes an array element. For example, `["accounts",null,"balance"]` represents `accounts[].balance`. The literal key `["accounts[].balance"]` remains distinct. A null value in a payload does not alter its path. Limit paths to 32 segments, keys to 128 characters and each event to 512 field decisions. Reject empty keys and control characters. Validate dynamic keys against approved metadata before persistence.

[Shared schemas](../backend/app/contracts.py) specify the reason codes, field actions, transfer metadata and audit entry. Use opaque UUIDs and registered purpose identifiers. Event fields carry paths and reasons only. The audit record adds chain identity, sequence, timezone-aware time and previous/current hashes. Schema validation alone cannot establish a valid decision, sanitized metadata or chain integrity.
