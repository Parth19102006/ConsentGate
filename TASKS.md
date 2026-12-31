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
- [x] Mario independently reproduced the [baseline](demo/README.md) and [checks](README.md) at 160b73d86279522339245eb111fff93e08728bbc.
- [x] Record independent verification and close both P2 correction items in [progress](PROGRESS.md).
- [x] Record P2 acceptance and P3-only authorization under Parth's delegation to Mario.

## P3 review

- [x] Implement independent classification with four dispositions and heuristic bands.
- [x] Integrate sanitized finding evidence and verify P2 identity, storage privacy and mixed-sample behavior.
- [x] Evaluate the held-out split and document uncertainty, false positives and false negatives.
- [x] Mario independently reproduced the [evaluation](docs/evaluation.md) and [checks](README.md).
- [x] Record independent verification, delegated P3 acceptance and P4-only release.

## P4 review

- [x] Implement subject-bound grants, list, revocation, events and the portal.
- [x] Implement authenticated policy validation, drafting, publication and history.
- [x] Verify deterministic decisions and next-request denial after revocation.
- [x] Exercise role, scope and version boundaries and replay the earlier phases.
- [x] Mario independently verified the [control plane](docs/api-contract.md) and [checks](README.md) at 6b4ce560e2033f516be226a1f31cecb66011e11f.
- [x] Record acceptance and the separate P5 release under Parth's delegation.

## P5 review

- [x] Enforce fixed scope, validate and project the raw response, and recheck consent and policy before release.
- [x] Persist redacted decisions, verify the chain against a separate checkpoint and expose bounded admin reads.
- [x] Run the private process probe, in-flight and rollback tests, and P1–P4 regressions.
- [x] Correct required ancestor validation and verify the attached journal and protected-head mismatch locally.
- [x] Prepare isolated role images, restricted mounts and executable boundary probes.
- [x] Mario independently verified the corrected gateway at 90f7348e443183b87180f4a9112d58ba96690e13.
- [x] Verify partner and journal-writer filesystem denials in [Docker CI](https://github.com/Parth19102006/ConsentGate/actions/runs/52743109062).
- [x] Record delegated acceptance for the controlled topology and P6-only release.

## P6 review

- [x] Link findings to the approved case, contract, fixture, policy and audit evidence.
- [x] Require explicit publication review and verify two authorized replays with separate negative controls.
- [x] Test residual, new and inconclusive results, including mismatched identities and failed requests.
- [x] Record the verified dataset fingerprint for each observation and require equality before closure.
- [x] Check equal, unequal and missing fingerprints and legacy audit serialization locally.
- [x] Mario independently verified and accepted P6 at 56ac49b29ddfd5d1a3dc154ea03584f25a1c5211.
- [x] Record Parth's 31 December release for P7 only.

## P7 review

- [x] Connect seven admin views and the subject portal to the synthetic sender.
- [x] Exercise the complete [browser walkthrough](demo/README.md#p7-sender-dashboard), including review, grant, denied controls, proof and withdrawal.
- [x] Test role restrictions, filtering, pagination, keyboard navigation and mobile layout. Record screenshots and regression evidence.
- [x] Complete the section 6 corrections for scoped metrics, coverage, field evidence, policy preview and versions, grant history, decline and independent portal access.
- [x] Verify field counts, redacted export, historical proof, stale recovery, fresh baseline and confirmed reset with a second browser walkthrough.
- [x] Apply patched frontend dependency pins and verify both audit scopes, clean install, build and browser walkthrough.
- [ ] Mario independently verifies P7. Obtain separate authorization before any subsequent phase.
