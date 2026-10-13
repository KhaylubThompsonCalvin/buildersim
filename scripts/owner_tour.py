"""Manors.ai Owner Tour: a guided, watchable walkthrough of the product.

Opens a VISIBLE browser and walks through the application slowly enough to
watch, narrating each step in the console. It runs against its own
isolated, freshly seeded tour database: your development data is never
touched, and every run is deterministic and labeled DEMO/TRAINING DATA.

Usage (from the repository root):

    .venv\\Scripts\\python scripts\\owner_tour.py
    .venv\\Scripts\\python scripts\\owner_tour.py --section 5
    .venv\\Scripts\\python scripts\\owner_tour.py --pause
    .venv\\Scripts\\python scripts\\owner_tour.py --slow-mo 900
    .venv\\Scripts\\python scripts\\owner_tour.py --headless   (self-check)

Flags:
    --section N     run only section N (1..17)
    --pause         wait for Enter between sections
    --slow-mo MS    delay per browser action (default 600, headed)
    --headless      no visible browser (used by the automated self-check)
    --port PORT     server port (default 5099)

This is a demonstration harness, NOT the automated acceptance suite; the
real proofs live in tests/ (see docs/owner/owner-tour-test-map.md).
"""
from __future__ import annotations

import argparse
import atexit
import json
import os
import pathlib
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

TOUR_DIR = REPO / "instance" / "owner_tour"
TOUR_DB = TOUR_DIR / "tour.sqlite"
ADMIN_EMAIL = "owner-tour@manors.local"
CUSTOMER_EMAIL = "tour-customer@manors.local"
CUSTOMER_PASSWORD = "tour-customer-pass-1"

SECTIONS: dict[int, str] = {}


def section(number: int, title: str):
    def wrap(fn):
        fn.tour_number = number
        fn.tour_title = title
        SECTIONS[number] = title
        return fn
    return wrap


def say(text: str) -> None:
    print(f"  {text}")


def headline(number: int, title: str) -> None:
    print(f"\n{'=' * 62}\nSECTION {number}: {title}\n{'=' * 62}")


