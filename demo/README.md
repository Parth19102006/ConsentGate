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

## P1 local isolation

The runner binds an ephemeral IPv4 loopback socket and serves the raw lending app only for the duration of the run. It disables proxy headers and access logs. The service requires exactly one authorization header with the per-run scanner credential before reading any record. The partner subprocess receives only its own credential over stdin. It attempts a direct request with a forged scanner role and must receive HTTP 403 with an empty body.

The admin credential authorizes seeding. The partner credential binds to getLoan and loan_processing. A marketing request fails the scope check. A short-lived subject session resolves only subject-02. The SQLite records contain identity references, a sample grant and a draft policy. No credential is stored in the database.

This P1 topology assumes a trusted host. Local clients can reach the listener but need scanner authorization to read data. The runner and the raw service share memory. Keep the raw listener private.

## P5 private worker topology

Run `python -m demo.gateway_probe` separately from the P1 and P2 runners. P5 uses a different topology. The gateway alone listens on an ephemeral loopback port. The partner runs in a separate Python process with an isolated import path, a separate working directory, a minimal environment and only its credential on stdin. The HTTPX transport launches the private lending worker for one request over anonymous pipes. The worker uses the same fixture reader and credential check as the loopback FastAPI adapter. It opens no network listener. The fixed origin `http://lending.internal` identifies that transport and requires no DNS lookup.

The partner probe checks that the gateway has no direct raw route (404), the partner cannot read administrative events (403) and the allowed response contains only name and loan status. After revocation, a fresh partner process receives 403 with CONSENT_REVOKED. The admin verifies the two audit entries. No process receives the other roles' credentials from the probe.

This test establishes the local network boundary for the pipe-based topology. The processes share a trusted operating-system account and synthetic source files. It does not establish isolation against a privileged local user or prove container, host or production network controls. A deployment must independently verify the actual network, filesystem and checkpoint permissions.

## P5 independent boundary test

From the repository root on a host with Docker Compose v2 and Linux containers, run `python -m demo.isolation.run`. The [runner](isolation/run.py) builds the [two images](isolation/Dockerfile), creates an isolated project with a random name, and removes that project's disposable volumes on exit. Use a local test engine with access to the base image and Python packages. The [configuration](isolation/compose.yml) publishes no host ports and uses an internal network. Each runtime uses a non-root identity, a read-only root filesystem and no Linux capabilities.

| Role | Access |
| --- | --- |
| Offline provisioner | Creates fresh synthetic credentials and databases, then exits. |
| Gateway | Sender state, separate attached journal, trusted checkpoint and keys. Launches the raw worker over private pipes. |
| Partner | Client image and read-only partner credential. |
| Reviewer | Client image and read-only admin and subject credentials. |
| Journal writer | Journal volume only, with networking disabled. |

The [role probes](isolation/roles.py) attempt read and write opens on forbidden files, including the raw source, fixtures, checkpoint and signing key. A successful forbidden open fails the run. The partner checks the raw route and admin endpoints, receives the approved projection and verifies withdrawal. The reviewer verifies both entries and regrants consent. The writer deletes the second entry from the disposable journal. The reviewer and the newly authorized partner must then receive HTTP 503 with AUDIT_UNAVAILABLE. A zero exit status requires every check to pass.

The Windows rehearsal exercised the application sequence with temporary paths and loopback. Actual container permissions remain unverified. The host administrator and container engine are trusted.

