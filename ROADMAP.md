# ConsentGate — Master Implementation Roadmap

**Team Free Fall | Project planning baseline | 26 December 2026**

> Find the leak. Enforce the consent. Prove it is closed.

This document is the engineering plan for ConsentGate, not a claim that its milestones have already been implemented. Each phase has a completion gate; do not move on simply because a screen looks finished.

## 1. Product definition

ConsentGate is a consent-aware, field-level API data exposure guard for organizations transferring personal data. It connects four capabilities in a closed loop:

1. **Discover:** compare an authorized API's documented response contract with actual staged responses.
2. **Classify:** identify likely personal-data fields, with category, confidence and evidence.
3. **Enforce:** check the authenticated partner, data subject, purpose, current consent and an approved field policy on each transfer; allow the permitted projection, strip or explicitly mask disallowed fields, or deny the request.
4. **Prove:** repeat the same test cases through the gateway and produce verifiable, redacted evidence of the change.

The receiver guard adds an independent check: it compares incoming data with its approved purpose manifest, accepts a safe projection or quarantines/rejects the unexpected portion, and writes its own audit evidence.

**Primary product:** sender-side discovery, policy, enforcement, withdrawal and proof.  
**Secondary product:** receiver-side validation and quarantine, sharing the same underlying classifier and decision primitives.  
**Demo domain:** fictional lending service and an authorized loan-processing partner.

### Scope contract

| Must ship (P0–P7) | Stretch (P8, only after sender is stable) | Post-hackathon |
|---|---|---|
| One authorized staging API; OpenAPI ingestion; bounded GET test scenarios | Optional AI classification explanations, remediation suggestions | Additional service types, push/webhook integration |
| Nested JSON field discovery; deterministic Indian PII classification | Additional rule coverage, polished downloadable report | Broader OpenAPI coverage, CI/contract drift checks |
| Per-partner/subject/purpose consent registry; live grant/revoke; field policies | Receiver guard, separate manifest and independent audit (prioritize this ahead of AI polish when time allows) | Distributed deployment, multi-tenant IAM, secret rotation infrastructure |
| Sender reverse proxy; fail-closed response filtering; redacted tamper-evident audit; matching re-scan evidence | Signed transfer envelope and linked receiver proof | Strong external attestations, OPA integration, certified consent-manager integration |
| Presentable sender dashboard and interactive consent/demo workflow; repeatable tests | Receiver dashboard in the same frontend codebase | Production rollout following security and legal review |

Receiver and signed transfer flow are part of the full target product; they are the first feature tier to defer if the sender loop is not stable at the halfway checkpoint. The phase numbering below reflects dependency order, not a promise of complete production readiness.

### Explicit boundaries

- The MVP handles JSON response transfers over a controlled pull flow. No arbitrary internet scanning, exploit discovery, packet sniffing, production traffic interception, or unrestricted upstream URLs.
- The scanner observes only endpoints and cases it is authorized and configured to exercise. It can identify extra endpoints only when compared with an authorized route inventory; it cannot promise discovery of every shadow API.
- Policies establish what the system may send or receive for a declared purpose. A declared purpose is not evidence of what a recipient does downstream.
- DPDP-oriented controls and evidence help with privacy assessment; they are not a legal opinion, compliance certification or complete implementation of the DPDP Act and Rules. Regulatory mappings, effective dates and retention obligations require separate verification against authoritative sources before publication.
- AI is optional, advisory and outside the request decision path. No real personal data may be given to an external model. No custom model training, blockchain, anomaly detection or generic enterprise compliance suite for the MVP.
- Use only synthetic persons, payloads, notices and credentials in demos.

## 2. Starting point and predecessor audit

### Current status

