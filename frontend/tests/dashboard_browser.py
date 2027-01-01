"""Run from the repo root with Playwright and Chromium in the test environment."""

import json
import os
from pathlib import Path
from secrets import token_urlsafe

from demo.dashboard import serve
from frontend.tests.recording import Recording
from playwright.sync_api import expect, sync_playwright

base = Path(os.environ["CONSENTGATE_SCREENSHOTS"])
base.mkdir(exist_ok=True, parents=True)
admin, subject, receiver = (token_urlsafe(32) for _ in range(3))
with (
    serve(admin, subject, receiver_credential=receiver) as port,
    sync_playwright() as pw,
):
    browser = pw.chromium.launch(executable_path=os.getenv("CONSENTGATE_CHROMIUM"))
    try:
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        recording = None
        page.set_default_timeout(7000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(f"http://127.0.0.1:{port}/")

        def btn(name):
            return page.get_by_role("button", name=name, exact=True)

        def link(name):
            return page.get_by_role("link", name=name, exact=True)

        def wait(s):
            expect(page.get_by_text(s, exact=True)).to_be_visible()

        def snap(name):
            expect(page.get_by_text("Loading…", exact=True)).to_have_count(0)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert not any(
                s in page.locator("body").inner_text()
                for s in (
                    admin,
                    subject,
                    receiver,
                    "Demo Applicant B",
                    "ABCDE0000X",
                    "Synthetic review",
                    "pending",
                    "0000000000",
                )
            )
            assert page.locator("input[type=password]:visible").count() == 0
            page.screenshot(path=str(base / (name + ".png")), full_page=True)
            if recording:
                recording.pause()
            print(name, flush=True)

        link("Consent portal").click()
        page.get_by_label("Subject credential").fill(subject)
        btn("Sign in").click()
        page.get_by_role("checkbox").first.check()
        btn("Decline").click()
        wait("Declined. No consent was granted.")
        wait("No grants yet.")
        expect(btn("Grant consent")).to_be_disabled()
        link("Overview").click()
        page.get_by_label("Admin credential").fill(admin)
        page.keyboard.press("Enter")
        wait("Sender walkthrough")
        page.route(
            "**/api/demo/state", lambda route: route.fulfill(status=503), times=1
        )
        btn("Refresh").click()
        wait("Data may be stale. Refresh before continuing.")
        btn("Refresh").click()
        expect(page.locator(".warning")).to_have_count(0)
        snap("overview")
        link("API Registry & Scans").focus()
        page.keyboard.press("Enter")
        page.get_by_label("Saved case").select_option("")
        expect(btn("Run baseline")).to_be_disabled()
        page.get_by_label("Saved case").select_option("leaky")
        btn("Run baseline").click()
        page.get_by_text("Registered contract").click()
        snap("scans")
        link("View findings →").click()
        page.get_by_label("Field path").fill("pan")
        expect(page.locator("details")).to_have_count(1)
        page.get_by_label("Field path").fill("")
        page.locator("summary").first.click()
        snap("findings")
        link("Review policy →").click()
        expect(btn("Publish policy")).to_be_disabled()
        page.get_by_role("checkbox").check()
        page.get_by_text("Version history").click()
        snap("review")
        btn("Publish policy").click()
        link("Open consent portal →").click()
        expect(btn("Grant consent")).to_be_disabled()
        page.get_by_role("checkbox").first.check()
        page.get_by_role("checkbox").last.check()
        btn("Grant consent").click()
        wait("Consent granted.")
        link("Consent Registry").click()
        wait("active")
        link("Live Transfers").click()
        btn("Try transfer").click()
        wait("HTTP 200 · Allowed")
        page.locator("summary").first.click()
        wait("Delivered 2 · Withheld 3 · Masked 0")
        assert page.locator(".result code").all_text_contents() == [
            "loan_status",
            "name",
        ]
        snap("allowed")
        btn("Test wrong purpose").click()
        wait("HTTP 403 · PURPOSE_NOT_PERMITTED")
        link("Re-scan & verify →").click()
        btn("Re-scan").click()
        wait("clean")
        expect(page.locator(".compact strong")).to_have_text(["3", "0", "0"])
        btn("Verify audit").click()
        wait("Audit verified through entry 3.")
        with page.expect_download() as exported:
            btn("Export redacted proof").click()
        evidence = json.loads(exported.value.path().read_text(encoding="utf-8"))
        assert evidence["current"] and evidence["audit"]["sequence"] == 3
        assert evidence["proof"]["status"] == "clean"
        for marker in (
            admin,
            subject,
            "Demo Applicant B",
            "ABCDE0000X",
            "Synthetic review",
        ):
            assert marker not in str(evidence)
        snap("proof")
        link("Manage consent →").click()
        btn("Revoke consent").click()
        wait("Consent revoked.")
        link("Try transfer →").click()
        btn("Try transfer").click()
        wait("HTTP 403 · CONSENT_REVOKED")
        snap("revoked")
        page.get_by_label("Outcome").select_option("deny")
        expect(page.locator("details")).to_have_count(2)
        page.get_by_label("Outcome").select_option("")
        for _ in range(2):
            btn("Try transfer").click()
            expect(page.locator("details")).to_have_count(5)
        btn("Next").click()
        wait("Page 2")
        btn("Previous").click()
        wait("Page 1")
        link("Overview").click()
        wait("Sender walkthrough complete")
        expect(page.locator(".metrics strong")).to_have_text(
            ["1", "0", "4", "6", "0", "clean"]
        )
        snap("complete")
        page.set_viewport_size({"width": 390, "height": 844})
        btn("Menu").click()
        link("Proof & Audit").click()
        expect(page.get_by_text("Historical proof", exact=False)).to_be_visible()
        snap("mobile")
        btn("Menu").click()
        link("Consent portal").click()
        btn("Sign out").click()
        page.get_by_label("Subject credential").fill(subject)
        btn("Sign in").click()
        expect(page.locator("article")).to_contain_text("revoked · Version 1")
        snap("portal")
        page.set_viewport_size({"width": 1440, "height": 1000})
        link("API Registry & Scans").click()
        btn("Run baseline").click()
        link("Overview").click()
        expect(page.locator(".steps").get_by_text("Done")).to_have_count(2)
        expect(page.locator(".metrics strong")).to_have_text(
            ["1", "3", "4", "6", "0", "Pending"]
        )
        btn("Reset demo").click()
        btn("Cancel").click()
        btn("Reset demo").click()
        btn("Start fresh session").click()
        wait("Fresh session ready. Sign in again.")
        page.get_by_label("Admin credential").fill(admin)
        btn("Sign in as admin").click()
        wait("Sender walkthrough")
        expect(page.locator(".steps").get_by_text("Done")).to_have_count(0)
        expect(page.locator(".metrics strong")).to_have_text(
            ["1", "0", "0", "0", "0", "Pending"]
        )
        link("Consent portal").click()
        page.get_by_label("Subject credential").fill(subject)
        btn("Sign in").click()
        wait("No grants yet.")
        link("Receiver workspace").click()
        page.get_by_label("Receiver credential").fill(receiver)
        btn("Sign in as receiver").click()
        link("Manifest").click()
        page.route(
            "**/api/receiver/events", lambda route: route.fulfill(status=503), times=1
        )
        btn("Refresh receiver").click()
        wait("Receiver data may be stale. Refresh before continuing.")
        expect(btn("Validate and save draft")).to_be_disabled()
        btn("Refresh receiver").click()
        expect(btn("Validate and save draft")).to_be_enabled()
        link("Overview").click()
        wait("Sender walkthrough")
        if os.getenv("CONSENTGATE_RECORD") == "1":
            recording = Recording(page, base)
            snap("start")
        link("API Registry & Scans").click()
        wait("No scans yet.")
        btn("Run baseline").click()
        link("View findings →").click()
        expect(page.locator("details")).to_have_count(3)
        page.locator("summary").first.click()
        snap("baseline")
        link("Review policy →").click()
        page.get_by_role("checkbox").check()
        snap("policy")
        btn("Publish policy").click()
        link("Open consent portal →").click()
        page.get_by_role("checkbox").first.check()
        page.get_by_role("checkbox").last.check()
        snap("consent")
        btn("Grant consent").click()
        wait("Consent granted.")
        link("Try transfer →").click()
        btn("Try transfer").click()
        wait("HTTP 200 · Allowed")
        snap("projected")
        btn("Test wrong purpose").click()
        wait("HTTP 403 · PURPOSE_NOT_PERMITTED")
        snap("purpose")
        link("API Registry & Scans").click()
        btn("Run protected scan").click()
        wait("clean")
        link("Proof & Audit").click()
        btn("Verify audit").click()
        wait("Audit verified through entry 3.")
        snap("verified")
        link("Receiver workspace").click()
        link("Manifest").click()
        for version in (1, 2):
            if version == 2:
                page.get_by_role("checkbox", name="loan_status").uncheck()
            btn("Validate and save draft").click()
            wait("Validated and saved draft.")
            expect(btn("Publish manifest")).to_be_disabled()
            page.get_by_role(
                "checkbox", name="I reviewed these required fields"
            ).check()
            btn("Publish manifest").click()
            wait(f"Published manifest v{version}.")
            snap(f"manifest-{version}")
            link("Return to sender transfers →").click()
            btn("Send to receiver").click()
            wait("accepted" if version == 1 else "quarantined")
            received = page.locator(".result code").all_text_contents()
            assert received == (["loan_status", "name"] if version == 1 else ["name"])
            if version == 1:
                link("Receiver workspace").click()
                link("Manifest").click()
        transfer_id = page.locator(".result p").last.inner_text().split()[-1]
        snap("handoff")
        btn("Test missing envelope").click()
        wait("rejected")
        expect(page.locator(".result")).to_contain_text("ENVELOPE_INVALID")
        expect(page.locator(".result")).to_contain_text("Sender HTTP 200")
        expect(page.locator(".result")).not_to_contain_text("Allowed")
        wait("No fields accepted by the receiver.")
        snap("invalid")
        btn("Test replay").click()
        wait("Second delivery rejected · REPLAY_DETECTED")
        link("View receiver receipts →").click()
        expect(page.locator("article:visible")).to_have_count(5)
        snap("incoming")
        link("Quarantine").click()
        expect(
            page.locator("article:visible").filter(has_text=transfer_id)
        ).to_contain_text("loan_status")
        quarantine = page.locator("article:visible").filter(has_text=transfer_id)
        resolve = quarantine.get_by_role("button", name="Keep withheld and resolve")
        expect(resolve).to_be_disabled()
        quarantine.get_by_label("Review note").select_option("Outside approved scope")
        resolve.click()
        wait("Review recorded. Withheld fields remain withheld.")
        expect(quarantine).to_contain_text("Kept withheld · Outside approved scope")
        snap("quarantine")
        link("Receiver audit").click()
        btn("Verify receiver audit").click()
        wait("Receiver audit verified through entry 6.")
        page.get_by_label("Status").select_option("reviewed")
        page.locator("summary:visible").click()
        expect(page.locator("details")).to_contain_text("Outside approved scope")
        with page.expect_download() as review_export:
            btn("Export receiver audit").click()
        review = json.loads(review_export.value.path().read_text(encoding="utf-8"))
        receipt = review["items"][0]["context"]["receipt"]
        assert receipt["note"] == "Outside approved scope"
        assert receipt["resolution"] == "kept_withheld" and receipt["reviewer_id"]
        snap("reviewed")
        page.get_by_label("Status").select_option("rejected")
        expect(page.locator("details")).to_have_count(2)
        with page.expect_download() as exported:
            btn("Export receiver audit").click()
        audit = json.loads(exported.value.path().read_text(encoding="utf-8"))
        assert len(audit["items"]) == 2 and audit["head"]["sequence"] == 6
        for marker in (admin, subject, receiver, "Demo Applicant B", "pending"):
            assert marker not in str(audit)
        snap("receiver-audit")
        link("Receiver overview").click()
        expect(page.locator(".metrics strong")).to_have_text(["1", "2", "2"])
        snap("receiver")
        link("Proof & Audit").click()
        btn("Verify audit").click()
        wait("Audit verified through entry 7.")
        link("Manage consent →").click()
        btn("Revoke consent").click()
        wait("Consent revoked.")
        link("Try transfer →").click()
        btn("Try transfer").click()
        wait("HTTP 403 · CONSENT_REVOKED")
        snap("withdrawn")
        link("Overview").click()
        wait("Sender walkthrough complete")
        if recording:
            snap("finished")
            recording.finish()
            recording = None
        link("API Registry & Scans").click()
        btn("Run protected scan").click()
        wait("incomplete")
        link("Proof & Audit").click()
        wait("inconclusive")
        expect(page.locator(".compact strong")).to_have_text(["0", "0", "0"])
        assert page.evaluate("localStorage.length===0 && sessionStorage.length===0")
        assert not errors, errors
        print("PASS")
    finally:
        browser.close()
