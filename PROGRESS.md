# Progress

## P0 — Project setup, prototype recovery and contracts

**Partial. Awaiting independent verification.** The foundation is implemented. Source recovery and permission confirmation remain open. See [the review](THIRD_PARTY.md).

- Scope, architecture, threat model, role boundaries and payloads are in docs/. Typed paths, reasons and events are in backend/app/contracts.py.
- Backend and frontend locks, tests and quality checks are in backend/ and frontend/. The demo boundary is in demo/README.md. The initial migration tracks the database revision only.
- Root files include AGENTS.md, README.md, ROADMAP.md, .env.example, .gitignore, TASKS.md and this record. The smoke workflow is in .github/workflows/smoke.yml.
- A clean export of the staged files passed on Windows with Python 3.14.3, Node 24.15.0 and npm 11.12.1. Fresh installs from both locks and Alembic upgrade succeeded. Direct and Vite-proxied health returned HTTP 200 with the expected JSON. Ten pytest and four Vitest cases passed. Ruff, Pyright, ESLint, TypeScript, Vite build and pip check passed. Pyright replaced mypy after Windows blocked its native module.
- A staged-file search for common credential patterns found no matches. The approved roadmap retains two Markdown hard breaks flagged by git diff --check.
- The prototype was unavailable for testing. No code was imported. Hosted CI and independent review remain pending.
- Branch feat/p0-foundation. See the P0 commit on this branch for the exact diff. No pull request.

The [roadmap](ROADMAP.md) defines all phase gates. P1–P9 remain pending. Only independent verification and owner approval can advance the status to VERIFIED and ACCEPTED.
