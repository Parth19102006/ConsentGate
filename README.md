# ConsentGate

ConsentGate checks which fields an API can release to a partner for a specific purpose. The current build includes a health endpoint, a status page and a private synthetic lending demo. See the [roadmap](ROADMAP.md), [progress](PROGRESS.md), [architecture](docs/architecture.md) and [predecessor review](THIRD_PARTY.md).

## Local setup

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

See [review tasks](TASKS.md) for the current phase gate.
