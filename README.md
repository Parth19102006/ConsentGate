# ConsentGate

ConsentGate checks which fields a lending API can release to a partner for a specific purpose. The sender scans a synthetic response, applies current consent and field policy, then proves what changed. The receiver checks the authenticated handoff against its own manifest. See the [architecture](docs/architecture.md), [threat model](docs/threat-model.md), [evaluation](docs/p9/report.md) and [roadmap](ROADMAP.md).

## Run the local demo

Use Python 3.14, Node 24 and npm 11. Create and activate a virtual environment from the repository root. Install the dependencies once.

```sh
python -m pip install -r backend/requirements.txt
npm ci --prefix frontend
```

For each fresh session run one command from the repository root.

```sh
python -m demo
```

The launcher builds the installed frontend, migrates and seeds temporary sender and receiver databases, starts private workers as needed and prints a loopback address. Enter three distinct, fresh 43-character URL-safe credentials at the masked prompts. Keep them in a password manager for the admin, subject and receiver sign-ins. The launcher generates the other credentials and keys in memory. Open the address and follow the [sender walkthrough](demo/README.md#p7-sender-dashboard) and [receiver handoff](demo/README.md#p8-receiver-workspace).

Use **Overview → Reset demo → Start fresh session** to start again. Reset invalidates all sessions and creates a new draft, empty histories and fresh checkpoints. The launcher allows three resets. Press Enter in the launcher to shut down and remove the temporary workspaces.

The demo uses one synthetic service and a trusted local host. SQLite serializes writes. A fresh raw worker starts for every protected call. The [measured workload](docs/p9/report.md#runtime) includes that startup cost. The demo provides no production deployment or compliance certification.

[Five-minute pitch](docs/p9/pitch.md) · [Silent backup recording](docs/p9/walkthrough.webm) · [Dependency notes](THIRD_PARTY.md) · [API examples](docs/api-contract.md#local-demo-examples)

## Standalone API and frontend setup

Use Python 3.14, Node.js 24 and npm 11. From the repository root, create a virtual environment and activate it. On Windows use `.venv\Scripts\Activate.ps1`. On macOS or Linux use `source .venv/bin/activate`.

```sh
python -m venv .venv
```

In the activated environment, start the backend from the repository root.

```sh
cd backend
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The database defaults to backend/consentgate.sqlite3. Set the CONSENTGATE_DATABASE environment variable to override its file path. See .env.example for the default.

In a second terminal from the root, start the frontend.

```sh
cd frontend
npm ci
npm run dev
```

Open http://127.0.0.1:5173 and check for “API online”. The direct endpoint at http://127.0.0.1:8000/api/health returns `{"status":"ok"}`.

## Set up the consent portal

Run the migration first. From the repository root with the backend environment active, run `python -m demo.control` once against an empty migrated database. Use the same absolute CONSENTGATE_DATABASE path for provisioning, migration and the server. With the default settings, provisioning and the server both use backend/consentgate.sqlite3.

Provision four distinct, randomly generated 32-byte URL-safe tokens in a secret manager. Use the format produced by Python's `secrets.token_urlsafe(32)`. Enter them at the masked prompts or inject the four [environment settings](.env.example) for the provisioning process only. The application stores digests and has no default credentials. The command creates a draft policy and an authorized partner/subject binding with no active grants.

Sign in to the portal with the subject credential. Select both fields for the seeded policy, choose a duration and grant consent. Use the [control-plane contract](docs/api-contract.md) to publish the draft with the admin session and check the decision with the partner session. Revoke in the portal and repeat the decision request. The integration test `python -m pytest -q tests/test_control.py` runs this sequence with fresh synthetic credentials and a temporary database from backend/.

## Run the private gateway

From the repository root with the backend environment active, run `python -m demo.gateway_probe`. This end-to-end check uses temporary databases and fresh credentials. It starts a loopback gateway, authorizes a synthetic transfer from a separate partner process, revokes consent and checks the next request and the audit chain. See the [topology and limits](demo/README.md).

To use the gateway with the portal, provision a fresh migrated database as above. In the gateway process only, supply two additional independent random tokens in the same format for CONSENTGATE_UPSTREAM_TOKEN and CONSENTGATE_AUDIT_KEY. Set CONSENTGATE_CHECKPOINT to an absolute file path in an existing trusted directory separate from the sender database. Keep the audit key and checkpoint across restarts. The standard backend entry point runs the control plane. For the gateway, stop that server and use the following commands from the repository root.

```sh
python -m demo.gateway init
python -m demo.gateway
```

Run init once for a fresh demo. Use the [P5 API](docs/api-contract.md) for a partner request and admin verification. The gateway binds to 127.0.0.1:8000 and the existing frontend proxy serves the portal. The default service origin is a private transport identifier. Older control-plane databases configured with an HTTP loopback upstream require a fresh demo database for this topology.

## Run a matched proof

From the repository root with the backend environment active, run `python -m demo.proof`. Review the three proposed strips and the draft. Enter `publish loan-v1:1` to authorize the synthetic admin publication for this run. Any other response ends the review without publishing. The [proof procedure](demo/README.md) explains the two replays and the separate negative controls.

## Run the synthetic demo

From the repository root with the backend environment active, run `python -m demo.runner` to verify the lending cases and partner isolation. Run `python -m demo.scan` to compare the raw responses with the intended contract. Each command creates a temporary database. See the [demo guide](demo/README.md) for expected results.

Run `python -m demo.evaluate` to reproduce the [synthetic classification evaluation](docs/evaluation.md). Its output contains aggregate metrics and error IDs.

## Verify the build

From backend/ in the activated environment, run the following checks.

```sh
python -m pip check
python -m ruff check . ../demo
python -m ruff format --check . ../demo
python -m pyright
python -m pytest -q
```

From frontend/ run these checks. The build includes TypeScript checking.

```sh
npm run lint
npm test
npm run build
```

For the complete local smoke test, build the frontend and run `python -m demo.release.smoke` from the root. For the synthetic measurements run `python -m demo.measure`. See the [release checks](docs/p9/report.md) and [review tasks](TASKS.md) for the current phase gate.
