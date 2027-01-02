# ConsentGate | Five-minute presenter guide

Before presenting, launch the [local demo](../../README.md#run-the-local-demo). Sign in separately as admin, subject and receiver. Return to Overview. If you need a clean run, reset the workspace and sign in again. For a backup, play the [silent walkthrough](walkthrough.webm) and narrate the steps below.

| Time | What to show | What to say |
| --- | --- | --- |
| 0:00–0:40 | API Registry & Scans. Open the registered contract. | The loan partner needs a name and loan status. These are the two fields the contract declares. |
| 0:40–1:30 | Run baseline. Open Findings and expand a field. | The response also contains a phone number, a PAN field and internal notes. The scanner shows the field paths and why they need review. |
| 1:30–2:30 | Review and publish the draft. Grant both fields in the portal. Try the transfer, then test marketing. | The subject grants a specific purpose. The gateway strips the three extra fields and denies the marketing request. |
| 2:30–3:15 | Re-scan and verify the sender audit. Revoke consent and try the next transfer. | The matched replay resolved all three findings. Withdrawal now blocks the next call. |
| 3:15–4:00 | Grant both fields again. Publish a receiver manifest requiring only name. Send to receiver and compare the transfer IDs. | The sender can release both approved fields. The receiver keeps only name and records why it withheld loan status. |
| 4:00–5:00 | Show the [results](report.md) and [reviewed receipt](reviewed.png). | The local tests detected all nine planted paths across four complete cases. The classifier missed eight of 35 personal fields. Consent and the field policy determine release independently. |

For the sender-only version, stop after withdrawal and use the remaining time to open the proof, verify the chain and explain the two incomplete scan cases. The recording demonstrates the receiver before withdrawal to keep the same grant active.

## Project status for the pitch

**ConsentGate controls the fields a partner receives in a synthetic lending demo**

The sender removed all three undeclared fields in the matched replay. All six calls after withdrawal were denied. The receiver withheld loan status under its own manifest and rejected a duplicate transfer.

The 60-field classifier evaluation yielded 81.8% F1 across 50 unambiguous examples. The local gateway median was 299 ms across 24 requests, including a fresh worker process on each call. The hosted Linux median was 79 ms across 24 requests. These results describe separate synthetic runs.

Independent verification confirmed the receiver cleanup fix. All 210 backend and seven frontend tests passed on Linux, along with clean Docker Compose and two browser walkthroughs. Parth authorized integration into main after verification on 2 January 2027; no deployment or separate release tag was authorized.

[Evidence and workload](report.md) · [Demo instructions](../../demo/README.md#p8-receiver-workspace)
