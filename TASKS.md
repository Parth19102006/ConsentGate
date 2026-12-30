# Tasks

## P0 review

- [x] Independently reproduce the clean checkout checks in README.md.
- [x] Review the scope, contracts, threat model and predecessor decisions.
- [x] Close recovery as intentionally skipped. Implement independently with no predecessor imports.
- [x] Record [verification evidence](PROGRESS.md).
- [ ] Record owner acceptance.

## P1 review

- [x] Implement the private lending service, separate intended contract and six saved synthetic cases.
- [x] Seed scoped identities, consent and policy records. Add sender storage and migration.
- [x] Verify replay, clean versus leaky responses, purpose denial, subject session and direct partner denial.
- [x] Mario independently reproduced the [demo](demo/README.md) and [checks](README.md) on feat/p1-demo.
- [x] Record delegated acceptance for the controlled local demo and authorization for P2 only.

## P2 review

- [x] Validate the local contract and saved GET cases. Enforce origin, body, depth, deadline and redirect limits.
- [x] Compare normalized paths and types, persist redacted findings and verify the baseline across replays.
- [x] Test unsupported contracts, malformed data, timeout handling and P1 migration compatibility.
- [x] Correct the 3.0.3 null-type handling and unknown sibling path collisions found in independent review. Verify replay, privacy and exact contract identity.
- [ ] Mario independently reproduces the [baseline](demo/README.md) and [checks](README.md) on feat/p2-scanner.
- [ ] Record verification and owner acceptance. Obtain separate authorization before P3.
