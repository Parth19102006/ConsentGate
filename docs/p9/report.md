# ConsentGate release evaluation

The local sender and receiver completed the synthetic lending workflow. The scanner found all nine planted paths in the four comparable cases. The gateway removed all three undeclared fields in the matched proof. The receiver then withheld one additional field under its own manifest. Mario independently verified the corrected build, including the Linux receiver regression and clean Compose. Parth authorized main integration on 2 January 2027 after independent verification; deployment and any separate release tag are not authorized.

## Reproduce the measurements

The measured build is `c267db248ef032e9367bbaa6bdaa1f779882ac0a`. From the repository root, run `python -m demo.measure` with the pinned backend environment. The script provisions fresh synthetic credentials and databases, opens transient loopback services and returns aggregate JSON. The [result file](measurements.json) adds the exact source commit and processor. The [measurement code](../../demo/measure.py) records the data revision, exact byte digests, platform and sample sizes. Windows line endings can change the digests.

The run used Windows 11 build 26300, Python 3.14.3, an AMD Ryzen 7 7445HS with 12 logical processors, Node 24.15.0 and npm 11.12.1. The fixture revision was 1.0.0. These results describe one local run under a fixed workload.

## Discovery and coverage

The [ground truth](../../demo/fixtures/baseline.json) lists planted paths independently of the scanner output. The unit of comparison is a unique case and structured path. Arrays use a null segment for the element. Four of six cases completed. The two incomplete cases remain visible and are excluded from precision and recall.

| Saved case | Planted paths | Found paths | Finding rows | Outcome |
| --- | ---: | ---: | ---: | --- |
| Clean | 0 | 0 | 0 | Clean |
| Leaky | 3 | 3 | 3 | Findings |
| Nested | 3 | 3 | 3 | Findings |
| Array | 3 | 3 | 4 | Findings |
| Malformed | — | — | — | Incomplete, invalid JSON |
| Error | — | — | — | Incomplete, HTTP 503 |

The array balance path appeared with integer and null values, so it generated two rows. Precision was 9/9 and recall was 9/9, with 0 false positives and 0 false negatives. Completed coverage was 4/6 cases for one GET operation. The scanner covers a bounded OpenAPI subset. Unsupported or failed comparisons cannot establish a clean result.

## Classification

The [release set](../../demo/fixtures/classification/release.json) contains 60 independently labeled synthetic fields. The [split test](../../backend/tests/test_classification.py) verifies unique IDs and disjoint label/value pairs across the release set and the 72 earlier examples. Two overlapping business examples were replaced during split validation. The rules stayed fixed. The release labels are hand-authored and share some format patterns with earlier cases. They do not establish real-world accuracy.

Personal and likely personal count as positive. Unknown counts as a missed detection for personal examples. The ten ambiguous cases are excluded from binary scoring. All ten returned unknown. The remaining 50 examples yielded 27 true positives, 4 false positives, 8 false negatives and 11 true negatives.

| Metric | Result |
| --- | ---: |
| Precision | 27/31 = 87.1% |
| Recall | 27/35 = 77.1% |
| F1 | 54/66 = 81.8% |
| Unknown predictions | 23/60 |
| Correct category among true positives | 27/27 |

| Expected category | Total | TP | FP | FN | TN | Unknown |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Name | 5 | 2 | 0 | 3 | 0 | 3 |
| Address | 3 | 1 | 0 | 2 | 0 | 2 |
| Date of birth | 4 | 2 | 0 | 1 | 0 | 2 |
| Identifier | 4 | 2 | 0 | 1 | 0 | 2 |
| Free text | 3 | 1 | 0 | 1 | 0 | 2 |
| Email | 4 | 4 | 0 | 0 | 0 | 0 |
| Phone | 5 | 4 | 0 | 0 | 0 | 1 |
| PAN-like | 4 | 3 | 0 | 0 | 0 | 1 |
| Aadhaar-like | 2 | 2 | 0 | 0 | 0 | 0 |
| IP | 3 | 3 | 0 | 0 | 0 | 0 |
| Financial | 4 | 3 | 0 | 0 | 0 | 1 |
| Business | 15 | 0 | 4 | 0 | 11 | 5 |
| Unknown | 4 | 0 | 0 | 0 | 0 | 4 |

