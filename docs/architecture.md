# Architecture and scope

The [approved roadmap](../ROADMAP.md) governs scope and phase gates. The sender MVP covers P0–P7. The optional receiver and advisory AI belong to P8 after the sender works end to end. P9 covers evaluation and release preparation.

The sender is a Python modular monolith with FastAPI, SQLAlchemy, SQLite and Alembic. The React, TypeScript and Tailwind frontend serves both views. A private fictional lending service runs separately. The authorized scanner compares fixed staging GET cases against a separate OpenAPI contract. It classifies observed JSON paths using deterministic rules. The gateway uses approved policy and active consent to decide which values may leave. A matched re-scan compares the protected response with the baseline. A denied or failed run cannot establish closure.

The receiver has a separate process, manifest, audit chain and database. Its guard checks the signed transfer before passing the safe projection to the in-memory synthetic consumer. The system can establish what was sent and observed, while downstream use remains outside its visibility.

## Local dashboard topology

```mermaid
flowchart LR
  Browser[Browser roles] -->|Loopback HTTP| Sender[Dashboard and sender API]
  Sender -->|Admin review and subject consent| State[(Sender database)]
  Sender -->|Scanner or gateway via private pipe| Raw[Private lending worker]
  Raw -->|Synthetic JSON| Sender
  Sender -->|Decision and proof| State
  Sender -->|Signed head| SH[(Sender checkpoint)]
  Sender -->|Partner handoff via private pipe| Receiver[Receiver guard]
  Receiver -->|Manifest, replay and receipts| RD[(Receiver database)]
  Receiver -->|Signed head| RH[(Receiver checkpoint)]
  Receiver -->|Approved projection| Consumer[In-memory consumer]
  Receiver -->|Redacted receipt| Sender
```

The [launcher](../demo/dashboard.py) serves built assets and both role interfaces on one loopback listener. The [receiver bridge](../demo/receiver.py) forwards an explicit set of operator routes to the private process. The receiver authenticates its own sessions. The gateway starts a fresh raw worker per call. The operator can use a separate receiver login without a sender session. The local host account controls the processes and files.

The sender and receiver independently generate event IDs. Only the authenticated transfer ID joins the two logs. The protected scan checks contract bytes, dataset bytes, case, policy, subject, path scope and the new audited transfer. Each reset retires the previous workspace and creates fresh databases, keys, checkpoints and sessions. See the [demo procedure](../demo/README.md#p8-receiver-workspace) and [evaluation](p9/report.md).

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
