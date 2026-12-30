# API contract

## P0 live surface

`GET /api/health` returns HTTP 200 and `{"status":"ok"}` when the process responds. It reports liveness only.

## P1 private upstream

The [intended OpenAPI fixture](../demo/openapi/lending.json) describes `GET /loans/{subject_ref}` on the private lending service. Only the demo scanner credential can read its synthetic responses. See [saved cases](../demo/cases/loans.json) for the deliberate deviations.

## P2 baseline scanner

The [scanner](../backend/app/scanner/service.py) runs locally against a staging-approved service. The supplied origin must exactly match the stored HTTP loopback address and port. The scanner accepts only the six approved case IDs and their exact subject references. It issues GET requests without redirects or proxy settings. A case has a three-second deadline and a 64 KiB response limit. It accepts uncompressed JSON with at most 24 levels of nesting, 512 nodes and 128 characters per key.

The [OpenAPI reader](../backend/app/scanner/openapi.py) supports a local JSON document in the 3.0.3 or 3.1.0 subset, the fixed getLoan route and JSON success schema, bounded local component references, object and array schemas, scalar types, nullable values and allOf. Each allOf member applies independently. Unsupported keywords, external references, cycles and unsupported media produce incomplete runs. The reader limits schema expansion to 256 nodes and 16 levels.

OpenAPI 3.0.3 accepts `nullable: true` on a declared type. A standalone `type: null` is unsupported in that dialect, even on an absent optional field. OpenAPI 3.1.0 accepts the null type and a two-type union containing null.

The comparator reports missing required fields, extra paths in closed objects and type mismatches. Absent optional fields and additional fields allowed by an open schema are valid. Arrays use null segments. For each unapproved name, the scanner creates an opaque `[redacted:…]` segment using HMAC-SHA-256 over the normalized parent path and the literal key. This preserves distinct siblings. Repeated array elements with the same path and type count once. The random key stays in memory for the database session and is independent of the scanner credential. The database stores neither that key nor raw unknown names, response values or credentials.

Completed coverage stores expected and observed paths and types, `spec_sha256` for the exact OpenAPI document bytes, and `path_scope` for the key lifetime. The finding key identifies the case, path, discrepancy and types. The row ID also incorporates the run ID.

The [approved JSON fixture](../demo/openapi/lending.json) has different byte identities depending on line endings. Use the same bytes for both runs.

| File representation | SHA-256 |
| --- | --- |
| Git blob with LF | `1b3d611d3143eab2b36f227d795fa75820bd6561fc2054837576a3ac6af57327` |
| Windows checkout with CRLF | `7ce9896bce12ab49fa177699214aaaffede21c3bfff79bfe5ae14992116a5e018` |

For future P6 comparisons, require matching exact contract digests, service, operation, case, fixture revision and applicable scanner settings. A version label alone is insufficient. Compare opaque paths only within the same path scope. A new session rotates the key, so a changed opaque identifier cannot establish closure. Treat unmatched scopes for opaque paths, older runs without this metadata and incomplete runs as inconclusive.

**Results** — Clean means the supported comparison completed without discrepancies. Findings means it completed with discrepancies. Incomplete means the comparison could not finish. Invalid case manifests and unapproved origins fail before any request.

## P3 finding evidence

Completed scans record the classifier revision. Each finding stores classification, category, heuristic confidence band, evidence code, source, explanation and remediation. The existing numeric confidence column remains empty for these rules. Earlier findings retain their original metadata. Missing observations and mixed array samples receive an unknown assessment.

The classifier runs locally on transient values and labels. It emits fixed descriptions without samples. The [evaluation](evaluation.md) documents uncertainty and errors. Classification is advisory and cannot authorize a transfer.

## P4 control plane

`POST /api/auth/login` accepts a JSON token property containing one provisioned credential. It returns the role, organization, access token and lifetime in seconds. Use the access token in a single Authorization Bearer header. Sessions expire after 15 minutes. `GET /api/auth/me` reports the bound profile. `POST /api/auth/logout` invalidates the current session. Errors contain a code and trace ID. Credentials come from offline provisioning, and the role and organization are resolved from stored identities.

| Role | Operation |
| --- | --- |
| Subject | `GET /api/subject/notices` lists eligible partners, fields, purpose and notice version. |
| Subject | `GET /api/subject/consents` lists own grants and current status. |
| Subject | `POST /api/subject/consents` grants the selected fields. |
| Subject | `POST /api/subject/consents/{id}/revoke` records withdrawal once and returns the revoked grant. |
| Admin | `POST /api/policies/validate` checks a draft without persisting it. |
| Admin | `POST /api/policies` creates the next draft version. `GET /api/policies` lists the organization's policies. |
| Admin | `POST /api/policies/{id}/publish` takes `{"expected_version":1}` for the seeded draft `loan-v1`. Only the latest draft may publish. The previous publication becomes retired. |
| Admin | `GET /api/policies/{id}/versions` returns the history of this scope. |
| Partner | `POST /api/partners/decision` checks authorization and returns decisions for requested paths. It does not fetch a loan. |

Grant requests use the authenticated subject binding. Supply the following JSON with an expiry in the next 30 days. Active grants must be revoked or expire before a new version can be issued.

```json
{"partner_id":"partner-01","purpose":"loan_processing","notice_version":"1","scope":[["name"],["loan_status"]],"expires_at":"2030-01-01T12:00:00Z"}
```

Example policy draft for the permitted loan operation. The fixed consent vocabulary contains name and loan status. Phone, PAN and internal notes can only be explicitly stripped. Unlisted paths default to strip. Duplicate paths, wildcard paths and required fields without an allow or mask rule fail validation.

```json
{
  "service_id":"lending","partner_id":"partner-01","operation_id":"getLoan",
  "method":"GET","route":"/loans/{subject_ref}","purpose":"loan_processing",
  "fields":[{"path":["name"],"action":"allow"},{"path":["loan_status"],"action":"mask"}],
  "required":[["name"]],"default_action":"strip"
}
```

The partner decision check uses only the credential-bound partner and an explicit server-side subject access record. The optional consent_version and policy_version must match current state if supplied. The seeded draft requires both named fields. Example request for the synthetic subject after publication and grant.

```json
{
  "service_id":"lending","subject_ref":"subject-02","operation_id":"getLoan",
  "method":"GET","route":"/loans/{subject_ref}","purpose":"loan_processing",
  "paths":[["name"],["loan_status"],["phone"]]
}
```

The published seeded policy yields allow, allow and strip. Changing purpose to marketing returns PURPOSE_NOT_PERMITTED. After revocation the same request returns CONSENT_REVOKED with no field decisions. A mask action is a decision instruction for the future gateway. The control plane has no transfer route.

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