Names and locations accounted for five misses. The four false positives came from business identifiers and shared contact or network fields. The [aggregate data](measurements.json) lists each error ID. The [earlier evaluation](../evaluation.md) used a different split. The gateway checks current consent and explicit field rules independently of classification.

## Enforcement, proof and integrity

| Check | Observed result |
| --- | --- |
| Authorized sender responses | 32/32 permitted. All contained only the two approved field names. |
| Field actions | 63 allowed, 1 masked, 96 stripped. All 96 expected strips occurred across 32 responses. |
| Denials | 10/10 expected denials. One each for missing consent, unpublished policy, wrong purpose and wrong subject. Six followed revocation. |
| Revocation | 6/6 denied after commit, including the attempted protected re-scan. A separate in-flight regression pauses upstream retrieval and commits withdrawal before the final decision. |
| Closure | 3/3 resolved in the leaky case, zero persistent and zero new. The denied re-scan was inconclusive. |
| Receiver | 1 accepted, 2 quarantined, 2 rejected across 5 attempts. Both unexpected loan-status fields were withheld. The missing envelope and duplicate were rejected. |
| Independent chains | Sender 42/42 entries and receiver 5/5 verified. Four authenticated receiver attempts linked to sender transfer IDs. The missing envelope carried no trusted correlation. |

The live run includes warm-ups, the timing workload, one matched proof, four handoff requests and one masked response. The browser separately exercises a quarantine review and verifies its own two chains. The [gateway tests](../../backend/tests/test_gateway.py) cover six audit mutations and three in-flight state changes. The [receiver tests](../../backend/tests/test_receiver.py) check independent manifest rules, envelope validity, bounded failure recovery, role separation and an altered audit. These checks assume the checkpoint and keys remain trustworthy.

## Runtime

There were two warm-up pairs followed by 24 measured pairs, one request at a time. The script alternated request order. It used persistent HTTP clients, the same synthetic leaky record and monotonic wall-clock timing through response validation. The direct request used the authorized scanner against the local staging listener. The gateway request used the authorized partner, a new private worker process per call, projection, mandatory audit and envelope generation. Receiver processing falls outside the timed path.

| Path | Median | p95 | Requests/s |
| --- | ---: | ---: | ---: |
| Direct | 2.538 ms | 3.350 ms | 380.709 |
| Gateway | 298.884 ms | 372.605 ms | 3.199 |
| Paired increase | 296.518 ms | 369.458 ms | — |

The median uses the midpoint for even sample counts. The p95 uses the nearest rank, observation 23 of 24 after sorting. The increase is computed per pair before taking percentiles. Throughput divides 24 by the total time for each path. The comparison includes worker startup and differing upstream transports. It does not isolate policy execution time or establish a production capacity target.

### Earlier build and correction

The first measurement at `4989c3c8c77d6a8158d4ce95db23d6ad86e90fd6` used the same 24 pairs and two warm-up pairs. Its direct median/p95 were 2.108/2.872 ms and its gateway median/p95 were 1,503.229/1,558.785 ms. Throughput was 452.359 and 0.675 requests/s respectively. The paired increase was 1,501.117/1,556.137 ms.

One recording attempt returned HTTP 502 during the handoff. A separate fresh-archive smoke run failed the gateway projection assertion during timing. The 502 released no fields. The original worker loaded FastAPI and HTTPX for every request. The corrected worker calls the [shared fixture reader](../../demo/loan_data.py) directly over the private pipe. The three-second deadline remains in force. The [adapter regression](../../backend/tests/test_demo.py) compares status and response bytes across all six saved cases and checks a missing credential. The smoke test runs one direct and one protected request before the rest of its workflow. The benchmark runs separately. The measured improvement is specific to these runs.

### Hosted measurements and regression

