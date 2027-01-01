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

The published seeded policy yields allow, allow and strip. Changing purpose to marketing returns PURPOSE_NOT_PERMITTED. After revocation the same request returns CONSENT_REVOKED with no field decisions.

## P5 sender gateway and audit

The [gateway entry point](../demo/gateway.py) adds `GET /gateway/loans/{subject_ref}` for an authenticated partner. The only accepted query parameter is a single optional purpose. Its default is loan_processing. The server resolves the partner and authorized subject from trusted records. It rejects arbitrary route and origin inputs. The upstream client uses its own credential and sends no incoming cookies, identity headers or bearer tokens.

The gateway accepts only a successful uncompressed JSON object with UTF-8 text. The private transport enforces a three-second deadline and 64 KiB limit. The parser applies the P2 depth, node and key limits and rejects duplicate keys. The projection checks required paths and scalar shape, strips all unknown fields and masks explicit approved fields with a fixed replacement. A successful response includes an X-Transfer-ID header. Errors contain a reason code and trace ID, with 403 for authorization denial, 502 for upstream failure and 503 for unavailable audit evidence.

The gateway rechecks identity, binding, service, grant and policy state after fetching. It commits the decision and audit record under the same SQLite writer lock as consent changes. The partner receives the body only after the independent checkpoint commits. See the [threat model](threat-model.md) for the ordering and partial-failure behavior.

For a required nested path, every ancestor and leaf must exist with the expected shape in every relevant array element. An empty array fails when it would omit a required leaf. Missing optional branches and empty optional arrays may be omitted. Projection preserves positions in populated arrays. Exact literal paths drive policy matching. Only the audit metadata uses redacted path segments.

| Admin route | Result |
| --- | --- |
| `GET /api/transfers` | Redacted transfer events |
| `GET /api/audit/events` | Full redacted chain entries including context and hashes |
| `GET /api/audit/verify` | Verified organization, chain, sequence and current hash |

Poll either event route with `after` set to the last sequence consumed and `limit` from 1 to 100 (default 25). Optional filters are outcome, reason and opaque partner_id. The response includes items and next_after when a further page exists. The demo verifies the entire organization chain before reading a page.

The synthetic staging case uses a partner bound to `loan_processing`. The documented response and permitted projection contain only the two approved fields.

```json
{"name":"Demo Applicant","loan_status":"pending"}
```

The private upstream fixture intentionally exceeds the contract.

```json
{"name":"Demo Applicant","loan_status":"pending","phone":"0000000000","pan":"ABCDE0000X","internal_notes":"Synthetic review"}
```

A marketing request must be denied before fetching upstream data. An authorized request must satisfy subject access, current consent and the published policy. Strip unknown fields. Mask only under an explicit approved rule and valid scope. Deny malformed responses, missing required fields and failed mandatory audit writes. Recheck consent and policy after fetching. A request authorized after revocation commits must be denied.

## P6 proof comparison

The [operator runner](../demo/proof.py) uses the existing scanner, partner, consent and policy controls. The [comparison](../backend/app/proof.py) binds each finding key to its baseline run, operation, route, case, partner, subject, purpose, contract revision and exact document digest, fixture revision and digest, classifier revision and reviewed policy version. The private worker checks the pinned synthetic fixture bytes before opening the records. The gateway and both scans share a private path-label scope for this proof only.

The worker computes SHA-256 from the same synthetic dataset bytes it parses. The private transport verifies this fingerprint against the configured pin. The baseline records the verified worker fingerprint in `fixture_sha256`. The gateway records its own verified fingerprint in the transfer context. The protected observation reads `protected_fixture_sha256` from that entry. Missing or unequal fingerprints make the proof inconclusive. Older entries omit the optional field and retain their original canonical bytes.

The protected observation needs HTTP 200, bounded JSON, a matching transfer ID at the verified audit head and the matching grant and published policy. The head must advance by exactly one entry during the replay. A concurrent transfer can make the observation inconclusive. The proof links the audit sequence and hash and records the consent and policy state at release.

Resolved paths disappeared. Persistent paths remain visible even when the observed type changes. New discrepancies are listed separately. Clean closure requires a baseline with findings, no residual or new discrepancies and an audited strip for each removed path. Missing required fields, invalid shapes, failures, mismatched cases or contracts, absent evidence and incomparable opaque scopes prevent closure. The report covers only the matched authorized case.

## Paths and events

Use ordered JSON segments. Strings are literal keys and null denotes an array element. For example, `["accounts",null,"balance"]` represents `accounts[].balance`. The literal key `["accounts[].balance"]` remains distinct. A null value in a payload does not alter its path. Limit paths to 32 segments, keys to 128 characters and each event to 512 field decisions. Reject empty keys and control characters. Validate dynamic keys against approved metadata before persistence.

[Shared schemas](../backend/app/contracts.py) specify the reason codes, field actions, transfer metadata and audit entry. Use opaque UUIDs and registered purpose identifiers. Event fields carry paths and reasons only. The audit record adds chain identity, sequence, timezone-aware time and previous/current hashes. Schema validation alone cannot establish a valid decision, sanitized metadata or chain integrity.

## Local demo examples

Use the printed loopback address from `python -m demo`. The [measurement runner](../demo/measure.py) shows complete authenticated calls with ephemeral credentials. The examples below show the bodies and role boundaries. Send a single bearer session header from the matching sign-in. The sender and receiver use separate login endpoints.

| Role | Request | Body or expected outcome |
| --- | --- | --- |
| Admin | `POST /api/demo/actions` | `{"action":"baseline","case":"leaky"}` |
| Admin | `POST /api/policies/loan-v1/publish` | `{"expected_version":1}` |
| Subject | `GET /api/subject/notices` | Notice version 1 and two available fields |
| Subject | `POST /api/subject/consents` | Use the grant body below with an expiry one hour ahead |
| Admin | `POST /api/demo/actions` | `{"action":"transfer"}` initiates a partner call. Read `GET /api/demo/state` for field names. |
| Admin | `POST /api/demo/actions` | `{"action":"marketing"}` returns a denial in the state snapshot |
| Admin | `POST /api/demo/actions` | `{"action":"rescan"}` generates a matched proof for the approved case |
| Receiver | `POST /api/receiver/manifests/validate` | `{"fields":[{"path":["name"],"type":"string","required":true}]}` |
| Receiver | `POST /api/receiver/manifests` | Wrap the validated manifest in `{"manifest":…,"expected_version":0}` for the first draft |
| Receiver | `POST /api/receiver/manifests/publish` | `{"expected_version":1}` |
| Admin | `POST /api/demo/actions` | `{"action":"deliver"}` requests a fresh authorized handoff |
| Receiver | `GET /api/receiver/events` | Verified receiver entries with independent event IDs |
| Receiver | `POST /api/receiver/quarantine/review` | Supply the original `event_id` and `"note":"Outside approved scope"` |
| Subject | `POST /api/subject/consents/{id}/revoke` | Empty JSON object. The next transfer returns `CONSENT_REVOKED`. |

```json
{
  "partner_id": "partner-01",
  "purpose": "loan_processing",
  "notice_version": "1",
  "scope": [["name"], ["loan_status"]],
  "expires_at": "<future UTC timestamp within 30 days>"
}
```

The admin reads `GET /api/audit/verify`. The receiver reads `GET /api/receiver/audit/verify`. The two chains have distinct checkpoints. A successful demo action means the orchestrator finished the attempt. Check the sender status and receiver outcome in the returned state before interpreting the result.
