# Predecessor review

The [dpdpa repository](https://github.com/AnayGawande09/dpdpa) and ConsentGate each exposed only a main branch in GitHub branch searches. The local sibling checkout is at 8a882f5b20bb1eed9a294046f9d230268167704e, an earlier detection milestone. The review used the [roadmap revision](https://github.com/AnayGawande09/dpdpa/tree/6a44945a8762d03af06956fab08be2d85adaf155) for the newer modules. Both reviews were read-only.

## Permission and recovery

The local tree contained no license or attribution notice. At the pinned revision, GitHub returned 404 for LICENSE, LICENSE.md, LICENSE.txt, COPYING, NOTICE and pyproject.toml. The README supplied no reuse terms. The roadmap also records an absent license. Team permission and applicable terms remain unconfirmed. No predecessor code, tests, data or artwork were imported. Obtain written authorization and document the exact files, revision, terms and notices before any future import.

Slides 8 and 13 of the Team Free Fall deck describe a consent and purpose prototype. The predecessor's SCOPE.md and README describe batch analysis. Its ProcessingContext references a dataset scan and stores a consent status. Its minimization tests check categories by purpose. No subject-specific grant, withdrawal or transfer gateway was located. The prototype's denial, grant and revocation tests could not run. Request its repository, branch or archive and test instructions from the team. Verify all three behaviors before considering migration.

**Decision, 30 December 2026** — [Mario's independent review](https://chatgpt.com/space/page_bc0cc4cdc1ec819187258449b09b08be) closes recovery as intentionally skipped. The prototype was neither recovered nor tested. Implement independently from the approved requirements. Import no predecessor code, tests, data, artwork or seeded credentials. The file decisions below describe independent work only.

## File decisions

| Source at pinned revision | Decision and reason |
| --- | --- |
| app/pipeline/detection.py, tests/test_detection.py | Rewrite for scalar JSON samples. Pandas and spaCy tie the original to batch inputs. Format matches alone cannot establish validity. |
| app/pipeline/classification.py, tests/test_classification.py | Rewrite with exact aliases and evidence. Keep classification outside authorization. |
| app/pipeline/rules_engine.py, app/rules/rules.json, tests/test_data_minimization.py | Skip batch rules. Use an independent field allowlist for each partner, operation and purpose. |
| app/models/processing_context.py | Replace with versioned grants bound to a subject, partner, purpose and field scope. |
| app/pipeline/gap_detector.py | Write new explanations keyed to transfer reasons. |
| app/db.py, app/models/, alembic/ | Start fresh migrations. The dataset model has a different lifecycle. |
| app/security.py, app/routers/auth.py, tests/test_auth.py | Skip demo authentication. Tokens with subject and expiry alone lack the required role and purpose boundaries. |
| app/audit.py, app/models/audit_log.py, tests/test_audit_log.py | Replace ordinary event inserts with independently tested redaction, chaining and checkpoints. |
| app/pipeline/report_generator.py, app/routers/reports.py | Defer. Any export must use redacted evidence. |
| frontend/ | Build a separate React interface for live transfers. |
| app/routers/ingestion.py, dataset models, app/pipeline/risk_engine.py | Exclude uploads and batch risk scoring. |

The Python and npm locks enumerate third-party packages. Review distribution terms and dependency advisories before release.

## P9 dependency review

The Windows installation of the [29 Python pins](backend/requirements.txt) reported MIT, BSD variants, Apache-2.0 or BSD-2-Clause, MPL-2.0 and PSF-2.0 metadata. The [npm lock](frontend/package-lock.json) contains 210 package entries with license labels including MIT, Apache-2.0, BlueOak-1.0.0, 0BSD, BSD-2-Clause, BSD-3-Clause, ISC and MPL-2.0. This inventory covers dependency metadata. Distributing binaries requires checking the actual notices and terms for the chosen artifacts.

The browser test used a separate Playwright environment and its bundled FFmpeg executable for silent WebM encoding. The source tree includes the recording and test instructions. The optional review tools are outside the application locks. See the [test report](docs/p9/report.md) for audit scope and results.