Mario reported the [hosted P9 results](https://github.com/Parth19102006/ConsentGate/actions/runs/53252132849) for QA commit `5dcd6a822de5dd8cb26aba084b26601d00b42129`. It added only a workflow to local release `4784e1291bf2bc7c8e4f41beb66c53b69598e80d`. The clean no-cache Compose build, integrated smoke, isolated sender roles, dependency audits and two browser walkthroughs passed. The hosted synthetic counts and classifier score matched the Windows run. With one client and 24 measured pairs, gateway p50/p95 were 78.534/99.814 ms. The paired increase was 57.086/98.293 ms. These timings describe that hosted run and establish no capacity target.

The separate [full regression](https://github.com/Parth19102006/ConsentGate/actions/runs/53252132633/job/164911609962) passed frontend tests, lint, types and migration. The Linux Python 3.14.11 backend passed 208 tests and failed one. In `test_receiver_worker_shutdown_and_restart`, a killed worker caused a broken pipe during flush. A second broken pipe during stdin close interrupted cleanup before the bridge cleared its process reference.

The correction detaches the worker before cleanup, waits for exit and closes both streams even when stdin close fails. Only the secondary broken pipe during abort is handled as part of the failed call. A genuine unexpected exit during ordinary shutdown still raises an error. The [receiver tests](../../backend/tests/test_receiver.py) exercise three kill, timeout, restart and cleanup cycles with a deterministic close failure, repeated cleanup and the original HTTP 503 checks.

### Corrected build

Mario independently verified source `73e0c2f5085932d740401625e69bc2ccb0f9a5a5`. Parth authorized the test-only branch `qa/p9-compose-73e0c2f` at `49a4671cb8562a93ea5f2875087ed21db5dd7eb8`. Its only change from the direct parent was `.github/workflows/p9-quality.yml`.

- The [full regression](https://github.com/Parth19102006/ConsentGate/actions/runs/53255661001) passed 210/210 backend tests on Linux Python 3.14.11 and 7/7 frontend tests. Ruff lint and format, strict Pyright, migration, build and pip check passed. The prior broken-pipe failure is closed.
- The [P9 quality run](https://github.com/Parth19102006/ConsentGate/actions/runs/53255661083) verified the exact parent, a clean no-cache Docker Compose build, integrated smoke, isolated sender allow, revoke and block checks, and checkpoint tamper detection. Locked installs and audits reported zero known vulnerabilities. Two Chromium walkthroughs, fresh smoke and synthetic measurements passed.
- The independent Windows archive passed 5/5 receiver tests and 210/210 backend tests with installed dependencies that were only partially pinned.

The corrected hosted run reproduced nine unique true positives with zero false positives and zero false negatives across four complete cases. Two cases were incomplete. Classification yielded 27 true positives, four false positives, eight false negatives and 11 true negatives. Precision was 0.87097, recall 0.77143 and F1 0.81818. All ten ambiguous examples returned unknown.

The sender permitted 32 requests and denied ten, including six after withdrawal. Field decisions included 63 allows, one mask and 96 strips. The proof resolved 3/3 findings and one denied comparison was inconclusive. The receiver accepted one attempt, quarantined two and rejected two, withholding two paths. Both audit chains verified through 42 sender and five receiver entries.

Linux timing used one client, two warm-up pairs and 24 measured pairs. Direct p50/p95 were 21.547/42.113 ms. Gateway p50/p95 were 79.106/110.334 ms at 12.628 requests/s. The paired increase was 57.622/108.555 ms. These synthetic measurements establish neither production capacity nor regulatory compliance.

## Release checks

| Check | Result |
| --- | --- |
| Fresh Windows archive | Clean npm install and production build. The local smoke test passed startup, health, role checks, reset, sender and receiver flow. |
| Backend | The original Windows build passed 209/209. The receiver correction passed 210/210 pytest cases. Ruff lint and formatting, strict Pyright, Alembic upgrade and pip check passed. |
| Frontend | 7/7 Vitest cases. ESLint, TypeScript and Vite passed. |
| Dependency review | All 29 Python pins installed in a separate virtual environment. pip-audit 2.10.1 reported no known vulnerabilities in the pinned requirements. npm ci, npm audit and npm audit --omit=dev reported zero vulnerabilities. |
| Browser | The [Chromium test](../../frontend/tests/dashboard_browser.py) passed again on the corrected Windows export. It exercised sender first, reset, then sender and receiver together. It checked keyboard navigation, mobile layout, isolated role sessions, stale recovery, proof and audit downloads. |
| Containers | The corrected source passed [hosted clean Compose and isolation](https://github.com/Parth19102006/ConsentGate/actions/runs/53255661083). Docker and WSL are unavailable locally. |

The [scanner tests](../../backend/tests/test_scanner.py) cover schema variations, scope, errors and bounds. [Classifier tests](../../backend/tests/test_classification.py) cover aliases, format signals and sanitized evidence. [Control tests](../../backend/tests/test_control.py) cover grants, expiry, revocation, role restrictions and absence of demo routes on the standard API. [Gateway tests](../../backend/tests/test_gateway.py) cover recursive projection, masking, unauthorized requests, malformed upstream responses, concurrency, failed writes and chain integrity. [Proof tests](../../backend/tests/test_proof.py) check comparison identity, missing evidence, failure states and residual findings. [Receiver tests](../../backend/tests/test_receiver.py) cover scope, replay, review, privacy and cleanup.

The browser checked page text and visible credential inputs before capture. It checked the exported proof and receiver evidence for synthetic markers. The regression suite checked logged markers, error responses, stored evidence and raw quarantine exclusion. The measurement run also checked sender and receiver metadata against synthetic samples and the generated credentials. A tracked-file scan found no common private-key, credential literal or token patterns. These are targeted checks. The fixtures and test expectations intentionally contain synthetic inputs. No AI service participated.

## Reproduce the release checks

Start with the [locked setup](../../README.md#run-the-local-demo). Run `python -m demo.release.smoke` from the root after building the frontend. The smoke checks launch fresh temporary workspaces and use a small functional workload. Use `python -m demo.measure` for the separate benchmark. Run the [regression commands](../../README.md#verify-the-build) from the designated directories. The dependency audit used `python -m pip_audit -r backend/requirements.txt --no-deps --disable-pip` in a separate tooling environment and `npm audit` and `npm audit --omit=dev` in frontend/.

On an authorized Linux Docker host with Compose v2, run these commands from the repository root. The build needs package and base-image access. The smoke container uses loopback only, no published ports and temporary storage. This test exercises the integrated application. The [separate sender isolation test](../../demo/isolation/run.py) checks the restricted role topology. The earlier P5 isolation result applies to that earlier build.

```sh
docker compose -f demo/release/compose.yml config --quiet
docker compose -f demo/release/compose.yml build --no-cache smoke
docker compose -f demo/release/compose.yml run --rm --no-deps smoke
python -m demo.isolation.run
```

## Demo evidence

[Baseline](baseline.png) · [Projected fields](projected.png) · [Proof](verified.png) · [Receiver handoff](handoff.png) · [Review](reviewed.png) · [Withdrawal](withdrawn.png) · [Mobile proof](mobile.png) · [Silent recording](walkthrough.webm)

The corrected build produced a 138.75-second WebM with a single VP9 video stream at 1440 × 1000 and 8 fps. Chromium playback and sample frames at 2, 65, 101 and 134 seconds verified the overview, manifest, quarantine and completed walkthrough. The recording ends at the completed overview. The subsequent automated denied re-scan check encountered a stale-data warning in that run. Two fresh browser reruns completed the check with an inconclusive result and zero resolved paths. The cause of that intermittent warning remains unconfirmed.

Run `python -m frontend.tests.dashboard_browser` from the root with Playwright and Chromium available in a separate test environment. Set `CONSENTGATE_SCREENSHOTS` to a fresh output directory and optionally set `CONSENTGATE_CHROMIUM` to the installed executable. Set `CONSENTGATE_RECORD=1` to capture the second session after sign-in. The script uses a real Chromium screencast and holds important results on screen for reading. Encode the resulting MJPEG stream with FFmpeg from the output directory.

```sh
ffmpeg -f image2pipe -framerate 8 -vcodec mjpeg -i walkthrough.mjpeg -an -c:v libvpx-vp9 -crf 33 -b:v 0 -cpu-used 6 -threads 4 -pix_fmt yuv420p walkthrough.webm
```

The [presenter guide](pitch.md) includes a sender-only fallback and project-status copy. The integrated demo assumes a trusted host, a shared clock, a single instance and synthetic fixtures. The [threat model](../threat-model.md) covers storage, audit and isolation limits.