class Tour:
    def __init__(self, page, base: str, admin_password: str,
                 pause: bool) -> None:
        self.page = page
        self.base = base
        self.admin_password = admin_password
        self.pause = pause
        self.invite_link: str | None = None
        self.job_slug: str | None = None

    # -- helpers --------------------------------------------------------------

    def goto(self, path: str) -> None:
        self.page.goto(self.base + path)
        self.page.wait_for_load_state()

    def login_admin(self) -> None:
        self.goto("/auth/login")
        if "/auth/login" not in self.page.url:
            self.page.click("button:has-text('Log out')")
            self.page.wait_for_url(re.compile("login"))
        self.page.fill("input[name=email]", ADMIN_EMAIL)
        self.page.fill("input[name=password]", self.admin_password)
        self.page.click("button:has-text('Log in')")
        self.page.wait_for_load_state()

    def login_customer(self) -> None:
        self.goto("/auth/login")
        if "/auth/login" not in self.page.url:
            self.page.click("button:has-text('Log out')")
            self.page.wait_for_url(re.compile("login"))
        self.page.fill("input[name=email]", CUSTOMER_EMAIL)
        self.page.fill("input[name=password]", CUSTOMER_PASSWORD)
        self.page.click("button:has-text('Log in')")
        self.page.wait_for_load_state()

    # -- sections -------------------------------------------------------------

    @section(1, "Admin login")
    def s01(self) -> None:
        say("This is YOUR application shell: the ribbon marks demo data,")
        say("the tab bar is the contractor navigation, Admin is the office.")
        self.login_admin()
        assert "Kitchen remodel" in self.page.content()
        say("Logged in. The dashboard shows jobs needing attention first:")
        say("gaps and cost-only jobs surface before anything else.")

    @section(2, "Database")
    def s02(self) -> None:
        self.login_admin()
        self.goto("/admin/database")
        body = self.page.content()
        assert "bid_revisions" in body
        say("Migration current vs head: matching means the database shape")
        say("matches the code. Every table is listed with its purpose and")
        say("row count; Browse is read-only and never shows secrets.")
        self.page.click("a[href*='/admin/database/jobs']")
        self.page.wait_for_load_state()
        say("The jobs table, straight from SQLite, safely.")

    @section(3, "Users and invitations")
    def s03(self) -> None:
        self.login_admin()
        self.goto("/admin/users")
        say(f"Inviting {CUSTOMER_EMAIL} as an end user...")
        self.page.fill("input[name=email]", CUSTOMER_EMAIL)
        self.page.select_option("select[name=role]", "end_user")
        self.page.click("button:has-text('Invite')")
        self.page.wait_for_url(re.compile("/admin/users/"))
        say("Invitation created. In development, email lands in the outbox:")
        self.goto("/admin/outbox")
        match = re.search(r"/auth/accept/[A-Za-z0-9_\-]+", self.page.content())
        assert match, "invitation link not found in outbox"
        self.invite_link = match.group(0)
        say("There is the single-use verification link. Opening it as the")
        say("customer, setting a password (this verifies their email):")
        self.goto(self.invite_link)
        self.page.fill("input[name=password]", CUSTOMER_PASSWORD)
        self.page.fill("input[name=confirm]", CUSTOMER_PASSWORD)
        self.page.click("button:has-text('Save password')")
        self.page.wait_for_url(re.compile("/portal"))
        say("Account active; the customer sees their (empty) portal.")
        say("Back as admin: disable, then reactivate, to see the controls.")
        self.login_admin()
        self.goto("/admin/users")
        self.page.click(f"a:has-text('{CUSTOMER_EMAIL}')")
        self.page.wait_for_load_state()
        self.page.click("button:has-text('Disable account')")
        self.page.wait_for_load_state()
        self.page.click("button:has-text('Reactivate')")
        self.page.wait_for_load_state()
        say("Disable kills their sessions instantly; reactivate restores.")

    @section(4, "Create a job and assign the customer")
    def s04(self) -> None:
        self.login_admin()
        self.goto("/jobs/new")
        self.page.fill("input[name=name]", "Owner tour build")
        self.page.fill("input[name=client]", "Tour Customer")
        self.page.fill("input[name=site_zip]", "97201")
        self.page.click("form.card button[type=submit]")
        self.page.wait_for_url(re.compile("measure"))
        self.job_slug = self.page.url.split("/jobs/")[1].split("/")[0]
        say(f"Job created ({self.job_slug}); it drops you straight into")
        say("measuring, because that is where every estimate starts.")
        self.goto("/admin/users")
        self.page.click(f"a:has-text('{CUSTOMER_EMAIL}')")
        self.page.wait_for_load_state()
        self.page.select_option(
            "form[action*='assign-job'] select[name=job]", self.job_slug)
        self.page.click("button:has-text('Assign job')")
        self.page.wait_for_load_state()
        say("The customer now owns this job in their portal.")

    @section(5, "Measurements and the trust gate")
    def s05(self) -> None:
        self.login_admin()
        slug = self._need_job()
        self.goto(f"/jobs/{slug}/measure/")
        say("The provider strip: every way a measurement can enter.")
        say("Manual entry first: you are the source, so it lands confirmed.")
        if self.page.locator("button:has-text('Add by hand')").count():
            self.page.click("button:has-text('Add by hand')")
        else:
            self.page.click("text=Enter measurements by hand")
        self.page.wait_for_selector("#stage input[name=label]")
        say("A note that is not part of the estimate: choose 'Something else'.")
        if self.page.locator("#stage select[name=key]").count():
            self.page.select_option("#stage select[name=key]", "")
        self.page.fill("#stage input[name=label]", "Garage opening width")
        self.page.fill("#stage input[name=value]", "9.5")
        self.page.click("button:has-text('Add measurement')")
        self.page.wait_for_selector(
            ".measurement:has-text('Garage opening width')")
        say("Now the simulated scan (labeled SIMULATED; a stand-in until")
        say("real capture hardware ships). Results arrive UNVERIFIED:")
        self.page.click("button:text-is('Rescan')")
        self.page.wait_for_selector("button:text-is('Review measurements')",
                                    timeout=9000)
        self.page.click("button:text-is('Review measurements')")
        self.page.wait_for_selector(".measurement:has-text('Wall A')")
        say("Each card shows value, method, source, capture time, and")
        say("confidence: that is the MeasurementRef provenance contract.")
        say("Wall B is a low-confidence camera estimate: it demands human")
        say("attention. Correcting it (correction becomes the record):")
        self.page.locator(".measurement:has-text('Wall B') "
                          "button:text-is('Edit manually')").click()
        self.page.wait_for_selector("#stage input[name=value]")
        self.page.fill("#stage input[name=value]", "10.5")
        self.page.click("button:text-is('Save correction')")
        self.page.wait_for_selector(
            ".measurement:has-text('Wall B'):has-text('corrected')")
        say("Confirming both Wall A values:")
        for _ in range(3):
            buttons = self.page.locator(
                ".measurement:has-text('Wall A') button:text-is('Confirm')")
            if buttons.count() == 0:
                break
            buttons.first.click()
            self.page.wait_for_timeout(700)
        say("Every capture ran under a recorded capture session; see")
        say("/admin/measurement-providers for provider health later.")

    @section(6, "The estimate")
    def s06(self) -> None:
        self.login_admin()
        slug = self._need_job()
        self.goto(f"/jobs/{slug}/measure/")
        say("Turn measurements into work: confirmed walls become framing,")
        say("drywall, and paint, each size with its source.")
        if self.page.locator(
                "button:has-text('Add selected to the estimate')").count():
            self.page.click("button:has-text('Add selected to the estimate')")
            self.page.wait_for_load_state()
        self.goto(f"/jobs/{slug}")
        body = self.page.content()
        assert "Wall A - framing" in body
        say("The engine priced the confirmed measurements: takeoff turned")
        say("wall dimensions into studs, plates, nails, and carpenter")
        say("hours. The right panel is the internal roll-up: materials,")
        say("burdened labor, overhead per labor hour, contingency,")
        say("break-even, then PRICE by margin division (markup shown too).")
        say("Unsourced values are dashed gaps, never zeros, and the data")
        say("quality meter is computed from those gaps, never asserted.")
        self.goto(f"/jobs/{slug}/lineage")
        say("Lineage: EVERY number's source, date, confidence, and rule,")
        say("for prices and measurements alike.")

    @section(7, "Price Book")
    def s07(self) -> None:
        self.login_admin()
        self.goto("/price-book")
        say("Every price carries supplier, quote date, and confidence.")
        say("Adding an isolated tour price:")
        self.page.fill("input[name=sku]", "TOUR-1")
        self.page.fill("form[action$='/price-book/new'] input[name=item]",
                       "Tour demo item")
        self.page.fill("form[action$='/price-book/new'] input[name=unit]", "ea")
        self.page.fill("form[action$='/price-book/new'] input[name=cost]",
                       "5.00")
        self.page.fill("form[action$='/price-book/new'] input[name=supplier]",
                       "TourCo")
        self.page.fill("form[action$='/price-book/new'] input[name=quoted_on]",
                       "2026-09-01")
        self.page.select_option(
            "form[action$='/price-book/new'] select[name=confidence]",
            "confirmed")
        self.page.click("button:has-text('Add price')")
        self.page.wait_for_url(re.compile("/price-book/TOUR-1"))
        say("Updating it to see history lineage:")
        self.page.fill("input[name=cost]", "5.25")
        self.page.fill("input[name=note]", "tour update")
        self.page.click("button:has-text('Save price')")
        self.page.wait_for_load_state()
        body = self.page.content()
        assert "5.25" in body and "5.00" in body
        say("Current value 5.25; the history keeps 5.00 with who and when.")
        say("Confidence and staleness: a confirmed price in its window is")
        say("included; seed placeholders and stale flags are honesty marks.")
        say("Behind the book sits PRICE INTELLIGENCE: candidate prices")
        say("beside your active one, never changing it by themselves:")
        self.goto("/price-intelligence/")
        assert "Not configured" in self.page.content()
        say("The provider panel is honest: internal and supplier CSV are")
        say("active; Lowe's and 1build refuse to run without YOUR")
        say("credentials. Recording an observed price for TOUR-1:")
        self.page.fill("form[action$='/observations'] input[name=sku]",
                       "TOUR-1")
        self.page.fill("form[action$='/observations'] input[name=item]",
                       "Tour demo item")
        self.page.fill(
            "form[action$='/observations'] input[name=unit_price]", "4.80")
        self.page.fill("form[action$='/observations'] input[name=uom]", "ea")
        self.page.click("button:has-text('Record observation')")
        self.page.wait_for_url(re.compile("/price-intelligence/TOUR-1"))
        body = self.page.content()
        assert "Lowest observed comparable unit price" in body
        assert "delivery unresolved" in body
        say("4.80 is the lowest observed UNIT price, with delivery")
        say("honestly unresolved: Manors Bid will not call it the best")
        say("landed cost. Accepting it into the book is YOUR click, with")
        say("history; sealed estimates never move. The validation harness")
        say("(Provider validation) is where a future live provider gets")
        say("proven safely before you trust it.")

    @section(8, "Settings")
    def s08(self) -> None:
        self.login_admin()
        self.goto("/settings")
        say("Changing the business name (an isolated, reversible setting):")
        self.page.fill("form[action$='/settings/business'] input[name=name]",
                       "Owner Tour Trades")
        self.page.click("form[action$='/settings/business'] button")
        self.page.wait_for_load_state()
        self.goto("/settings")
        assert "Owner Tour Trades" in self.page.content()
        say("Saved and persistent (restart-proof; the automated suite")
        say("proves that). Estimating defaults apply to NEW jobs only:")
        say("existing jobs keep their settings, and sealed revisions can")
        say("never change no matter what you save here.")

    @section(9, "Reprice and the immutable history")
    def s09(self) -> None:
        self.login_admin()
        slug = self._need_job()
        self.goto(f"/jobs/{slug}/revisions")
        first = self.page.locator("section.card h2").count()
        say(f"{first} sealed revision(s) so far. Nudging a price the job")
        say("uses, then repricing EXPLICITLY (opening pages never reprices):")
        self.goto("/price-book/2X4-STUD")
        self.page.fill("input[name=cost]", "4.35")
        self.page.fill("input[name=note]", "tour reprice demo")
        self.page.click("button:has-text('Save price')")
        self.page.wait_for_load_state()
        self.goto(f"/jobs/{slug}/revisions")
        self.page.click("button:text-is('Reprice')")
        self.page.wait_for_load_state()
        after = self.page.locator("section.card h2").count()
        assert after == first + 1
        say("A new revision with a visible delta. The earlier revision")
        say("still shows its ORIGINAL numbers: a bid is a promise, and")
        say("sealed history is immutable by construction.")

    @section(10, "Proposal privacy")
    def s10(self) -> None:
        self.login_admin()
        slug = self._need_job()
        self.goto(f"/jobs/{slug}")
        say("Internal estimate: costs, burden, overhead, margin visible.")
        self.goto(f"/jobs/{slug}/proposal")
        body = re.sub(r"<[^>]+>", " ",
                      self.page.content().split("proposal-sheet", 1)[-1]).lower()
        for word in ("margin", "overhead", "burden", "break even"):
            assert word not in body, word
        say("Client proposal: scope, dimensions, one price. No margin, no")
        say("overhead, no wages: the client document is built from a")
        say("separate allowlist serializer, so leaking is structurally")
        say("impossible, and three layers of tests keep it that way.")

    @section(11, "Actuals")
    def s11(self) -> None:
        self.login_admin()
        slug = self._need_job()
        self.goto(f"/jobs/{slug}/actuals")
        say("Recording what the job REALLY took: 9.5 carpenter hours:")
        self.page.select_option("select[name=kind]", "labor_hours")
        self.page.fill("input[name=value]", "9.5")
        self.page.fill("input[name=soc_code]", "47-2031")
        self.page.fill("input[name=note]", "tour crew day")
        self.page.click("button:has-text('Record actual')")
        self.page.wait_for_load_state()
        body = self.page.content()
        assert "9.5" in body
        say("Estimate-vs-actual compares ONLY where both sides are known;")
        say("every missing side is a NAMED gap, never a silent zero.")

    @section(12, "Analytics")
    def s12(self) -> None:
        self.login_admin()
        self.goto("/admin/analytics")
        body = self.page.content()
        assert "Jobs by status" in body
        say("Every metric shows its definition. 'Labor variance' now has")
        say("data because you recorded an actual. Anything the data cannot")
        say("support says UNAVAILABLE, because a rendered zero would be an")
        say("invented number. CSVs below feed future BI tools.")

    @section(13, "The end-user view and the walls around it")
    def s13(self) -> None:
        say("Logging in as the customer:")
        self.login_customer()
        body = self.page.content()
        assert "Owner tour build" in body
        slug = self._need_job()
        self.goto(f"/portal/jobs/{slug}")
        say("Their job, their proposal, their messages. Nothing internal.")
        say("Now attempting the admin area as the customer:")
        status = self.page.evaluate(
            "async () => (await fetch('/admin/', {redirect: 'manual'})).status")
        assert status == 403, status
        say(f"/admin/ answered {status} FORBIDDEN. Another user's job would")
        say("answer 404, so even existence never leaks.")

    @section(14, "Backups and migrations, safely")
    def s14(self) -> None:
        self.login_admin()
        self.goto("/admin/database")
        body = self.page.content()
        assert "Alembic current" in body
        say("Current equals head: the tour database matches the code.")
        say("(This tour database is isolated demo data; your real")
        say("development database was never touched.) Backups: the app")
        say("writes one automatically before any migration, and")
        say("'flask db-backup' makes one on demand; see Lab 7.")

    @section(15, "Scheduling and crews")
    def s15(self) -> None:
        self.login_admin()
        say("Adding a crew member, then planning a work block:")
        self.goto("/admin/crews")
        self.page.fill("input[name=name]", "Tour Carpenter")
        self.page.fill("input[name=trade]", "carpenter")
        self.page.fill("input[name=soc_code]", "47-2031")
        self.page.click("button:has-text('Add')")
        self.page.wait_for_load_state()
        slug = self._need_job()
        self.goto(f"/jobs/{slug}/schedule")
        self.page.fill("input[name=work_date]", "2026-09-22")
        self.page.fill("input[name=start_time]", "08:00")
        self.page.fill("input[name=end_time]", "16:00")
        self.page.check("input[name=crew]")
        self.page.fill("input[name=notes]", "tour work block")
        self.page.click("button:has-text('Schedule block')")
        self.page.wait_for_load_state()
        assert "tour work block" in self.page.content()
        say("Planned. Starting and completing records ACTUAL timestamps")
        say("while the plan stays untouched; actual labor hours only exist")
        say("when you record them on the Actuals page yourself.")
        self.page.click("button:has-text('Start work')")
        self.page.wait_for_load_state()
        self.page.click("button:has-text('Mark completed')")
        self.page.wait_for_load_state()
        assert "actually started" in self.page.content()
        self.goto("/schedule?week=2026-09-22")
        say("And the week view shows the whole calendar.")

    @section(16, "Self-service signup (a customer creates their own account)")
    def s16(self) -> None:
        email = "tour-signup@manors.local"
        password = "tour-signup-" + secrets.token_urlsafe(6)
        say("Customers do not need an invitation: the login page offers")
        say("Create account. Watch a brand-new customer sign up:")
        self.goto("/auth/login")
        if "/auth/login" not in self.page.url:
            self.page.click("button:has-text('Log out')")
            self.page.wait_for_url(re.compile("login"))
        self.page.click("a:has-text('Create account')")
        self.page.wait_for_load_state()
        self.page.fill("input[name=email]", email)
        self.page.fill("input[name=password]", password)
        self.page.fill("input[name=confirm]", password)
        say(f"Signing up as {email} (password generated for this run).")
        self.page.click("button:has-text('Create account')")
        self.page.wait_for_load_state()
        assert "Check your email" in self.page.content()
        say("The account is PENDING: it cannot log in until the emailed")
        say("verification link is opened. Fetching that link from the")
        say("development outbox (as admin):")
        self.login_admin()
        self.goto("/admin/outbox")
        match = re.search(r"/auth/verify/[A-Za-z0-9_\-]+",
                          self.page.content())
        assert match, "verification link not found in outbox"
        self.goto("/auth/login")
        self.page.click("button:has-text('Log out')")
        self.page.wait_for_url(re.compile("login"))
        self.goto(match.group(0))
        assert "Email verified" in self.page.content()
        say("Verified. Logging in as the new customer:")
        self.page.click("a:has-text('Log in')")
        self.page.wait_for_load_state()
        self.page.fill("input[name=email]", email)
        self.page.fill("input[name=password]", password)
        self.page.click("button:has-text('Log in')")
        self.page.wait_for_url(re.compile("/portal"))
        assert "No jobs yet" in self.page.content()
        say("A useful empty portal: no jobs until YOU assign one. And the")
        say("walls hold: the server fixed their role to end_user, so:")
        status = self.page.evaluate(
            "async () => (await fetch('/admin/', {redirect: 'manual'})).status")
        assert status == 403, status
        say(f"/admin/ answers {status} FORBIDDEN for self-registered")
        say("accounts, exactly as for invited ones.")
        say("And messaging goes BOTH ways now. The customer writes you:")
        self.page.click("a:has-text('Messages')")
        self.page.wait_for_load_state()
        self.page.fill("textarea[name=body]",
                       "Can we make it 10 AM instead?")
        self.page.click("button:has-text('Send')")
        self.page.wait_for_load_state()
        assert "10 AM instead" in self.page.content()
        say("Sent, attributed to them, never spoofable. You reply from")
        say("their user page:")
        self.login_admin()
        self.goto("/admin/users")
        self.page.click(f"a:has-text('{email}')")
        self.page.wait_for_load_state()
        assert "10 AM instead" in self.page.content()
        self.page.fill("input[name=subject]", "Schedule")
        self.page.fill("textarea[name=body]", "Yes, 10 AM works.")
        self.page.click("button:has-text('Send message')")
        self.page.wait_for_load_state()
        say("The customer sees the whole conversation in order:")
        self.goto("/auth/login")
        self.page.click("button:has-text('Log out')")
        self.page.wait_for_url(re.compile("login"))
        self.page.fill("input[name=email]", email)
        self.page.fill("input[name=password]", password)
        self.page.click("button:has-text('Log in')")
        self.page.wait_for_url(re.compile("/portal"))
        self.page.click("a:has-text('Messages')")
        self.page.wait_for_load_state()
        body = self.page.content()
        assert body.find("10 AM instead") < body.find("Yes, 10 AM works")

    @section(17, "Customer Account area and self-service deletion")
    def s17(self) -> None:
        email = "tour-delete@manors.local"
        password = "tour-delete-" + secrets.token_urlsafe(6)
        say("A customer manages their own account: Profile, Security, and")
        say("Data & Privacy. Creating a disposable customer to show the")
        say("whole thing, deletion included (isolated tour data only):")
        self.goto("/auth/signup")
        if "/auth/signup" not in self.page.url:
            self.page.click("button:has-text('Log out')")
            self.page.wait_for_url(re.compile("login"))
            self.goto("/auth/signup")
        self.page.fill("input[name=email]", email)
        self.page.fill("input[name=password]", password)
        self.page.fill("input[name=confirm]", password)
        self.page.click("button:has-text('Create account')")
        self.page.wait_for_load_state()
        self.login_admin()
        self.goto("/admin/outbox")
        links = re.findall(r"/auth/verify/[A-Za-z0-9_\-]+",
                           self.page.content())
        assert links, "verification link not found"
        self.goto("/auth/login")
        self.page.click("button:has-text('Log out')")
        self.page.wait_for_url(re.compile("login"))
        for link in links:  # only the newest link works; try them all
            self.goto(link)
            if "Email verified" in self.page.content():
                break
        self.page.click("a:has-text('Log in')")
        self.page.wait_for_load_state()
        self.page.fill("input[name=email]", email)
        self.page.fill("input[name=password]", password)
        self.page.click("button:has-text('Log in')")
        self.page.wait_for_url(re.compile("/portal"))
        say("The third tab: Account.")
        self.page.click("a:has-text('Account')")
        self.page.wait_for_load_state()
        body = self.page.content()
        assert "Profile" in body and "Security" in body
        assert email in body
        say("Profile shows only their own identity; Security routes")
        say("password changes through the one existing reset flow.")
        self.page.click("a:has-text('Open Data & Privacy')")
        self.page.wait_for_load_state()
        assert "Danger Zone" in self.page.content()
        say("Delete account lives in a marked Danger Zone: current")
        say("password plus an explicit confirmation, never one click.")
        say("Wrong password first, to show it fails safely:")
        self.page.fill("input[name=password]", "wrong-password-x")
        self.page.check("input[name=confirm_delete]")
        self.page.click("button:has-text('Delete account')")
        self.page.wait_for_load_state()
        assert "not correct" in self.page.content()
        say("Refused. Now the real deletion:")
        self.page.fill("input[name=password]", password)
        self.page.check("input[name=confirm_delete]")
        self.page.click("button:has-text('Delete account')")
        self.page.wait_for_load_state()
        assert "Account deleted" in self.page.content()
        say("Signed out with a neutral confirmation. Their login is dead:")
        self.goto("/auth/login")
        self.page.fill("input[name=email]", email)
        self.page.fill("input[name=password]", password)
        self.page.click("button:has-text('Log in')")
        self.page.wait_for_load_state()
        assert "did not work" in self.page.content()
        say("Generic refusal. And YOUR records survive: the admin Users")
        say("list shows a disabled account with an anonymized address,")
        say("and any jobs or messages for that customer remain intact.")
        self.login_admin()
        self.goto("/admin/users")
        assert "deleted-" in self.page.content()

    # -- utilities ------------------------------------------------------------

    def _need_job(self) -> str:
        if self.job_slug:
            return self.job_slug
        # resilience for --section runs: fall back to the seeded kitchen job
        self.job_slug = "kitchen-smith"
        return self.job_slug

    def run(self, only: int | None) -> None:
        methods = sorted(
            (getattr(self, name) for name in dir(self)
             if callable(getattr(self, name))
             and hasattr(getattr(self, name), "tour_number")),
            key=lambda fn: fn.tour_number)
        for fn in methods:
            if only is not None and fn.tour_number != only:
                continue
            headline(fn.tour_number, fn.tour_title)
            fn()
            if self.pause and only is None:
                input("\n  [Enter] for the next section... ")


