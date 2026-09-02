"""Playwright acceptance for self-service end-user signup.

Self-contained: bootstraps an isolated database (never your development
data), starts its own server, runs the full signup scenario plus a
responsive pass at five viewports, and exits nonzero on any failure.

    .venv\\Scripts\\python scripts\\signup_acceptance.py
"""
from __future__ import annotations

import atexit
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

RUN_DIR = REPO / "instance" / "signup_accept"
RUN_DB = RUN_DIR / "accept.sqlite"
ADMIN_EMAIL = "signup-accept-admin@manors.local"
SIGNUP_EMAIL = "new-customer@accept.local"
SIGNUP_PASSWORD = "signup-accept-" + secrets.token_urlsafe(6)
VIEWPORTS = [(360, 800), (390, 844), (768, 1024), (1280, 800), (1440, 900)]

ok = True
console_errors: list[str] = []
fivexx: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    global ok
    print(("PASS " if cond else "FAIL ") + name
          + (f" [{detail}]" if detail and not cond else ""))
    ok = ok and cond


def bootstrap() -> str:
    if RUN_DIR.exists():
        shutil.rmtree(RUN_DIR)
    RUN_DIR.mkdir(parents=True)
    os.environ["BUILDERSIM_DATABASE"] = str(RUN_DB)
    # Acceptance uses fake addresses; never send real mail even when a
    # real .env exists (covers this bootstrap and the spawned server).
    os.environ["BUILDERSIM_EMAIL_PROVIDER"] = "outbox"
    from webapp import create_app, security
    from webapp.db import utcnow
    from webapp.models import User
    app = create_app({"SECRET_KEY": "signup-accept", "SEED_DEMO": True,
                      "DEMO_MODE": True})
    password = "admin-" + secrets.token_urlsafe(8)
    db = app.extensions["session_factory"]()
    db.add(User(email=ADMIN_EMAIL, role="admin", status="active",
                password_hash=security.hash_password(password),
                verified_at=utcnow()))
    db.commit()
    db.close()
    app.extensions["db_engine"].dispose()
    return password


