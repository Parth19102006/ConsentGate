# Architecture and scope

The [approved roadmap](../ROADMAP.md) governs scope and phase gates. The sender MVP covers P0–P7. The optional receiver and advisory AI belong to P8 after the sender works end to end. P9 covers evaluation and release preparation.

The sender is a Python modular monolith with FastAPI, SQLAlchemy, SQLite and Alembic. The React, TypeScript and Tailwind frontend serves both views. A private fictional lending service runs separately. The authorized scanner compares fixed staging GET cases against a separate OpenAPI contract. It classifies observed JSON paths using deterministic rules. The gateway uses approved policy and active consent to decide which values may leave. A matched re-scan compares the protected response with the baseline. A denied or failed run cannot establish closure.

The receiver will have a separate process, manifest, audit chain and database. Its guard checks the signed transfer before partner storage. The system can establish what was sent and observed, while downstream use remains outside its visibility.

## Role boundaries

| Actor | Authority |
| --- | --- |
| Organization admin | Manage own services, scans, policies and proof. Publish versioned allowlists. |
| Subject | View, grant and revoke own consent under an authenticated identity binding. |
| Partner | Request authorized objects and operations for a bound purpose. |
| Scanner | Exercise explicitly approved staging cases with separate credentials. |
| Gateway | Read the configured upstream and commit a decision before releasing a projection. |
| Receiver | Validate sender, purpose, envelope and manifest for its own organization. |

P0 established liveness, a status page and typed contracts. P1 adds sender tables and a [private synthetic demo](../demo/README.md). The raw FastAPI service currently runs in the local runner on a loopback-only socket. The partner probe runs in a separate process. P2 adds the local scanner and redacted baseline storage. The [API contract](api-contract.md) and [threat model](threat-model.md) describe the boundaries.

P3 provides advisory evidence. P4 adds an authenticated subject portal, organization-scoped policy history and a pure decision engine. The partner check resolves grant and policy state from SQLite on each request. The decision code has no dependency on the classifier or AI.

P5 adds a fixed HTTPX gateway using the same decision engine. The [local P5 topology](../demo/README.md) separates the partner and raw worker into different processes. Only the gateway exposes a listener. The worker receives a single private request over anonymous pipes. The sender stores canonical decision entries in SQLite and authenticates a separate checkpoint with an independent key.
