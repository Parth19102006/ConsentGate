"""Run from the repo root with Playwright and Chromium in the test environment."""

import os
from pathlib import Path
from secrets import token_urlsafe

from demo.dashboard import serve
from playwright.sync_api import expect, sync_playwright

base = Path(os.environ["CONSENTGATE_SCREENSHOTS"])
base.mkdir(exist_ok=True, parents=True)
admin, subject = token_urlsafe(32), token_urlsafe(32)
with serve(admin, subject) as port, sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CONSENTGATE_CHROMIUM"))
    try:
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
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
                    "Demo Applicant B",
                    "ABCDE0000X",
                    "Synthetic review",
                )
            )
            page.screenshot(path=str(base / (name + ".png")), full_page=True)
            print(name, flush=True)

        page.get_by_label("Admin credential").fill(admin)
        page.keyboard.press("Enter")
        wait("Sender walkthrough")
        snap("overview")
        link("API Registry & Scans").focus()
        page.keyboard.press("Enter")
        btn("Run baseline").click()
        link("View findings →").click()
        page.locator("summary").first.click()
        snap("findings")
        link("Review policy →").click()
        expect(btn("Publish policy")).to_be_disabled()
        page.get_by_role("checkbox").check()
        snap("review")
        btn("Publish policy").click()
        link("Open consent portal →").click()
        page.get_by_label("Subject credential").fill(subject)
        btn("Sign in").click()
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
        expect(
            page.locator(".stack .card").last.locator(".rule").first
        ).to_contain_text("CONSENT REVOKED")
        snap("complete")
        page.set_viewport_size({"width": 390, "height": 844})
        btn("Menu").click()
        link("Proof & Audit").click()
        snap("mobile")
        btn("Menu").click()
        link("Consent portal").click()
        btn("Sign out").click()
        page.get_by_label("Subject credential").fill(subject)
        btn("Sign in").click()
        expect(page.locator("article")).to_contain_text("revoked · Version 1")
        snap("portal")
        assert page.evaluate("localStorage.length===0 && sessionStorage.length===0")
        assert not errors, errors
        print("PASS")
    finally:
        browser.close()
