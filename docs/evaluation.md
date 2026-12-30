# P3 synthetic classification evaluation

**Build** `7f7aa20c1a02595e1a3426cf34e15f1e883a883e` · **Classifier** `rules-1.0.0` · **Environment** Windows 11 x64, Python 3.14.3, AMD Ryzen 7 7445HS, 12 logical processors.

From the repository root with the backend environment active, run `python -m demo.evaluate`. The command prints aggregate metrics, fixture IDs for errors and the SHA-256 of the exact held-out file bytes. It makes no network requests. The scanner reads only authorized staging responses. Evaluation fixtures stay separate from the scanner and rules.

## Dataset and scoring

The 72 synthetic examples are split into [36 development cases](../demo/fixtures/classification/development.json) and [36 held-out cases](../demo/fixtures/classification/heldout.json). Each row has an ID, field label, JSON sample, expected privacy class and category. Tests check unique IDs and disjoint label/value pairs. The held-out split contains 20 personal, 10 non-personal and 6 ambiguous examples. The examples are hand-authored for this demonstration. They provide limited coverage of real-world variation.

The held-out file is pinned by the build above. Its LF SHA-256 is `dcf4312de724340bfee54b61108ed17b2b8eaefdb32665f91dd02583d94d4b8e`. The clean Windows export with CRLF produced `f4ff9f7537aa7f33bef52c351fcfe9153f419ee15691b8758a881d783ed275bc`. Both produced identical metrics.

For the binary metrics, personal and likely_personal count as positive. Unknown counts as a missed detection on personal examples and a non-positive on non-personal examples. Unknown is also reported separately. Ambiguous examples are excluded from the binary denominators. All six were classified unknown in the final run. After the first evaluation, a regression fix prevented an invalid standalone checksum from being mistaken for an embedded pattern. This changed one ambiguous prediction and left the binary counts unchanged. The final result uses the same held-out split and has had exposure to that error.

| Metric | Observed |
| --- | --- |
| Precision | 17 / 20 = 85% |
| Recall | 17 / 20 = 85% |
| F1 | 34 / 40 = 85% |
| Confusion counts | 17 TP, 3 FP, 3 FN, 7 TN |
| Unknown predictions | 11 / 36, including 3 personal, 2 non-personal and 6 ambiguous |

## Errors and uncertainty by expected category

Unknown and likely-personal columns include the ambiguous cases. A prediction may contribute to both an uncertainty column and a binary error count.

| Category | Total | TP | FP | FN | TN | Unknown | Likely personal |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Name | 2 | 1 | 0 | 1 | 0 | 1 | 1 |
| Email | 2 | 2 | 0 | 0 | 0 | 0 | 1 |
| Phone | 3 | 2 | 0 | 0 | 0 | 1 | 1 |
| PAN-like | 2 | 2 | 0 | 0 | 0 | 0 | 1 |
| Aadhaar-like | 2 | 1 | 0 | 0 | 0 | 1 | 0 |
| IP | 2 | 2 | 0 | 0 | 0 | 0 | 1 |
| Address | 2 | 1 | 0 | 1 | 0 | 1 | 1 |
| Date of birth | 3 | 2 | 0 | 0 | 0 | 1 | 0 |
| Financial | 2 | 2 | 0 | 0 | 0 | 0 | 1 |
| Identifier | 2 | 1 | 0 | 0 | 0 | 1 | 1 |
| Free text | 3 | 1 | 0 | 1 | 0 | 2 | 1 |
| Business | 10 | 0 | 3 | 0 | 7 | 2 | 3 |
| Unknown | 1 | 0 | 0 | 0 | 0 | 1 | 0 |

False negatives H02, H13 and H20 were a beneficiary name, a delivery location and a narrative note. Each lacked a recognized label or format signal and remained unknown. False positives H25, H26 and H27 were a phone-like order reference, a PAN-like catalogue code and a company mailbox. All three were likely_personal. The 17 true positives matched their expected categories.

## Interpretation

The [classifier](../backend/app/core/classification.py) uses exact aliases and local signals. A matching label and format give high heuristic confidence. Label-only, pattern-only or conflicting evidence can give medium confidence. Unknown and inconsistent observations carry low confidence. These bands express rule strength, without calibrated probabilities. A format or checksum match can occur in unrelated data. The Verhoeff check is local and cannot verify issuance or ownership. [UIDAI checksum guidance](https://uidai.gov.in/images/resource/CompendiumMay2020Updated.pdf#page=99)

The scanner stores the classifier revision and fixed evidence metadata for completed comparisons. It retains no preview, raw sample or original unapproved name. Distinct unknown keys follow the P2 redaction scope. Different observations at a shared array path can yield mixed evidence and an unknown assessment. Classification informs review only. The field policy and current consent must independently authorize a future transfer.