def main() -> int:
    admin_password = bootstrap()
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ, BUILDERSIM_DATABASE=str(RUN_DB),
               BUILDERSIM_SECRET_KEY="signup-accept")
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
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.on("console", lambda m: console_errors.append(m.text)
                if m.type == "error" else None)
        page.on("response", lambda r: fivexx.append(r.url)
                if r.status >= 500 else None)

        def goto(path: str) -> None:
            page.goto(base + path)
            page.wait_for_load_state()

        def logout_if_needed() -> None:
            goto("/auth/login")
            if "/auth/login" not in page.url:
                page.click("button:has-text('Log out')")
                page.wait_for_url(re.compile("login"))

        # --- discoverability -------------------------------------------------
        goto("/auth/login")
        check("Create account is discoverable on the login page",
              page.locator("a:has-text('Create account')").is_visible())
        body = page.content()
        check("login vs create vs forgot distinction",
              "Log in" in body and "Create account" in body
              and "Forgot password" in body)

        # --- signup with a role-injection attempt ----------------------------
        page.click("a:has-text('Create account')")
        page.wait_for_load_state()
        check("password fields typed correctly",
              page.locator("input[name=password]").get_attribute("type")
              == "password"
              and page.locator("input[name=confirm]").get_attribute("type")
              == "password")
        page.evaluate(
            "() => { const f = document.querySelector('form');"
            " const i = document.createElement('input');"
            " i.type = 'hidden'; i.name = 'role'; i.value = 'admin';"
            " f.appendChild(i); }")
        page.fill("input[name=email]", SIGNUP_EMAIL)
        page.fill("input[name=password]", SIGNUP_PASSWORD)
        page.fill("input[name=confirm]", SIGNUP_PASSWORD)
        page.click("button:has-text('Create account')")
        page.wait_for_load_state()
        check("signup submits to the check-your-email state",
              "Check your email" in page.content())

        # --- pending account cannot log in -----------------------------------
        goto("/auth/login")
        page.fill("input[name=email]", SIGNUP_EMAIL)
        page.fill("input[name=password]", SIGNUP_PASSWORD)
        page.click("button:has-text('Log in')")
        page.wait_for_load_state()
        check("unverified account cannot log in",
              "did not work" in page.content())

        # --- verification link from the dev outbox ---------------------------
        page.fill("input[name=email]", ADMIN_EMAIL)
        page.fill("input[name=password]", admin_password)
        page.click("button:has-text('Log in')")
        page.wait_for_load_state()
        goto("/admin/outbox")
        match = re.search(r"/auth/verify/[A-Za-z0-9_\-]+", page.content())
        check("verification email lands in the dev outbox", match is not None)
        verify_link = match.group(0) if match else ""
        logout_if_needed()
        goto(verify_link)
        check("verification link activates the account",
              "Email verified" in page.content())
        goto(verify_link)
        check("verification link replay is rejected",
              "not valid" in page.content())

        # --- login, dashboard, empty state -----------------------------------
        goto("/auth/login")
        page.fill("input[name=email]", SIGNUP_EMAIL)
        page.fill("input[name=password]", "wrong-password-x")
        page.click("button:has-text('Log in')")
        page.wait_for_load_state()
        check("wrong password is refused generically",
              "did not work" in page.content())
        page.fill("input[name=email]", SIGNUP_EMAIL)
        page.fill("input[name=password]", SIGNUP_PASSWORD)
        page.click("button:has-text('Log in')")
        page.wait_for_load_state()
        check("verified customer reaches the portal", "/portal" in page.url)
        check("new account sees the no-jobs empty state",
              "No jobs yet" in page.content())

        # --- security: role fixed, walls hold --------------------------------
        status = page.evaluate(
            "async () => (await fetch('/admin/',"
            " {redirect: 'manual'})).status")
        check("self-registered user denied /admin", status == 403, str(status))
        for path in ("/admin/database", "/admin/users", "/price-book/",
                     "/settings/", "/admin/analytics", "/admin/crews"):
            status = page.evaluate(
                "async (p) => (await fetch(p,"
                " {redirect: 'manual'})).status", path)
            check(f"denied {path}", status in (403, 404), str(status))
        status = page.evaluate(
            "async () => (await fetch('/portal/jobs/kitchen-smith',"
            " {redirect: 'manual'})).status")
        check("another customer's job is a 404", status == 404, str(status))
        status = page.evaluate(
            "async () => (await fetch('/jobs/kitchen-smith',"
            " {redirect: 'manual'})).status")
        check("internal job page denied", status in (403, 404), str(status))

        # --- logout and relogin ----------------------------------------------
        page.click("button:has-text('Log out')")
        page.wait_for_url(re.compile("login"))
        page.fill("input[name=email]", SIGNUP_EMAIL)
        page.fill("input[name=password]", SIGNUP_PASSWORD)
        page.click("button:has-text('Log in')")
        page.wait_for_load_state()
        check("relogin after logout works", "/portal" in page.url)
        page.click("button:has-text('Log out')")
        page.wait_for_url(re.compile("login"))

        # --- the injected role did nothing (source of truth check) -----------
        page.fill("input[name=email]", ADMIN_EMAIL)
        page.fill("input[name=password]", admin_password)
        page.click("button:has-text('Log in')")
        page.wait_for_load_state()
        goto("/admin/users")
        row = page.locator(f"tr:has-text('{SIGNUP_EMAIL}')")
        check("admin sees the account as end_user",
              "end_user" in (row.inner_text() if row.count() else ""))
        logout_if_needed()

        # --- two-way messaging: the stakeholder conversation -----------------
        page.fill("input[name=email]", ADMIN_EMAIL)
        page.fill("input[name=password]", admin_password)
        page.click("button:has-text('Log in')")
        page.wait_for_load_state()
        goto("/admin/users")
        page.click(f"a:has-text('{SIGNUP_EMAIL}')")
        page.wait_for_load_state()
        page.fill("input[name=subject]", "Schedule")
        page.fill("textarea[name=body]", "We'll arrive Tuesday at 9 AM.")
        page.click("button:has-text('Send message')")
        page.wait_for_load_state()
        logout_if_needed()
        page.fill("input[name=email]", SIGNUP_EMAIL)
        page.fill("input[name=password]", SIGNUP_PASSWORD)
        page.click("button:has-text('Log in')")
        page.wait_for_load_state()
        page.click("nav a:has-text('Messages')")
        page.wait_for_load_state()
        check("customer sees the contractor message",
              "Tuesday at 9 AM" in page.content()
              and "Contractor" in page.content())
        page.fill("textarea[name=body]", "Can we make it 10 AM instead?")
        page.click("button:has-text('Send')")
        page.wait_for_load_state()
        check("customer reply appears attributed as You",
              "10 AM instead" in page.content()
              and "You" in page.content())
        logout_if_needed()
        page.fill("input[name=email]", ADMIN_EMAIL)
        page.fill("input[name=password]", admin_password)
        page.click("button:has-text('Log in')")
        page.wait_for_load_state()
        goto("/admin/users")
        page.click(f"a:has-text('{SIGNUP_EMAIL}')")
        page.wait_for_load_state()
        check("admin sees the customer reply, labeled",
              "10 AM instead" in page.content()
              and "Customer" in page.content())
        page.fill("input[name=subject]", "Schedule")
        page.fill("textarea[name=body]", "Yes, 10 AM works.")
        page.click("button:has-text('Send message')")
        page.wait_for_load_state()
        goto("/admin/communications")
        check("communications marks customer-authored rows",
              "from customer" in page.content())
        logout_if_needed()
        page.fill("input[name=email]", SIGNUP_EMAIL)
        page.fill("input[name=password]", SIGNUP_PASSWORD)
        page.click("button:has-text('Log in')")
        page.wait_for_load_state()
        page.click("nav a:has-text('Messages')")
        page.wait_for_load_state()
        body = page.content()
        first = body.find("Tuesday at 9 AM")
        second = body.find("10 AM instead")
        third = body.find("Yes, 10 AM works")
        check("full conversation in chronological order",
              -1 < first < second < third,
              f"{first},{second},{third}")
        page.reload()
        page.wait_for_load_state()
        check("conversation survives reload",
              "Yes, 10 AM works" in page.content())
        logout_if_needed()

        # --- Account area and self-service deletion --------------------------
        goto("/auth/login")
        page.fill("input[name=email]", SIGNUP_EMAIL)
        page.fill("input[name=password]", SIGNUP_PASSWORD)
        page.click("button:has-text('Log in')")
        page.wait_for_load_state()
        check("Account tab present in customer nav",
              page.locator("nav a:has-text('Account')").is_visible())
        page.click("nav a:has-text('Account')")
        page.wait_for_load_state()
        active = page.evaluate(
            "() => document.querySelector('nav a.active')?.textContent"
            " || ''")
        check("Account nav state is active", "Account" in active, active)
        body = page.content()
        check("profile shows own email only",
              SIGNUP_EMAIL in body and ADMIN_EMAIL not in body)
        check("security routes to the existing reset flow",
              "/auth/forgot" in body)
        page.click("a:has-text('Open Data & Privacy')")
        page.wait_for_load_state()
        check("delete lives in a Danger Zone",
              "Danger Zone" in page.content())
        page.fill("input[name=password]", "wrong-password-x")
        page.check("input[name=confirm_delete]")
        page.click("button:has-text('Delete account')")
        page.wait_for_load_state()
        check("wrong-password deletion refused",
              "not correct" in page.content())
        page.fill("input[name=password]", SIGNUP_PASSWORD)
        page.check("input[name=confirm_delete]")
        page.click("button:has-text('Delete account')")
        page.wait_for_load_state()
        check("deletion confirms neutrally and signs out",
              "Account deleted" in page.content())
        goto("/auth/login")
        page.fill("input[name=email]", SIGNUP_EMAIL)
        page.fill("input[name=password]", SIGNUP_PASSWORD)
        page.click("button:has-text('Log in')")
        page.wait_for_load_state()
        check("deleted account login fails generically",
              "did not work" in page.content())
        page.fill("input[name=email]", ADMIN_EMAIL)
        page.fill("input[name=password]", admin_password)
        page.click("button:has-text('Log in')")
        page.wait_for_load_state()
        goto("/admin/users")
        check("admin sees the tombstoned disabled account",
              "deleted-" in page.content())
        check("real email address gone from the account row",
              SIGNUP_EMAIL not in page.content())
        logout_if_needed()

        # --- responsive pass -------------------------------------------------
        for width, height in VIEWPORTS:
            page.set_viewport_size({"width": width, "height": height})
            for path in ("/auth/login", "/auth/signup"):
                goto(path)
                overflow = page.evaluate(
                    "() => document.documentElement.scrollWidth"
                    " - document.documentElement.clientWidth")
                check(f"no horizontal overflow {path} at {width}x{height}",
                      overflow <= 0, str(overflow))
            labels = page.evaluate(
                "() => [...document.querySelectorAll('input')].every(i =>"
                " i.type === 'hidden' || !!i.closest('label'))")
            check(f"signup inputs labeled at {width}x{height}", labels)
            page.keyboard.press("Tab")
            focused = page.evaluate(
                "() => document.activeElement"
                " && document.activeElement.tagName !== 'BODY'")
            check(f"keyboard focus lands at {width}x{height}", bool(focused))

        browser.close()

    server.terminate()
    # 401/400/403/404 resource logs are the deliberate negative tests above
    # (each is asserted on its own); anything else is a real defect.
    expected = re.compile(
        r"status of (400|401|403|404)|favicon")
    real_errors = [e for e in console_errors if not expected.search(e)]
    check("zero console errors", not real_errors, "; ".join(real_errors[:3]))
    check("zero 5xx responses", not fivexx, "; ".join(fivexx[:3]))
    print("\nSIGNUP ACCEPTANCE: " + ("ALL PASS" if ok else "FAILED"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