def _free_port(preferred: int) -> int:
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", preferred))
            return preferred
        except OSError:
            probe.bind(("127.0.0.1", 0))
            return probe.getsockname()[1]


def bootstrap_database() -> str:
    """Fresh, isolated, deterministic tour database. Returns the admin
    password for this run (random, printed, never stored)."""
    if TOUR_DIR.exists():
        shutil.rmtree(TOUR_DIR)
    TOUR_DIR.mkdir(parents=True)
    os.environ["BUILDERSIM_DATABASE"] = str(TOUR_DB)
    # The tour uses demo data and fake addresses; it must NEVER send real
    # mail, even when a real .env with SMTP credentials exists. Pinning
    # the env var covers both this bootstrap and the spawned server.
    os.environ["BUILDERSIM_EMAIL_PROVIDER"] = "outbox"
    from webapp import create_app
    from webapp import security
    from webapp.db import utcnow
    from webapp.models import User
    app = create_app({"SECRET_KEY": "owner-tour", "SEED_DEMO": True,
                      "DEMO_MODE": True})
    password = "tour-" + secrets.token_urlsafe(8)
    db = app.extensions["session_factory"]()
    db.add(User(email=ADMIN_EMAIL, role="admin", status="active",
                password_hash=security.hash_password(password),
                verified_at=utcnow()))
    db.commit()
    db.close()
    app.extensions["db_engine"].dispose()
    return password


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--section", type=int, choices=sorted(SECTIONS))
    parser.add_argument("--pause", action="store_true")
    parser.add_argument("--slow-mo", type=int, default=600)
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--port", type=int, default=5099)
    args = parser.parse_args()

    print("Manors.ai OWNER TOUR: isolated demo data, safe to repeat.")
    print("Preparing a fresh tour database...")
    admin_password = bootstrap_database()
    print(f"Tour admin for this run: {ADMIN_EMAIL} / {admin_password}")

    port = _free_port(args.port)
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ, BUILDERSIM_DATABASE=str(TOUR_DB),
               BUILDERSIM_SECRET_KEY="owner-tour")
    server = subprocess.Popen(
        [sys.executable, "-m", "flask", "--app", "webapp", "run",
         "--port", str(port)],
        cwd=REPO, env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    atexit.register(server.terminate)
    for _ in range(50):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                break
        except OSError:
            time.sleep(0.2)

    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=args.headless,
            slow_mo=0 if args.headless else args.slow_mo)
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        tour = Tour(page, base, admin_password, pause=args.pause)
        try:
            tour.run(args.section)
        finally:
            browser.close()
    server.terminate()
    print("\nTour complete. The tour database stays in instance/owner_tour/")
    print("until the next run resets it. Your development data is untouched.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
