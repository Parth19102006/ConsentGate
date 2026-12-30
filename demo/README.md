# Controlled lending demo

From the repository root with the backend environment active, run `python -m demo.runner`.
Each run creates a temporary SQLite database, migrates it, seeds the demo, exercises six GET cases and closes the service. The command reports outcomes without printing credentials or raw records.

| Saved case | Expected upstream response |
| --- | --- |
| clean | 200 with only name and loan status |
| leaky | 200 with additional phone, PAN and internal notes |
| nested | 200 with an additional customer address |
| array | 200 with two account balances, including null |
| malformed | 200 with truncated JSON |
| error | 503 with a generic error |

The [intended contract](openapi/lending.json) is separate from the [synthetic records](fixtures/loans.json) and [saved cases](cases/loans.json). The test runner checks fixed outcomes for these fixtures. It uses no external targets.

## Baseline discovery

Run `python -m demo.scan` from the repository root with the same environment. The scanner uses the approved service and six saved cases, then prints each case ID, status, finding count and reason. Compare the results with the [baseline fixture](fixtures/baseline.json). The scanner writes redacted metadata inside the demo database. The CLI removes that temporary database when it exits.

The clean case has zero findings. The leaky, nested and array cases produce 3, 3 and 4 findings respectively. Counts include container paths and distinct observed types. The two balance values share a path but have different types. Malformed JSON and HTTP 503 produce incomplete runs with no coverage claim.

## Local isolation

The runner binds an ephemeral IPv4 loopback socket and serves the raw lending app only for the duration of the run. It disables proxy headers and access logs. The service requires exactly one authorization header with the per-run scanner credential before reading any record. The partner subprocess receives only its own credential over stdin. It attempts a direct request with a forged scanner role and must receive HTTP 403 with an empty body.

The admin credential authorizes seeding. The partner credential binds to getLoan and loan_processing. A marketing request fails the scope check. A short-lived subject session resolves only subject-02. The SQLite records contain identity references, a sample grant and a draft policy. No credential is stored in the database.

This local topology assumes a trusted host. Local clients can reach the listener but need scanner authorization to read data. The master process and the raw service share memory. Keep the raw listener private. P1 has no public transfer route.
