# Progress

## P0 — Project setup, prototype recovery and contracts

**VERIFIED** by Mario on 30 December 2026. [Independent QA](https://chatgpt.com/space/page_bc0cc4cdc1ec819187258449b09b08be) reviewed commit aa9885452600f915336ff50be9eaa214b35ebd92 and reproduced the locked installs, migration, quality checks, 10 backend and 4 frontend tests, direct and proxied health. Eight additional negative schema checks passed. A headless browser displayed API online. The approved roadmap matched the original. Mario authorized P1 only under Parth's delegation.

- Scope, architecture, threat model, role boundaries and payloads are in docs/. Typed paths, reasons and events are in backend/app/contracts.py.
- Backend and frontend locks, tests and quality checks are in backend/ and frontend/. The demo boundary is in demo/README.md. The initial migration tracks the database revision only.
- Root files include AGENTS.md, README.md, ROADMAP.md, .env.example, .gitignore, TASKS.md and this record. The smoke workflow is in .github/workflows/smoke.yml.
- A clean export of the staged files passed on Windows with Python 3.14.3, Node 24.15.0 and npm 11.12.1. Fresh installs from both locks and Alembic upgrade succeeded. Direct and Vite-proxied health returned HTTP 200 with the expected JSON. Ten pytest and four Vitest cases passed. Ruff, Pyright, ESLint, TypeScript, Vite build and pip check passed. Pyright replaced mypy after Windows blocked its native module.
- A staged-file search for common credential patterns found no matches. The approved roadmap retains two Markdown hard breaks flagged by git diff --check.
- The unavailable prototype was intentionally skipped. No migration or prototype tests took place. [Independent implementation decision](THIRD_PARTY.md). Hosted CI remains pending.
- Branch feat/p0-foundation. See the P0 commit on this branch for the exact diff. No pull request.

## P1 — Controlled demo ecosystem and data foundation

**ACCEPTED** for the controlled local synthetic demo. Mario independently verified commit c36692fae594f7d6cf696849da96dce820b65488 on feat/p1-demo. Under Parth's delegation, Mario authorized P2 only. No push or pull request.

- Mario verified the Git archive and extracted bytes, installed pinned backend dependencies and passed pip check, Ruff lint and format, strict Pyright, Alembic upgrade and 14/14 tests. Both independent six-case replays passed, including the empty HTTP 403 partner denial. The roadmap blob matched the approved source.
- The local trusted-host boundary leaves production isolation and fail-closed deployment verification for the P5 gate.

- The [demo](demo/README.md) includes the private FastAPI lending service, separate OpenAPI fixture, saved cases, synthetic records, scoped identities, seed function, partner subprocess and repeatable runner.
- Backend changes include SQLAlchemy models, SQLite foreign keys, Alembic revision 0002 and updated migration and demo tests. README.md and docs/ describe the local topology and contracts.
- Two consecutive clean-export runs reproduced all six saved cases. Loan processing passed the partner scope check, marketing was denied, and the subject session resolved subject-02. The partner probe received HTTP 403 with no body.
- Windows, Python 3.14.3. Backend pytest 14/14 passed, including migration round trips, wrong-role and duplicate credentials, session expiry and database checks. Ruff lint and format and strict Pyright passed. No common credential patterns matched the staged backend and demo files. Hosted CI remains unrun.
- The raw service uses an ephemeral loopback port and per-run scanner credential on a trusted host. The partner can reach the listener locally but cannot read raw records with partner credentials. P1 establishes scope checks and a draft policy. Transfer enforcement remains future work.

## P2 — OpenAPI discovery and deterministic scanner

**ACCEPTED** under Parth's delegation to Mario at verified commit 160b73d86279522339245eb111fff93e08728bbc on feat/p2-scanner. The verification record is in 0d4676cf3ea7a85d40a5e74b20d5cc74d2756880. Mario authorized P3 only. No push or pull request.

- backend/app/scanner/ contains the case registry, JSON limits, OpenAPI reader, path comparator and transactional scanner. backend/app/models.py and Alembic revision 0003 store redacted coverage, reason codes, revisions and stable finding keys. demo/scan.py runs the saved baseline against the private service using the shared demo runner.
- The [baseline fixture](demo/fixtures/baseline.json) records one clean case, three cases with findings and two incomplete cases. Two live replays produced identical sets of ten finding keys across 12 run records and 20 finding rows. All three planted scalar leaks and the nested and array paths were observed.
- Windows, Python 3.14.3. Clean staged export passed pip check, Ruff lint and format (27 files), strict Pyright and 25/25 pytest cases. The scanner and P1 runner passed standalone. The migration preserved existing P1 rows. Tests covered absent optional fields, missing required fields, wrong types, open schemas, bounded references, invalid manifests, unsupported operations, malformed data, redirects, deadlines, privacy and storage.
- The [API contract](docs/api-contract.md) documents the bounded JSON subset. Incomplete cases never report clean. No new public routes. Hosted CI remains unrun.

### P2 correction review

Mario independently replayed de4dec9b74cd2e51548e184c23a0646eea005423 and passed the original checks. Two additional cases required corrections before acceptance.

- OpenAPI 3.0.3 now rejects `type: null` before network access. All six cases are incomplete for the unsupported optional field. Valid 3.0 nullable and 3.1 null semantics remain covered.
- Session-scoped HMAC labels preserve distinct unknown siblings at root, nested and array paths. Two equivalent replays retain the same finding keys and coverage. The scanner stores the exact document digest and public scope ID with completed coverage. A different key scope makes opaque paths incomparable.
- Updated backend/app/scanner/{openapi,comparator,service}.py, backend/tests/test_scanner.py and the API contract. Regression checks detected no raw markers or credentials in SQLite or logs.
- A clean staged export passed 28/28 pytest cases, pip check, Ruff lint and format, strict Pyright, Alembic upgrade, the P1 replay and two P2 baseline replays. The exact contract digest distinguishes LF and CRLF exports. The roadmap remains unchanged.
- Mario verified the corrected Git archive against the exact commit and file bytes. Pinned installation, pip check, Ruff lint and format (27 files), strict Pyright, Alembic and all 28 tests passed. The P1 partner probe returned HTTP 403. Both P2 replays matched the 0/3/3/4 baseline with malformed JSON and HTTP 503 incomplete.
- Independent reproductions confirmed six incomplete cases without HTTP access for the invalid optional null type. Unknown sibling keys produced 2/3/4 root, nested and array findings. Labels remained stable within a scope and rotated across scopes. No raw key markers appeared. Both correction items are closed. Production isolation remains a P5 gate.

## P3 — PII classification and evidence

**ACCEPTED** by Mario under Parth's standing delegation. Mario verified HEAD 9d2af9b6b694910bdfbde15a3fd473a342b1b5c4 on feat/p3-classification, including implementation 7f7aa20c1a02595e1a3426cf34e15f1e883a883e. The classifier was implemented independently from the approved requirements. Mario authorized P4 only.

- backend/app/core/classification.py supplies local field rules and fixed explanations. The scanner aggregates mixed observations and stores sanitized evidence alongside the existing P2 identities. Alembic revision 0004 adds nullable fields for classification, band and evidence. No predecessor code or AI was used.
- demo/fixtures/classification/ holds 72 synthetic examples. demo/evaluate.py reports metrics for the 36 held-out cases. [Evaluation](docs/evaluation.md) includes the exact build, fixture fingerprints, limitations and errors by category. Precision, recall and F1 were each 85% on 30 unambiguous examples. Six ambiguous cases remained unknown.
- Clean Windows export passed all 67 backend tests, pip check, Ruff lint and format (32 files), strict Pyright, Alembic upgrade, the P1 partner probe, P2 replay and evaluation. The scanner retained its 0/3/3/4 baseline with malformed JSON and HTTP 503 incomplete. Tests verified absence of sensitive markers in logs and storage.
- Updated README.md, docs/api-contract.md, docs/evaluation.md, PROGRESS.md and TASKS.md for review. No push, pull request or hosted CI run.

- Independent verification matched the archive and file bytes. Pinned installs, pip check, Ruff, strict Pyright, Alembic, 67 tests, the partner denial, P2 baseline and original evaluation passed. The original evaluation includes one corrected held-out error. Mario's 24 separately authored synthetic cases produced 11 TP, 2 FP, 1 FN and 6 TN, with all 4 ambiguous cases unknown. Precision was 84.6%, recall 91.7% and F1 88.0%. A beneficiary name remained unknown and PAN-like and phone-like business references triggered likely_personal. The privacy probe passed.

## P4 — Consent registry and policy control plane

**ACCEPTED** by Mario under Parth's delegation at 6b4ce560e2033f516be226a1f31cecb66011e11f on feat/p4-consent-policy. Mario authorized P5 only.

- backend/app/auth.py, registry.py, authorization.py and core/decisions.py implement role-bound sessions, versioned grants and policy history, and deterministic decision checks. backend/app/main.py, contracts.py and models.py integrate the routes and storage. Alembic 0005 adds credentials, sessions, object access and consent events.
- demo/control.py provisions the four separate identities offline. demo/seed.py supports initializing without an active grant. frontend/src/ConsentPortal.tsx and consent.ts implement the portal with the existing React shell and Vite proxy. The [API contract](docs/api-contract.md), [setup](README.md), .env.example, architecture and threat model document the scope.
- Clean Windows export passed 114 pytest cases, 7 Vitest cases, pip check, Ruff lint and format (40 files), strict Pyright, Alembic, ESLint, TypeScript and Vite build. The locked frontend install succeeded with registry access after an offline cache miss. P1 replay denied raw partner access, P2 replay preserved 0/3/3/4 findings and two incomplete cases, and P3 evaluation retained 85% precision, recall and F1.
- Headless Chromium with Playwright exercised mobile sign-in, granting both fields, a partner allow decision, desktop revocation, a next-request CONSENT_REVOKED denial and logout. Browser storage remained empty. The installed Edge browser exited during startup, so the smoke used Playwright's Chromium shell.
- Tests covered inactive, missing, expired and revoked consent, stale versions, role and organization isolation, wrong partner, purpose and subject, malformed policies, unknown fields, concurrent revocation and hashed credentials. P4 checks authorization without fetching data. The P5 transfer boundary and release recheck remain pending. No hosted CI, push, merge or deployment.

- Mario verified the archive and pinned installs, all 114 backend and 7 frontend tests, lint, format, type checks, build, migration and P1–P3 replays. An independent Chromium run confirmed mobile grants, anonymous and scanner publication denial, wrong scope and stale version denial, immediate revocation, logout and empty browser storage. The first harness encountered a browser cleanup error. The corrected rerun exited cleanly.

## P5 — Sender gateway and auditable enforcement

**ACCEPTED** by Mario under Parth's standing delegation for the controlled synthetic topology at 90f7348e443183b87180f4a9112d58ba96690e13. Mario authorized P6 only.

- backend/app/gateway/ implements the fixed HTTPX proxy, recursive projection, post-fetch authorization, redacted chain and bounded admin feeds. Alembic 0006 adds the sender journal. The P4 resolver supplies authoritative identities and policy scope. The [API contract](docs/api-contract.md) and [threat model](docs/threat-model.md) specify release ordering and failure behavior.
- demo/gateway.py configures the local gateway. The [isolation probe](demo/README.md) uses separate partner and raw processes. The raw worker has only anonymous pipes and no listening socket. The live partner probe received only name and loan status, raw route 404, audit read 403 and CONSENT_REVOKED on the next call. Two entries verified.
- A clean Windows export passed 146/146 pytest cases, Ruff lint and format (52 files), strict Pyright, pip check and Alembic. P1 replay returned partner HTTP 403. P2 reproduced 0/3/3/4 findings with two incomplete cases. P3 reproduced precision, recall and F1 of 85%. No frontend changes or hosted CI run.
- Tests covered wrong role, subject and purpose, missing consent, stale policy and concurrent withdrawal, logout during fetch, unknown nested fields, explicit masking, response failures, eight concurrent appends, filtering and pagination. Tampering, deletion, reordering, a recomputed tail and a missing or corrupted checkpoint blocked release.
- The sender commit is the authorization ordering point. A failed sender commit rolls back the head update. A later checkpoint failure denies the response and leaves the chain blocked until independently reconciled. The external checkpoint requires a trusted storage boundary.
- Docker, WSL and Python Unix sockets were unavailable on this host. The local pipe topology verifies the raw network boundary only. A separate deployment and filesystem isolation review is pending. No push, merge or deployment.

### P5 corrections

Mario's review of 0b380ac78fcff526aeec1ad23a82baff5e3c6bdf identified a missing required ancestor in a later array element and a shared filesystem boundary. The correction snapshot is 7b4ea346ffa21e7fe9057a6c666957ec30d64bbc.

- backend/app/gateway/projection.py now validates every required prefix per occurrence and separates literal rule matching from redacted audit paths. backend/tests/test_projection.py adds 20 cases for malformed, missing, optional and empty branches.
- backend/app/db.py and gateway/audit.py and feed.py support an attached journal database. backend/tests/test_gateway.py verifies that deleting a journal entry blocks release and verification while leaving sender state intact. The [portable topology](demo/README.md) uses separate role images and volumes under demo/isolation/.
- The Windows Git archive matched the commit ID and all 95 files after Git line-ending conversion. All 167 backend tests passed, along with Ruff lint and format (56 files), strict Pyright, pip check, Alembic and the live gateway probe. The local rehearsal used temporary paths and loopback for the role scripts. It verified allow, revoke, regrant, journal deletion and subsequent HTTP 503 for both verification and transfer.
- The Compose file passed a static YAML check. Docker is unavailable on this host. The role scripts ran locally without the container permission checks. Access denial for the raw files, journal, protected checkpoint and key requires independent execution on a Linux container host.

- Mario verified the exact archive, 167 tests, pinned installation, lint, formatting, type checks, migration, P1/P2 replays, live gateway and required-path regressions.
- Mario reported that qa/p5-isolation at e755a6011facc732576b60fce39ad66bc44427a6 added only the test workflow. The [isolation run](https://github.com/Parth19102006/ConsentGate/actions/runs/52743109062) passed job 163241035662, including the partner and journal-writer permission and tamper checks. The [smoke run](https://github.com/Parth19102006/ConsentGate/actions/runs/52743108906) passed both jobs. GitHub job and step outcomes confirmed success. Raw logs were unavailable. The QA branch was kept separate. The result covers the tested Docker topology only.

## P6 — Proof and remediation loop

**ACCEPTED** by Mario on feat/p6-proof, based on P5 closeout 7053c6a8e29df0aa1eec36962ff941cbcb701d9c.

- backend/app/proof.py links baseline findings to a reviewed policy and verified transfer evidence. backend/app/scanner/service.py returns the run ID and supports protected observations. backend/app/gateway/proxy.py, demo/raw_worker.py and demo/lending_api.py support exact fixture pinning.
- demo/proof.py requires explicit version approval before publication. The [procedure](demo/README.md) and [comparison contract](docs/api-contract.md) document the local JSON output, case scope and limits. The runner uses disposable storage.
- The interactive clean export produced two clean authorized replays of leaky. Both resolved phone, pan and internal_notes via audited strips. No remaining or new findings. Marketing and revoked controls returned their expected denials separately. The final audit sequence was four.
- All 197 pytest cases passed, including 30 P6 tests in backend/tests/test_proof.py. Ruff lint and format (59 files), strict Pyright, pip check and Alembic passed. The suite covers identity mismatches, opaque scopes, failure states, policy approval and audit binding. No new hosted CI, push, merge or deployment.

### P6 dataset identity correction

- Mario's review of 2fa60d1152f0f7f3aa31c90437a4889938c027fc found that a protected observation could inherit the baseline fingerprint. The worker now reports the fingerprint of the bytes it parsed. The scanner records the verified baseline fingerprint and the gateway records the protected fingerprint in the audit context. The proof checks both against the approved dataset. Missing or unequal fingerprints produce an inconclusive result with no resolved findings.
- The optional audit field preserves legacy serialization. The protected run links its transfer ID, sequence and audit hash in existing coverage metadata. The local CLI uses temporary storage.
- The corrected local suite passed 202 pytest cases, including four dataset comparisons and a legacy audit serialization regression. Both matched replays still resolved all three paths. Ruff lint and formatting (59 files), strict Pyright, pip check and Alembic upgrade passed.

Mario independently verified the exact export of 56ac49b29ddfd5d1a3dc154ea03584f25a1c5211. Pinned dependencies, lint, formatting, types, migration and 202 tests passed. Both matched replays resolved three findings with matching dataset fingerprints. Wrong-purpose and revoked calls were denied. The verified sequence was four. P6 acceptance covers local synthetic evidence. P5 isolation evidence covers its tested topology. No new hosted CI ran.

## P7 — Sender dashboard

**ACCEPTED** by Mario on feat/dashboard. Parth released P7 on 31 December at 16:58 IST.

- The [launcher](demo/dashboard.py) enables the local demo only. It uses separate admin and subject sessions, server-held scanner and partner credentials, the approved case, a temporary database and a separate checkpoint. The [dashboard](frontend/src/Dashboard.tsx) and [typed client](frontend/src/sender.ts) connect seven admin views and the existing portal. The overview uses recent verified events separately from the filtered page.
- The [browser test](frontend/tests/dashboard_browser.py) passed in headless Chromium with desktop and mobile layouts. The [guide](demo/README.md#p7-sender-dashboard) links screenshots. The transfer returned only name and loan_status. Marketing and the next call after withdrawal returned HTTP 403. The re-scan resolved 3/3 with zero persistent or new findings. Audit verification reached entry three before withdrawal. Two extra denials exercised pagination. Browser storage was empty and no page errors occurred.
- Local checks passed for 203 pytest cases including the [dashboard integration](backend/tests/test_dashboard.py), seven Vitest cases, ESLint, TypeScript/Vite build, Ruff lint and format, strict Pyright, pip check and Alembic upgrade. A mobile assertion initially expected a single word. The corrected check matched the status and version on rerun.
- The current proof lasts for the demo session. The overview uses the latest 100 verified events. The browser check covers keyboard navigation and viewport widths of 1440 and 390 pixels. Independent review remains pending. P8 and P9 require separate approval.

### P7 section 6 corrections

Mario requested corrections at 01da3d283d8428ca317150729a005f8e9d7ce546. The [dashboard](frontend/src/Dashboard.tsx), [client](frontend/src/sender.ts), [portal](frontend/src/ConsentPortal.tsx) and [demo server](demo/dashboard.py) now show scoped metrics, outcome history, category totals, contract and case selection, observed shapes, policy preview and versions, grant history, field counts and a redacted evidence export. The portal can sign in independently. Decline leaves consent ungranted.

- The admin-only confirmed reset switches to a fresh synthetic workspace with a separate checkpoint and credentials for the private worker and partner. The launcher permits three resets and retains retired workspaces until shutdown. A new baseline tracks subsequent grants and transfers separately from earlier evidence.
- The [browser check](frontend/tests/dashboard_browser.py) passed two consecutive sender walkthroughs with reset, stale recovery after a simulated 503, historical proof after revocation, redacted download, and an inconclusive protected scan after withdrawal. The [screenshots](docs/p7/) show the completed walkthrough and mobile layouts. The [API regression](backend/tests/test_dashboard.py) checks reset authorization, previous session invalidation, case restrictions and fresh evidence.
- Local regression results were 203 pytest and seven Vitest cases passed. Ruff lint and format, strict Pyright, pip check, Alembic, ESLint and TypeScript/Vite build passed. Awaiting Mario's independent P7 review.

### P7 dependency correction

The npm audit of 5745626900f8dca750390586d9b7294ae39261c2 reported 10 moderate findings and one critical finding, including [GHSA-p4f5-76q4-ffq7](https://github.com/advisories/GHSA-p4f5-76q4-ffq7). The [frontend manifest](frontend/package.json) now pins Vite 8.4.6, Vitest 4.1.12, ESLint 10.17.0 and typescript-eslint 8.79.0. npm regenerated the [lockfile](frontend/package-lock.json) with minimatch 11.0.31.

Node 24.15.0 and npm 11.12.1 passed a clean npm ci, full npm audit and npm audit --omit=dev. Both audits reported zero vulnerabilities. Lint, type checking, all seven Vitest cases, the production build and the [two-session Chromium walkthrough](frontend/tests/dashboard_browser.py) passed.

Mario independently verified the exact archive of e200de52b2573d800cb46801a3aed3a3bbe10e46. The 203 backend and seven frontend tests, lint, formatting, types, migrations, build, both npm audits and desktop/mobile browser walkthroughs passed. Parth authorized P8 on 1 January at 11:22 IST conditional on that verification.

## P8 — Receiver guard and linked evidence

**ACCEPTED** by Mario on feat/proof-receiver at 7a0380ee2aa5212f034eb14becab7a4d500efd16.

- The [gateway](backend/app/gateway/service.py) issues an optional [envelope](backend/app/gateway/envelope.py) after the sender commits its decision. The [receiver process](demo/receiver.py) owns a separate database, operator session, journal and checkpoint. The [guard](backend/app/receiver/guard.py) verifies the metadata, payload and expiry before applying the [manifest](backend/app/receiver/manifest.py). Migration 0007 adds scoped manifests and replay claims.
- The [receiver workspace](frontend/src/Receiver.tsx) supports validation, draft publication, version history, incoming transfers, quarantine review, independent verification and filtered audit export. The [browser walkthrough](frontend/tests/dashboard_browser.py) passed both sender sessions and a receiver handoff. Manifest v1 accepted both fields. Manifest v2 withheld loan_status. Missing envelope and replay were rejected. Sender sequence seven and receiver sequence six verified before withdrawal. The [screenshots](docs/p8/) and [instructions](demo/README.md#p8-receiver-workspace) document the run.
- Local checks passed for 206 pytest cases including [receiver regressions](backend/tests/test_receiver.py), seven Vitest cases, Ruff, strict Pyright, pip check, Alembic, ESLint, TypeScript and Vite. Clean npm ci and full and production npm audits reported zero vulnerabilities. The first browser run timed out with a worker per request. The persistent worker and event-specific selectors passed the rerun.
- The demo supports one synthetic lending scope, a 30-second validity window, 256 live replay claims and 512 receiver audit entries per workspace. The shared HMAC key authenticates transfers between the two parties. Either holder can sign. The demo runs under one local operator account. Optional AI is deferred. No P9 release.

### P8 receiver corrections

Mario's independent Windows run at 020e8b6ec2da9376d7e87333fe66d485f5faee05 reported 205 passes and one teardown failure with an open receiver database handle. The [worker](demo/receiver.py) now closes database connections after each session and exits on pipe EOF. The launcher waits for shutdown, bounds failed calls and discards the failed worker. A later request can restart it. The [regressions](backend/tests/test_receiver.py) cover three startup, timeout, failure, restart and cleanup cycles, plus reset and session invalidation.

An authenticated receiver operator chooses one of three review notes. The receiver audit records the original event, pseudonymous reviewer and kept-withheld resolution. The [browser run](frontend/tests/dashboard_browser.py) verified the note in [quarantine](docs/p8/quarantine.png), [history](docs/p8/reviewed.png) and the filtered export. It also verified stale recovery after a simulated 503 and separate sender and receiver results on rejection.

The full Windows pytest suite passed twice, 207/207 in the working tree and 207/207 in a fresh export of the staged files. All seven frontend tests passed. Ruff, Pyright, Alembic upgrade, pip check, ESLint, TypeScript and Vite passed. Clean npm ci and both npm audit scopes reported zero vulnerabilities. The two-session Chromium sender and receiver workflow passed.

Mario verified the exact archive and roadmap, 207 backend and seven frontend tests, two additional 4/4 receiver regression runs, lint, format, types, migration, build and both npm audits. Independent Chromium runs verified sender withdrawal, receiver acceptance and quarantine, transfer linkage, invalid and replay rejection, review evidence, export and both chains. Parth released P9 on 1 January at 12:14 IST.

## P9 — Evaluation and local release

**ACCEPTED FOR MAIN INTEGRATION** by Parth on 2 January 2027 following Mario's independent verification. Deployment and any separate release tag remain outside this authorization.

- The [launcher](demo/__main__.py), [measurement runner](demo/measure.py), [release fixtures](demo/fixtures/classification/release.json) and [browser capture](frontend/tests/recording.py) were introduced at 4989c3c8c77d6a8158d4ce95db23d6ad86e90fd6. A recording handoff returned HTTP 502 and a clean-archive smoke failed during timing. The corrected build c267db248ef032e9367bbaa6bdaa1f779882ac0a uses the shared [fixture reader](demo/loan_data.py) in the private worker and separates smoke from timing.
- The [evaluation](docs/p9/report.md) records 9/9 unique paths across four complete cases, two incomplete cases and 81.8% F1 on 50 scored fields out of 60. The matched proof resolved 3/3. All six post-revocation requests were denied. The 24 paired measurements showed a median increase of 296.518 ms and p95 increase of 369.458 ms. [Raw aggregate results](docs/p9/measurements.json).
- The corrected archive passed 209 backend and seven frontend tests, clean local smoke, lint, formatting, types, migration and build. pip-audit and both npm audit scopes returned zero known vulnerabilities. Two browser reruns passed after an intermittent stale warning at the final denied re-scan. The [silent recording](docs/p9/walkthrough.webm) shows the completed sender and receiver flow. The [presenter guide](docs/p9/pitch.md) includes updated pitch copy.
- Mario reported that the [hosted P9 workflow](https://github.com/Parth19102006/ConsentGate/actions/runs/53252132849) passed clean Compose, isolation, dependency audits, metrics and two browser walkthroughs. QA commit 5dcd6a822de5dd8cb26aba084b26601d00b42129 added only a workflow to release 4784e1291bf2bc7c8e4f41beb66c53b69598e80d. The [report](docs/p9/report.md#hosted-measurements-and-regression) records the hosted timings separately.
- The [Linux regression](https://github.com/Parth19102006/ConsentGate/actions/runs/53252132633/job/164911609962) passed 208 backend and seven frontend tests. One receiver test failed during broken-pipe cleanup. Parth authorized the targeted correction only.

### P9 receiver cleanup correction

The [receiver bridge](demo/receiver.py) now detaches a failed worker before reaping it and closing both pipes. A secondary broken pipe during abort preserves the original HTTP 503 response. Unexpected exits during ordinary shutdown still raise an error. The [regression](backend/tests/test_receiver.py) reproduced the close failure on Windows before the fix. Three repeated kill, timeout, restart and cleanup cycles passed afterward.

A fresh staged export passed 210/210 pytest and 7/7 Vitest cases, pip check, Ruff lint and formatting, strict Pyright, Alembic, ESLint, TypeScript, Vite, the synthetic smoke and the two-session Chromium walkthrough. The Python pins were verified in the existing isolated environment. Clean npm ci, both npm audits and pip-audit reported zero known vulnerabilities.

### P9 independent verification

Mario verified source 73e0c2f5085932d740401625e69bc2ccb0f9a5a5. The owner-authorized test branch qa/p9-compose-73e0c2f at 49a4671cb8562a93ea5f2875087ed21db5dd7eb8 was its direct child and added only .github/workflows/p9-quality.yml.

- The [Linux regression](https://github.com/Parth19102006/ConsentGate/actions/runs/53255661001) passed 210/210 backend and 7/7 frontend tests, including the previously failing receiver test. Lint, formatting, types, migration, build and pip check passed.
- The [hosted quality run](https://github.com/Parth19102006/ConsentGate/actions/runs/53255661083) passed the parent check, clean Compose build, integrated smoke, isolated sender checks, locked installs, audits, two Chromium walkthroughs, fresh smoke and synthetic measurements. The [report](docs/p9/report.md#corrected-build) records the results separately from earlier runs.
- Mario's independent Windows archive passed 5/5 receiver tests and 210/210 backend tests using installed dependencies that were only partially pinned. The Linux cleanup failure is closed. On 2 January 2027 Parth authorized the verified implementation to be integrated into main. Mario confirmed the tested product tree was unchanged. No deployment or release tag was authorized.