- Local `ConsentGate` repository: initial commit on `main`, containing only a short README; no application is present.
- The supplied pitch deck states **consent and purpose enforcement prototype built/partly built**. Its implementation is not present in this checkout, so treat that claim as prior progress to locate and independently test, not as a completed integration.
- Predecessor: [AnayGawande09/dpdpa](https://github.com/AnayGawande09/dpdpa), default branch `main`, tree inspected at `6a44945a8762d03af06956fab08be2d85adaf155`.
- The predecessor is explicitly a **batch dataset compliance analyzer** (see `SCOPE.md`), not a live API gateway or a per-user consent service. Its code and tests were inspected statically; no runtime success is claimed.

### Reuse decisions

| Predecessor file/module | Useful asset | ConsentGate decision |
|---|---|---|
| `app/pipeline/detection.py` | Email, phone, PAN, Aadhaar-like, IP regexes; name heuristics; masking; cached spaCy NER | Adapt detection primitives and tests to JSON field paths/scalar samples. Remove Pandas from runtime; fix substring false positives, matching sample selection, normalization and confidence semantics. Add checksum/validity checks where meaningful. |
| `app/pipeline/classification.py` | Detector-to-category mapping, keyword fallback, typed result | Reuse taxonomy concepts and extend with free-text/unknown, context and evidence; use specific tokens/aliases instead of naive substring matching. |
| `app/pipeline/rules_engine.py`, `app/rules/rules.json` | Structured rules, evidence fields and outcomes | Reuse rule schema ideas for assessment and explanation only. Build new explicit per-field allowlist engine. Category-level minimization and batch consent flags must never authorize a transfer. |
| `app/models/processing_context.py` | Purpose/context fields | Reference only: dataset-wide consent status is not a revocable consent grant owned by a specific subject for a partner/purpose. Replace with new relational consent entities. |
| `app/pipeline/gap_detector.py` | Deterministic explanations and remediation with rule IDs | Adapt templates to endpoint/field decisions and reason codes. |
| `app/db.py`, ORM models, Alembic migrations | Async SQLAlchemy/SQLite and test setup | Reuse infrastructure pattern; create clean ConsentGate migrations, not the entire dataset schema. |
| `app/security.py`, `app/routers/auth.py` | JWT and password hashing helpers | Adapt after dependency/security review. Existing auth is labeled demo-grade. Separate dashboard users, subject sessions, partner credentials and privileged scanner credentials. Do not reuse seeded/default passwords. |
| `app/audit.py`, `app/models/audit_log.py` | Ordinary audit event recording | Reuse event-writing concept, but implement new canonical hash chain and checkpoints. Existing log is not a hash chain. |
| `app/pipeline/report_generator.py`, reports routes | ReportLab report generation and evidence layout patterns | Optional adaptation for before/after proof and audit export, with strict redaction. |
| `frontend/` | Existing HTML/CSS/JS dashboard and Chart.js presentation | Reference workflows and visual hierarchy; build the new React/TS dashboard rather than importing an incompatible batch dashboard. |
| `tests/test_detection.py`, `test_classification.py`, `test_auth.py`, `test_audit_log.py`, `test_data_minimization.py` | Regression cases and testing patterns | Port useful cases to field-path JSON and add mandatory transfer security cases. |
| `app/routers/ingestion.py`, datasets, risk engine | File upload pipeline and batch score | Exclude from core MVP. Optional comparative assessment later; avoid claiming a numeric risk score is a compliance score. |

No license file appeared in the inspected tree. Confirm team authorization and applicable licensing **before copying code**. If authorized, record source paths and pinned revision in `THIRD_PARTY.md`, preserve attribution and license notices, then migrate selectively. Otherwise implement equivalent behavior independently. Do not fork or merge the entire predecessor into ConsentGate.

### Phase 0 source recovery checklist

1. Locate the claimed prototype in team chats, branches or another repository.
2. Run its tests/reproduce purpose denial and consent grant/revocation.
3. Compare its actual contract with the one proposed below; migrate only components that pass review.
4. Record an import/rewrite/skip decision for each file and new tests.

## 3. Proposed architecture

```mermaid
flowchart LR
  U[Subject consent portal] --> C[(Versioned consent registry)]
  A[Sender admin dashboard] --> M[Control plane]
  M --> P[(Approved field policies)]
  M --> S[Authorized staging scanner]
  S -. baseline .-> R[Raw lending API]
  B[Partner app] --> Q[Receiver guard]
  Q --> G[Sender gateway]
  G --> C
  G --> P
  G --> R
  G --> F[Field projection and masking]
  R --> F
  F --> Q
  Q --> B
  Q --> X[Quarantine metadata]
  S -. protected re-scan .-> G
  F --> L[(Sender audit chain)]
  Q --> J[(Receiver audit chain)]
  L --> A
  J --> D[Receiver dashboard]
```

**Sender trust boundary:** raw lending API is private and accessible only to the gateway and an authorized staging scanner. Dashboard control routes are distinct from public transfer routes. Do not expose the raw API via a deployable public port.

**Receiver trust boundary:** the guard runs before the partner app or its storage. A missing, invalid, expired or replayed envelope never gets waved through because the sender said it was safe.

### Stack

| Layer | Choice |
|---|---|
| Backend and mock services | Python + FastAPI, Pydantic, httpx with bounded timeouts/size limits |
| Storage | SQLite + SQLAlchemy + Alembic; separate sender/receiver database files for demo |
| Scanner | OpenAPI JSON/YAML parser, safe schema resolver, explicit authorized test cases |
| Classifier | Python rule/pattern/alias engine; optional local spaCy on scanner path after benchmark |
| Enforcement | Pure deterministic functions and versioned JSON field policies validated with Pydantic |
| AI | Provider abstraction; optional hackathon-approved model, sanitized field names only, structured validated output; template fallback |
| Integrity | Canonical serialization, SHA-256 hash chain, HMAC-SHA-256 envelopes; distinct secrets and checkpoint mechanism |
| Frontend | React + Vite + TypeScript + Tailwind CSS + lightweight chart library |
| Quality | pytest, httpx ASGI tests, Vitest, Playwright browser smoke tests, lint/typecheck |
| Packaging | Docker Compose or equivalent local multi-service scripts; pinned dependencies, CI |

Use a modular monolith for sender control plane/gateway with separate processes for raw lending service and receiver guard. Avoid unnecessary microservices, Redis, message queues and ML infrastructure in the hackathon MVP.

### Proposed repository layout

```text
ConsentGate/
  backend/
    app/
      main.py
      config.py
      db.py
      core/
        field_paths.py
        classification.py
        masking.py
        policies.py
        consent.py
        decisions.py
        audit.py
        envelope.py
      scanner/
        openapi.py
        cases.py
        comparator.py
        service.py
      gateway/
        proxy.py
        service.py
      receiver/
        guard.py
        manifest.py
        quarantine.py
      models/
      schemas/
      routers/
      ai/
      reports/
    alembic/
    tests/
    requirements.txt
  demo/
    lending_api/
    partner_app/
    openapi/
    policies/
    fixtures/
    cases/
    scripts/
  frontend/
    src/
      app/
      pages/
        sender/
        receiver/
        consent/
        demo/
      components/
      features/
      api/
      types/
    tests/
  docs/
    architecture.md
    threat-model.md
    api-contract.md
    demo-script.md
    evaluation.md
  .github/workflows/
  .env.example
  docker-compose.yml
  README.md
  ROADMAP.md
  THIRD_PARTY.md
```

Create modules gradually as the phases require; do not scaffold dozens of empty files.

## 4. Contracts before implementation

### Core storage model

| Record | Minimum required data |
|---|---|
| API service | service ID, organization ID, configured upstream origin, approved staging flag, spec revision |
| Endpoint/policy | operation ID, HTTP method and route template, partner/purpose scope, allowed paths with actions, required fields, policy version/status |
| Test case | endpoint, subject reference, partner identity, purpose, path/query parameters, expected status and response schema, fixture revision |
| Subject | opaque internal reference; subject portal identity binding |
| Partner | authenticated partner ID, linked organization, permitted API operations/purposes, credential reference |
| Consent grant | opaque grant ID, subject, partner, purpose, explicitly consented field paths or approved scope, notice version, grant/expiry/revoke timestamps, version |
| Scan run / finding | run and case IDs, raw/protected stage, observed schema paths/types, expected paths, discrepancy/PII category/confidence, redacted evidence, classifier revision, status |
| Transfer event | opaque transfer/request IDs, authenticated partner, purpose, outcome, field paths/actions/reason codes, consent/policy versions, latency; no token or raw response |
| Receiver manifest | receiver identity, allowed sender/endpoint/purpose, accepted field paths/types, required fields, version |
| Quarantine event | transfer ID, rejected paths/reasons and state; no original unexpected values in MVP |
| Audit entry | organization/chain ID, sequence, time, event ID, redacted metadata, previous hash and current hash |
| Proof run | paired baseline/protected run IDs, matched scenarios, comparable path findings, regression state, policy version, timestamp |

Treat subject references and field names as potentially sensitive metadata. Restrict access, pseudonymize identifiers, sanitize dynamic keys, and do not persist field names that contain raw personal values. Use path count/depth and field-name length limits.

### Field path representation

Use a single canonical representation throughout scanner, policy, classifier and UI, for example `customer.address.city` or `accounts[].balance`. Internally use structured path segments, or escaped JSON Pointer-like paths, so literal punctuation in keys does not collide with nesting. Support arrays, nulls, optional fields and nested objects; never flatten away parent context or silently allow an unknown child through an allowed parent.

### Illustrative policy

```json
{
  "policy_id": "loan-v1",
  "version": 1,
  "operation_id": "getLoan",
  "partner_id": "partner-01",
  "purpose": "loan_processing",
  "fields": {
    "name": {"action": "allow"},
    "loan_status": {"action": "allow"}
  },
  "default_action": "strip"
}
```

The MVP policy allowlist applies even to seemingly non-personal undocumented fields. A full-value allow action also requires valid consent scope. A mask action must be explicitly approved for that field and purpose; masking is not a substitute for consent and falls back to stripping if safety cannot be established. Necessary protocol/structural fields may be separately modeled with an explicit safe rule.

### Runtime decision algorithm

1. Authenticate partner, authorize route and bind its permitted purpose. Do not trust caller-supplied identity headers or an arbitrary purpose string.
2. Resolve subject from a trusted application context and authorize access to that subject/object. Validate active, unexpired grant and applicable policy; otherwise deny without calling the upstream API.
3. Fetch only from the configured upstream. Set limits for body size, JSON depth, time and content type. Do not follow redirects into other hosts.
4. Parse and validate the response; project the intersection of approved policy paths and consented scope. Unknown paths are stripped, never implicitly approved by the classifier. Refuse on malformed/unsupported data, unusable policy, required-field violations, or dependency failure.
5. Re-check consent/policy version at the final release point, after upstream fetch; serialize decision/audit commit against revocation for the demo. Requests authorized after revocation commits are denied. Document the unavoidable race for data already released or in flight.
6. Write audit evidence; if the mandatory decision record cannot be persisted, fail closed. Return only the safe projection and a signed envelope if enabled.

Define stable reason codes: `ALLOW`, `CONSENT_MISSING`, `CONSENT_REVOKED`, `CONSENT_EXPIRED`, `PURPOSE_NOT_PERMITTED`, `SUBJECT_NOT_AUTHORIZED`, `FIELD_NOT_ALLOWED`, `FIELD_MASKED`, `POLICY_UNAVAILABLE`, `INVALID_UPSTREAM_RESPONSE`, `AUDIT_UNAVAILABLE`, `ENVELOPE_INVALID`, `REPLAY_DETECTED`, `RECEIVER_MANIFEST_MISMATCH`. Use display-friendly explanations outside security-critical functions.

### API surface (planned, subject to contract review)

| Area | Endpoints |
|---|---|
| Health / identity | `GET /api/health`, `POST /api/auth/login`, `GET /api/auth/me` |
| Services/contracts | `GET/POST /api/services`, `POST /api/services/{id}/spec`, `GET /api/services/{id}/operations` |
| Scans | `POST /api/scans`, `GET /api/scans/{id}`, `GET /api/scans/{id}/findings` |
| Policies | `GET/POST /api/policies`, `POST /api/policies/{id}/publish`, `GET /api/policies/{id}/versions` |
| Consent portal | `GET /api/subject/consents`, `POST /api/subject/consents`, `POST /api/subject/consents/{id}/revoke` |
| Transfer | fixed allowlisted `GET /gateway/loans/{subject_ref}` (partner-authenticated) |
| Observability | `GET /api/transfers`, `GET /api/audit/events`, `GET /api/audit/verify` |
| Proof | `POST /api/proofs`, `GET /api/proofs/{id}`, `GET /api/proofs/{id}/export` |
| Receiver | `GET/POST /api/receiver/manifests`, `GET /api/receiver/events`, `GET /api/receiver/quarantine`, `GET /api/receiver/audit/verify` |
| Demo only | authenticated local-only seed/reset action; disabled outside demo mode |

Each admin read/write has organization-level authorization; subjects see and revoke only their own grants. Responses use typed schemas and stable structured errors with trace IDs. Never surface a raw upstream URL, raw JSON body, exception, secret, or sensitive value in error messages.

## 5. Implementation phases

### P0 — Project setup, prototype recovery and contracts

**Goal:** establish a clean, reproducible baseline.

- [ ] Audit permission/licensing of predecessor and recover the prior consent prototype.
- [ ] Document fixed MVP scope, threat model, API contract, payload examples and phase gates.
- [ ] Create backend, frontend, demo and test scaffolds, environment templates and dependency locks.
- [ ] Add local start commands, clean database migrations, lint/typecheck and CI smoke workflow.
- [ ] Define canonical field paths, decision reasons, event schemas and role boundaries.

**Exit:** new developer can run health checks and test suite from a fresh checkout; no secrets committed; predecessor reuse decisions recorded.

### P1 — Controlled demo ecosystem and data foundation

**Goal:** have an API that reliably reproduces the problem.

- [ ] Build fictional FastAPI lending service returning documented `name` and `loan_status`, with planted `phone`, `pan`, `internal_notes` leaks. Add nested/array case, clean case and malformed/error-response case.
- [ ] Keep the intended spec as a separate fixture; deliberately document fewer fields than the seeded raw implementation returns.
- [ ] Add test partner identities (loan-processing allowed, marketing requested/denied), a subject session, synthetic seed records and a repeatable test runner.
- [ ] Build database models for API services, partners, consent records, policies, scan runs and findings.
- [ ] Set private demo networking immediately; separate scanner credentials, partner credentials and admin credentials.

**Exit:** known staged responses can be reproduced from saved cases, without any real personal data; clean and leaky cases are distinguishable and partner cannot bypass the future gateway in the deployment topology.

### P2 — OpenAPI discovery and deterministic scanner

**Goal:** compare what was promised with what was observed.

- [ ] Ingest local OpenAPI spec, parse paths/methods, response schemas/media types and status codes; resolve bounded internal references and handle supported composition/array patterns explicitly.
- [ ] Generate or configure bounded safe GET cases; require explicit fixture parameters for operations. Do not execute write/destructive methods or accept arbitrary scan targets.
- [ ] Collect responses in transient memory with host allowlist, timeout, redirect restriction, size/depth limits and safe parsing.
- [ ] Normalize actual and expected field paths; compare field presence, required fields, type mismatches and undocumented fields; respect optional fields and explicitly open schemas. Mark unsupported schema constructs or incomplete coverage rather than reporting clean by default.
- [ ] Persist only redacted run metadata, coverage and findings; create deterministic finding IDs and baseline fixtures.
- [ ] Optional: compare an authorized inventory of declared routes against OpenAPI to flag potentially undocumented endpoints; never brute-force routes.

**Exit:** baseline scanner detects all planted extra paths in supported fixtures, does not flag missing optional fields, identifies schema mismatch and handles timeout/malformed/unsupported cases as incomplete.

### P3 — PII classification and evidence

**Goal:** give each finding a meaningful privacy assessment.

- [ ] Adapt/reimplement approved predecessor pattern and mapping helpers as pure, JSON-native functions.
- [ ] Detect name, email, phone, PAN-like, Aadhaar-like (validate checksum where supported), IP, address, DOB and likely financial/account identifiers using labels, aliases and local pattern/context evidence.
- [ ] Distinguish `personal`, `likely_personal`, `non_personal` and `unknown`; never equate lack of a pattern with safe/non-personal. Record confidence as a heuristic band, not a calibrated probability.
- [ ] Handle ambiguous aliases such as `cust_mob`, false-positive names such as `company_name`, identifiers, arrays, embedded notes and key collisions. Mixed/unknown free text gets conservative classification.
- [ ] Produce sanitized evidence (type/pattern signal and redacted preview where safe), source, explanation and remediation templates. Default to no sample value for UI/report; do not leak through logs or debug exceptions.
- [ ] Build 50–100 labeled synthetic field examples with positive, negative and ambiguous cases; hold out part of the set for evaluation.

**Exit:** classification metrics available on held-out fixtures, false positives/negatives documented and uncertain fields clearly labeled; policy enforcement remains independent of AI/classification.

### P4 — Consent registry and policy control plane

**Goal:** establish authoritative, versioned authorization.

- [ ] Create subject-bound grants tied to partner, one explicit purpose, approved scope/fields, notice version, time and expiry.
- [ ] Implement authenticated grant/list/revoke routes and a subject portal. Record grant and revoke events.
- [ ] Build policy create/validate/draft/publish/view-history flow; deny-by-default, explicit field actions and partner/route/purpose scopes.
- [ ] Implement pure decision functions and reason codes, with version checks and tests for unauthorized partner, subject, purpose, missing/inactive/expired/revoked grants, unknown paths and malformed policy.
- [ ] Add role authorization, hashed or appropriately stored credentials, secret configuration and separate demo credentials; no permissive anonymous admin writes.

**Exit:** testable decision matrix proves that grants are not global, that marketing cannot use a loan-processing grant, and that revocation takes effect for the next authorized request.

### P5 — Sender gateway and auditable enforcement

**Goal:** stop excess data before it leaves the sender.

- [ ] Implement fixed allowlisted reverse proxy with httpx, bounded requests/responses and authorization prior to upstream.
- [ ] Implement recursive safe projection/masking of nested JSON, preserve supported shape and fail closed on invalid/unsupported input and required-field problems.
- [ ] Ensure no bypass via arbitrary URL/route, headers, cookies, redirects, unfiltered upstream error bodies, alternate media types or raw API public access.
- [ ] Commit deterministic transfer decision metadata and apply the final consent/policy freshness check under a documented approach.
- [ ] Implement audit chain: stable canonical metadata, monotonic sequence and previous hash, serialized append, independent verification, redacted exports. Add protected checkpoint outside the editable chain; explain that a hash chain alone is tamper-evident, not tamper-proof.
- [ ] Expose live transfer event feed via bounded polling first, with filtering and pagination.

**Exit (critical halfway gate):** an end-to-end allowed loan call returns only approved fields; wrong purpose, wrong subject, absent/revoked consent and failure mode calls are denied; direct raw service access is not available to the partner; audit checks pass.

If this is not stable by the halfway point, stop receiver and optional AI work until sender enforcement and proof are stable.

### P6 — Proof and remediation loop

**Goal:** establish evidence that the same observed leaks are closed.

- [ ] Link each baseline finding to endpoint, contract, exact test case and policy version.
- [ ] Show operator an approved action or remediation suggestion; publishing policy requires explicit authorized review.
- [ ] Re-run matching cases against the protected gateway using valid consent and the same fixture revision. Test revoked/incorrect purpose separately.
- [ ] Compare baseline vs protected results per scenario: resolved, persists, new, inconclusive. A denied request, missing required field, timeout or mismatched case is not a clean successful re-scan.
- [ ] Generate redacted proof summary with contract version, matched test cases, removed paths, remaining discrepancies, consent/policy state and audit verification. Include limitations.

**Exit:** baseline leak detected and matching authorized protected request verified clean for its declared scope; repeat run produces consistent result; failed/incomplete scans never falsely display a clean state.

### P7 — Presentable sender dashboard and complete sender demo

**Goal:** deliver a working product rather than a collection of backend routes.

- [ ] Build shared shell, route hierarchy, API client and typed data components.
- [ ] Implement Overview, API Registry & Scans, Findings, Policies, Consent Registry, Live Transfers, Proof & Audit pages, plus user consent portal and demo flow.
- [ ] Use actual backend data, clear empty/loading/error/stale states, pagination, filters and redacted field diff.
- [ ] Build "run baseline", "review policy", "try transfer", "revoke consent" and "re-scan" actions connected to real APIs; no static counters pretending to be measured.
- [ ] Add responsive layout, accessible semantics, keyboard/focus support, readable chart labels and consistent typography/components.
- [ ] Run browser end-to-end sender flow and record screenshots.

**Exit:** someone unfamiliar with the project can demonstrate the complete sender loop using only the UI; no Swagger or terminal needed during the pitch.

### P8 — Receiver guard, linked transfer evidence and optional AI

**Goal:** extend the proven sender system into a two-sided workflow without delaying its delivery.

- [ ] Implement transfer envelope: unique transfer ID, sender/receiver IDs, operation, purpose, policy revision, issued/expiry times, key ID, authenticated projection/schema metadata and digest/authenticator over canonical filtered payload; no subject identity, raw personal values or raw token in the envelope.
- [ ] Use HMAC with a dedicated shared key for the demo; constant-time verification, receiver binding, strict expiry and bounded replay store. Do not claim non-repudiation (both holders of a shared secret can sign).
- [ ] Build independent receiver manifest with allowed fields/types/required fields per sender/endpoint/purpose. Reuse path and classifier components; do not reuse sender authorization as receiver authority.
- [ ] Accept projection when expected, strip/quarantine unexpected paths as metadata, reject missing required data or untrusted envelopes. Never persist raw quarantined values in the MVP; quarantine means the unexpected portion is withheld from downstream storage.
- [ ] Show manifest, incoming feed, quarantine review and independent audit chain; correlate two logs by opaque transfer ID and outcome, not by copying sender logs.
- [ ] Demonstrate a valid sender envelope but a receiver manifest rejecting one extra/undesired field (policy disagreement), plus an invalid-envelope test. If inbound third-party mode is added, label its evidence as independently observed, not sender-authenticated.
- [ ] Optional AI: use sanitized field labels/metadata only; ask model for candidate category, rationale and remediation with bounded structured output. Validate output, mark AI suggestions, disallow action synthesis and fail back to deterministic templates. Never call the model on runtime authorization; env-configured feature flag.

**Exit:** legitimate transfer accepted, receiver mismatch quarantined with no raw extra payload stored, invalid/replayed envelope rejected, both independent chains verify, sender works with AI disabled or down.

### P9 — Evaluation, security, deployment and final demonstration

**Goal:** evidence-backed, reproducible delivery.

- [ ] Full unit, API integration, permission, security-regression, and browser smoke tests. See Section 8 for required matrix.
- [ ] Measure discovery accuracy, classifier performance, allowed/blocked/stripped cases, revocation behavior, audit verification, gateway incremental p50/p95 latency and throughput under declared fixture load.
- [ ] Verify no personal values in app logs, findings, screenshots, exports, exceptions, audit, AI input or public artifacts. Verify credentials and source access boundaries.
- [ ] Validate dependency versions and run vulnerability/dependency checks, lint, formatting, types, migration and clean-compose smoke tests.
- [ ] Package one-command local demo plus reset/seed, README, architecture drawing, API examples, limitations, screenshots, evaluation results and backup recording.
- [ ] Rehearse sender-first demo and optional receiver add-on; update actual project-status claims in pitch deck after tests.

**Exit:** clean checkout starts reliably, all mandatory tests pass, measured results and known gaps documented, a working demo and fallback recording exist. No unqualified production/compliance claims.

## 6. Dashboard product design

Build an enterprise-grade privacy/security workbench. Prefer a clean light neutral canvas, deep navy sidebar, restrained blue/teal actions, amber for needs-review and red for denied/high risk. Status uses explicit labels and icons as well as color. Give evidence and actions more space than visual effects.

### Sender workspace

| Screen | Visual and actionable content |
|---|---|
| **Overview** | Real KPIs: monitored operations, open leak findings, denied transfers, withheld fields, active grants, latest proof status. Time-series transfer outcomes, findings by category, latest high-priority events, one obvious next action. Distinguish demo time range and actual covered endpoints. |
| **API Registry & Scans** | Service, spec version, environment and allowed operations; upload/select spec; safe test case list; run baseline/protected scan; progress and coverage; failed-case details. |
| **Findings** | Filterable endpoint/path table, category, confidence, severity, discovered/verified state, reasons and remediation. Drawer with documented vs observed shape and sanitized evidence. Link directly to a policy draft. |
| **Policies** | Partner × purpose × endpoint mapping, version/status, path-level allow/strip/mask table, preview against synthetic test cases, explicit publish action and version history. |
| **Consent Registry** | Subject aliases, partner, purpose, scope, grant version/status/expiry; details and change timeline. Operator cannot silently grant consent on behalf of a subject in the demo. |
| **Live Transfers** | Polling feed with transfer ID, purpose, status, allowed/stripped/masked counts, latency, reason; expandable before/after field-name diff, not raw payload values. |
| **Proof & Audit** | Side-by-side baseline and protected evidence per matched case, unresolved/new/inconclusive findings, coverage, chain verification and redacted export. No misleading universal '100% secure' badge. |

### Receiver workspace

| Screen | Content |
|---|---|
| **Overview** | Accepted/held/rejected transfers, manifest mismatches, verified envelopes, independent local audit state. |
| **Manifest** | Sender, purpose and endpoint rules with expected paths, types and required fields; validate/publish with version history. |
| **Incoming Transfers** | Transfer timeline, envelope validity, purpose, accepted paths, unexpected paths, reason codes and linked sender correlation ID if authorized. |
| **Quarantine** | Metadata-only list of withheld paths, reason/status, review notes and record resolution; no unsafe release or downloadable raw values. |
| **Receiver Audit** | Local chain verification, independent event IDs and sender transfer correlation, filtered redacted export. |

Use the same UI components/codebase but independent organization-scoped routes and permissions. A demo role context switch may use separate pre-authenticated demo identities, never grant real cross-organization access.

### User consent portal

- Show the fictional requested partner, purpose, data scope, notice and duration in understandable language.
- Grant or decline explicitly; list current and historical grants and revoke in one clear action.
- Reflect version and timestamp, show a user-friendly confirmation and demonstrate the next request denial.

### Demo studio (judge-friendly)

Guided scenario controls that call the real services, not a mock animation:

1. Reset synthetic scenario (demo-only).
2. Run baseline; highlight 3 extra paths vs 2 documented fields.
3. Review PII reasons and activate approved loan-processing field policy.
4. Grant consent through the subject portal and perform an authorized loan call.
5. Try marketing call; show denial reason.
6. Try receiver manifest mismatch; show withheld path and correlation (full build).
7. Withdraw consent; show next call denied.
8. Re-grant explicitly for a comparable authorized proof test, or prove before withdrawal. Re-scan, compare and verify logs.

### Overview wireframe

```text
+----------------+-------------------------------------------------------------+
| ConsentGate    | Sender workspace                 Partner scope / Demo       |
|                |-------------------------------------------------------------|
| Overview       | Monitored APIs | Open findings | Denied transfers | Proof  |
| APIs & Scans   |                                                             |
| Findings       | Transfer outcomes (real timeline) | Open findings by type   |
| Policies       |                                                             |
| Consent        | Latest security events            | Latest proof             |
| Live Transfers | transfer / purpose / reason      | Baseline -> protected    |
| Proof & Audit  |                                                             |
|                | [Run baseline scan]  [Review findings]  [View audit]        |
| Receiver view  |                                                             |
+----------------+-------------------------------------------------------------+
```

Build reusable UI components: KPI card, status pill with text, table/filter toolbar, path tree/diff, timeline, detail drawer, policy editor, empty/error states and proof comparison. Prefer case evidence over excessive charts; don't use a risk gauge unless a transparent validated formula is defined.

## 7. Team work and schedule

Four-person team, suggested workstreams (assign names based on availability/skills):

| Lane | Responsibility | Dependencies |
|---|---|---|
| A — Gateway and consent | P0/P1 contracts, P4 registry/policies, P5 runtime enforcement | Shared field path and identity contracts |
| B — Scanner and classifier | P2/P3 discovery, schema comparison, labeled evaluation | Lending fixtures and schema contract |
| C — Evidence and receiver | P5 audit chain, P6 proof, P8 receiver envelope and guard | Stable transfer event/decision interfaces |
| D — Dashboard and integration | Design system and shell immediately, then P7 real views, portal and receiver UI | Typed API contracts; mock fixtures isolated from real production mode |

**Recommended 7-working-day sprint** (planning estimate, not a committed deadline):

| Day | Focus and checkpoint |
|---|---|
| 1 | P0/P1: source recovery, contracts, demo services, DB and UI shell |
| 2 | P2/P3: scanner baseline, detection/classification, labeled fixtures; consent models in parallel |
| 3 | P4/P5: grant/revoke, field policy, gateway projection, first audit append; UI integration |
| 4 | P5/P6: sender end-to-end gate, negative tests, re-scan comparison; dashboards wired |
| 5 | P7: polished sender demo, consent/proof interactions; receiver design and envelope tests only if sender is stable |
| 6 | P8: receiver guard/logs/UI, optional AI only if remaining time |
| 7 | P9: evaluation, security, deployment, documentation, rehearsal and backup |

If the actual hackathon is only 24 hours, use a reduced sprint: hours 0–3 P0/P1, 3–7 scanner/classifier and consent in parallel, 7–12 gateway + audit and sender UI, 12-hour sender gate, 12–17 proof and dashboard, 17–20 receiver only if stable, 20–24 tests, metrics, demo rehearsal and recording. Keep optional AI, report PDF and expanded schema support out if necessary. The predecessor had a 24-hour event; the current event duration is not confirmed.

Git workflow: one integration branch or short-lived feature branches (`feat/scanner`, `feat/consent-gateway`, `feat/proof-receiver`, `feat/dashboard`), pull requests with contract changes reviewed jointly, CI green before merge. Integrate vertical slices daily; do not wait to merge four isolated systems at the end.

## 8. Validation and honest success criteria

### Required tests before showing a green demo

| Area | Verification |
|---|---|
| Scanner | Extra/missing required/optional/type mismatch; nested arrays, internal references, open schemas, malformed spec, timeout, unsupported constructs, unauthorized target/method |
| Classifier | Positive and negative Indian-format cases, misleading labels, names, free text, ambiguous samples, no raw persistence, explanation fallback |
| Consent | Grant binding, expiry, revoke, repeated revoke, wrong partner/subject/purpose/route, denied unauthenticated request, revoked-next-call and in-flight race behavior |
| Projection | Nested and array exact permitted paths, nulls, safe masks, no parent wildcard leakage, unknown fields, invalid body/content type, default deny and no raw error-body escape |
| Bypass and isolation | Raw service not reachable by partner, SSRF-like upstream attempts rejected, untrusted identity/header stripping, admin/subject/partner scope, receiver organization isolation |
| Audit | Redacted events, deterministic serialization, concurrent append ordering, modification/deletion/reordering detection relative to trusted checkpoint, fail closed on mandatory write error |
| Proof | Comparable cases only, negative/denied run not considered a successful clean re-scan, failure/timeout marked inconclusive, residual/new findings visible |
| Receiver | Valid envelope, wrong receiver/purpose, altered payload, expired/replayed/missing signature, unexpected path/type, required field missing, no raw quarantine storage |
| UI | Correct actual data, loading/error/empty states, role restrictions, keyboard navigation, readable layout, browser walkthrough from reset to prove |
| Deployment | Fresh install/migration, private service networking, secret-free repository, dependency review, repeatable restart/reset, no demo reset in non-demo mode |

### Proposed evaluation metrics (targets, not achieved results)

| Metric | Measurement / target |
|---|---|
| Undocumented-field recall | TP / (TP + FN) on controlled planted paths; aim for all supported planted leaks without false-clean results |
| Scanner precision | TP / (TP + FP) against fixture ground truth; report supported schema coverage and incomplete cases |
| PII precision/recall/F1 | Held-out labeled 50–100-field synthetic dataset split; report overall and key category errors, do not inflate by evaluating tuned examples alone |
| Enforcement correctness | 100% mandatory allow/strip/mask/deny matrix passes before demo; no unauthorized field in protected fixture responses |
| Revocation | 100% of post-commit test calls denied for revoked scope; separately show concurrency semantics |
| Closure | Per-case resolved baseline findings / comparable open baseline findings; also show remaining/new findings and inconclusive count |
| Receiver protection | All unexpected fixture paths withheld, all invalid/replayed envelope tests rejected |
| Runtime overhead | Compare direct vs proxied authorized requests; report median/p95 added latency and throughput under a stated local workload; benchmark, don't promise an unmeasured millisecond target |
| Audit integrity | Valid chain verifies; intentional edits fail against trusted checkpoint; report the limits of a local chain |
| Stability | Mandatory tests and repeated end-to-end demo run succeed; record actual test count and dependency/environment details |

Metrics must use synthetic or authorized test data and report denominator/sample counts, fixture revision, build revision and hardware. The classifier's score is distinct from the actual enforcement safety guarantee in tested scenarios: the field allowlist does not depend on classification accuracy.

## 9. Release and pitch

### Deliverables

- [ ] Versioned source repository and meaningful README with architecture/setup/usage/limitations.
- [ ] Runnable sender gateway, staging scanner, classifier, consent portal and sender dashboard.
- [ ] Working proof comparison, decision reasons and chain verification.
- [ ] Receiver guard/manifest, signed transfer and receiver dashboard if full scope ships.
- [ ] Synthetic test cases and reproducible evaluation script; test report and actual performance figures.
- [ ] Threat model, redaction policy, dependency and license notes, deployment configuration and manual fallback demo.
- [ ] Screenshots and 2–4 minute backup video of the actual running system.

### Deployment strategy

First make the demo runnable offline on a laptop using Docker Compose or local scripts. Prefer a hosted demo only after local reproducibility is achieved; expose only approved frontend and gateway/control interfaces, keep raw upstream and DBs private, enforce HTTPS and configure separate secrets. Do not use a free hosting setup that makes the raw API publicly accessible and defeats the point of the gateway. Document SQLite/single-instance constraints, retention and backup limitations. Production readiness requires additional hardening and review.

### Five-minute demo story

| Time | Show |
|---|---|
| 0:00–0:40 | Problem: documented name/status vs three planted leaked fields |
| 0:40–1:30 | Live baseline scan, field paths and classification/explanations |
| 1:30–2:30 | Subject grants loan processing; approved policy strips excess fields; marketing blocked |
| 2:30–3:15 | Matched re-scan proves observed leak closure; withdrawal denies next call |
| 3:15–4:00 | Receiver manifest mismatch withheld; signed/correlated transfer and independent logs (if implemented) |
| 4:00–5:00 | Actual measured tests/metrics, audit tamper detection, honest limitations, future roadmap |

Have a sender-only version ready. Do not show a staged UI as completed live functionality.

## 10. Definition of done and next action

**ConsentGate MVP is done when a user can reproduce the complete discover → classify → enforce → prove loop in a browser, and every mandatory negative authorization case fails closed with redacted, verifiable evidence.** The full two-sided product additionally needs independently functioning receiver enforcement and linked audit evidence.

Begin with P0. Recover the existing consent prototype and confirm authorization to use the predecessor components. Then implement a minimal fixture and endpoint contract, not the entire dashboard or a general-purpose AI model. Build the UI shell concurrently against typed contracts; switch each panel to real data as its backend capability passes its exit gate.

### Reference basis

- Team Free Fall, *ConsentGate* pitch deck, slides 4–7, 9, 11–13 (provided project reference).
- *Consent-Aware API Data Exposure Guard Project Description* (provided project reference, December 2026).
- [DPDP Compliance Analyzer repository](https://github.com/AnayGawande09/dpdpa), inspected source tree and files in Section 2.
- Prior project discussion: deterministic decisions; earlier analyzer was batch-only; authorized API scan prototype and sender-first contingency.