Mario subsequently verified the controlled container boundary through the [GitHub Actions isolation job](https://github.com/Parth19102006/ConsentGate/actions/runs/52743109062). The local Windows rehearsal and the Docker check used different environments.

## P6 matched proof

Run `python -m demo.proof` from the repository root after installing the backend dependencies. This command creates a fresh synthetic database, separate checkpoint and temporary credentials. It runs the approved scanner against the private worker for the saved leaky case. It shows the draft and recommended strips before asking for the exact publication approval. Review the scope and enter `publish loan-v1:1` to proceed.

The demo publishes through the authenticated admin route and grants both fields through the subject route. The partner makes two real requests through the loopback gateway. The same baseline links to two distinct protected runs, each with a verified transfer ID. Both should show three resolved paths and no remaining or new discrepancies. Marketing and withdrawal are tested separately. Expect PURPOSE_NOT_PERMITTED and CONSENT_REVOKED and a verified audit sequence of four.

The CLI prints the redacted summaries. Temporary stores are removed on exit. Run IDs, pseudonyms, transfer IDs and timestamps vary. The case and the three resolved paths should agree across replays. These results cover the authorized synthetic scenario only.

## P7 sender dashboard

Build the frontend with `npm run build` in frontend/ after `npm ci`. From the repository root with the backend environment active, run `python -m demo.dashboard`. At the three masked prompts enter distinct fresh admin, subject and receiver credentials generated by a password manager or `secrets.token_urlsafe(32)`. Keep them available for the browser sign-ins. Open the printed loopback address. The launcher handles migration, provisioning, the private worker and the checkpoint. Press Enter in the launcher after the presentation to remove the temporary data. Restart for a fresh run.

1. Sign in as admin and use the [Overview](../docs/p7/overview.png) walkthrough. To start again, select **Reset demo** in Demo Studio and confirm **Start fresh session**. Both roles sign in again using the original credentials. The launcher permits three resets and holds the retired workspaces until it exits. In [API Registry & Scans](../docs/p7/scans.png) select the approved OpenAPI version and leaky case, then **Run baseline**. Open [Findings](../docs/p7/findings.png) and expand the evidence.
2. In [Policies](../docs/p7/review.png) review the required fields and default strips. Check the review box and publish the displayed version.
3. Open the consent portal and sign in with the subject credential. This works independently of admin sign-in. **Decline** clears the selection without creating a grant. Select both fields, choose the duration and grant consent. Check the grant in Consent Registry.
4. In Live Transfers select **Try transfer**. The [allowed result](../docs/p7/allowed.png) lists only the delivered field names. Select **Test wrong purpose** and check for HTTP 403 with PURPOSE_NOT_PERMITTED.
5. In Proof & Audit select **Re-scan** and **Verify audit**. The [matched proof](../docs/p7/proof.png) should show three resolved, zero persistent and zero new findings. Expand the evidence to compare fingerprints and identify the audited transfer. **Export redacted proof** downloads the comparison, coverage and linked recent audit entry as JSON.
6. In the portal revoke the grant. Select **Try transfer** again and check the [denial](../docs/p7/revoked.png) for HTTP 403 with CONSENT_REVOKED. The [completed overview](../docs/p7/complete.png) retains the historical proof. The active grant count should be zero.

The [browser check](../frontend/tests/dashboard_browser.py) uses optional Python Playwright and Chromium in a separate test environment. Set CONSENTGATE_SCREENSHOTS to an empty output directory outside the checkout. Set CONSENTGATE_CHROMIUM to the Chromium executable if needed. From the root run `python -m frontend.tests.dashboard_browser` with the built frontend. The test starts its own server, uses fresh credentials and captures desktop and mobile views. It adds two extra denied requests after the walkthrough to test pagination.

The dashboard uses a single operator and the saved leaky case. The latest 100 verified events drive the overview. Withheld counts include stripped paths across transfers. A denial records zero delivered fields and no field decisions. The time series groups events by active local minute. Live Transfers and Proof & Audit poll the current page every ten seconds. Refresh retrieves current grant and scan state. The demo keeps its latest proof in memory. A new baseline clears the current comparison and starts tracking subsequent grant versions and transfers. The standard API and standalone subject portal remain available through the original setup.

## P8 receiver workspace

Perform these steps after the sender proof and before withdrawing consent. The browser check runs the receiver sequence during the second sender walkthrough.

1. Open **Receiver workspace** and sign in with the separate receiver credential. In **Manifest**, select both fields, validate and save the draft, review the fields and publish [version 1](../docs/p8/manifest-1.png).
2. Return to **Live Transfers** and select **Send to receiver**. Check that the receiver accepts both names. Return to **Manifest**, deselect loan_status, then validate, save, review and publish [version 2](../docs/p8/manifest-2.png).
3. Send again. The [handoff](../docs/p8/handoff.png) should report quarantine and show only name. Compare the sender transfer ID with the [receiver receipt](../docs/p8/incoming.png).
4. Select **Test missing envelope** and **Test replay**. The first rejects an unsigned transfer. The second generates a fresh transfer, delivers it twice and rejects the duplicate. The sender HTTP status describes the handoff. Check the receiver outcome separately. In [Quarantine](../docs/p8/quarantine.png) select a review note for the original mismatch and choose **Keep withheld and resolve**. The [review event](../docs/p8/reviewed.png) records the reason, disposition, pseudonymous reviewer and original event ID. The filtered audit export includes these fields.
5. Verify the [receiver audit](../docs/p8/receiver-audit.png), filter by status and export the redacted JSON. The [receiver overview](../docs/p8/receiver.png) should show one accepted, two quarantined and two rejected attempts. Verify the sender chain separately in **Proof & Audit**. With the exact sequence above, the receiver has six entries including review and the sender has seven transfers before withdrawal. Continue with sender step 6.

The demo launcher alone enables the receiver. Reset starts a fresh receiver workspace and invalidates its old session. The receiver validates a single sender, destination, operation, route and purpose. It permits only the two declared string paths. A missing required field or invalid type rejects the transfer. Unexpected fields within the signed projection are withheld. The synthetic consumer receives only the approved projection in memory. The dashboard receives metadata only.

The envelope uses independent HMAC-SHA-256 domains for canonical payload and metadata with one dedicated exchange key. It expires after 30 seconds. Both parties can sign with the shared key, so it offers no non-repudiation. The receiver has a separate database and authenticated checkpoint. It fails closed at 256 unexpired replay claims or 512 audit entries. The demo assumes a trusted local host and a shared clock. The worker uses private pipes and has no listening socket. No AI service is required.
