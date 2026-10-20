"""Playwright acceptance for the complete public authentication
experience: the three-path login screen, end-user signup and recovery,
admin recovery through the same public flow, enumeration and abuse
protections, and a responsive pass over every auth form.

Self-contained: isolated database, own server, exits nonzero on failure.

    .venv\\Scripts\\python scripts\\auth_acceptance.py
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

RUN_DIR = REPO / "instance" / "auth_accept"
RUN_DB = RUN_DIR / "accept.sqlite"
ADMIN_EMAIL = "auth-accept-admin@manors.local"
USER_EMAIL = "auth-accept-user@manors.local"
USER_PASSWORD = "user-first-" + secrets.token_urlsafe(6)
USER_PASSWORD2 = "user-second-" + secrets.token_urlsafe(6)
ADMIN_PASSWORD2 = "admin-second-" + secrets.token_urlsafe(6)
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
    app = create_app({"SECRET_KEY": "auth-accept", "SEED_DEMO": False,
                      "DEMO_MODE": True})
    password = "admin-first-" + secrets.token_urlsafe(8)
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
               BUILDERSIM_SECRET_KEY="auth-accept")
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

        def do_login(email: str, password: str) -> None:
            logout_if_needed()
            page.fill("input[name=email]", email)
            page.fill("input[name=password]", password)
            page.click("button:has-text('Log in')")
            page.wait_for_load_state()

        def outbox_link(pattern: str, email: str, password: str) -> str:
            do_login(email, password)
            goto("/admin/outbox")
            match = re.search(pattern, page.content())
            assert match, f"{pattern} not in outbox"
            logout_if_needed()
            return match.group(0)

        def request_reset(email: str) -> str:
            logout_if_needed()
            page.click("a:has-text('Forgot password?')")
            page.wait_for_load_state()
            page.fill("input[name=email]", email)
            page.click("button:has-text('Send reset link')")
            page.wait_for_load_state()
            return page.content()

        def complete_reset(link: str, new_password: str) -> None:
            goto(link)
            page.fill("input[name=password]", new_password)
            page.fill("input[name=confirm]", new_password)
            page.click("button:has-text('Save password')")
            page.wait_for_load_state()

        # --- the three-path public screen ------------------------------------
        goto("/auth/login")
        body = page.content()
        check("login page shows Log in", "Log in" in body)
        check("login page shows Create account", "Create account" in body)
        check("login page shows Forgot password", "Forgot password" in body)
        check("no public admin-reset control",
              "admin" not in body.lower())

        # --- end user: signup, verify, login ---------------------------------
        page.click("a:has-text('Create account')")
        page.wait_for_load_state()
        page.fill("input[name=email]", USER_EMAIL)
        page.fill("input[name=password]", USER_PASSWORD)
        page.fill("input[name=confirm]", USER_PASSWORD)
        page.click("button:has-text('Create account')")
        page.wait_for_load_state()
        check("end-user signup accepted", "Check your email" in page.content())
        page.click("button:has-text('Resend verification email')")
        page.wait_for_load_state()
        check("resend answers generically", "Check your email" in page.content())
        do_login(ADMIN_EMAIL, admin_password)
        goto("/admin/outbox")
        links = list(dict.fromkeys(
            re.findall(r"/auth/verify/[A-Za-z0-9_\-]+", page.content())))
        check("resend produced a second distinct link", len(links) == 2,
              str(len(links)))
        logout_if_needed()
        verified = invalid = 0
        for link in links:
            goto(link)
            if "Email verified" in page.content():
                verified += 1
            elif "not valid" in page.content():
                invalid += 1
        check("only the newest verification link works",
              verified == 1 and invalid == len(links) - 1,
              f"verified={verified} invalid={invalid}")
        do_login(USER_EMAIL, USER_PASSWORD)
        check("end user reaches the portal", "/portal" in page.url)

        # --- end user: forgot, reset, old dead, new works --------------------
        request_reset(USER_EMAIL)
        check("end-user reset request shows generic state",
              "Check" in page.content() or "sent" in page.content().lower())
        reset_link = outbox_link(r"/auth/reset/[A-Za-z0-9_\-]+",
                                 ADMIN_EMAIL, admin_password)
        complete_reset(reset_link, USER_PASSWORD2)
        check("end-user reset completes without auto-login",
              "/portal" not in page.url)
        do_login(USER_EMAIL, USER_PASSWORD)
        check("end-user old password rejected",
              "did not work" in page.content())
        do_login(USER_EMAIL, USER_PASSWORD2)
        check("end-user new password accepted", "/portal" in page.url)
        logout_if_needed()

        # --- admin: same public flow, with live session invalidation ---------
        # a second browser context stays logged in as admin
        other = browser.new_page(viewport={"width": 1280, "height": 800})
        other.goto(base + "/auth/login")
        other.fill("input[name=email]", ADMIN_EMAIL)
        other.fill("input[name=password]", admin_password)
        other.click("button:has-text('Log in')")
        other.wait_for_load_state()
        other.goto(base + "/admin/")
        check("admin session A live before reset", "/auth/login" not in other.url and "System" in other.content())

        known = request_reset(ADMIN_EMAIL)
        unknown = request_reset("ghost@nowhere.example")
        check("admin reset request looks identical to unknown email",
              re.sub(r'name="_csrf" value="[^"]+"', "", known)
              == re.sub(r'name="_csrf" value="[^"]+"', "", unknown))
        admin_reset = outbox_link(r"/auth/reset/[A-Za-z0-9_\-]+",
                                  ADMIN_EMAIL, admin_password)
        complete_reset(admin_reset, ADMIN_PASSWORD2)
        other.goto(base + "/admin/")
        check("admin session A invalidated by reset",
              "/auth/login" in other.url)
        other.close()
        do_login(ADMIN_EMAIL, admin_password)
        check("admin old password rejected", "did not work" in page.content())
        do_login(ADMIN_EMAIL, ADMIN_PASSWORD2)
        goto("/admin/")
        check("admin role preserved: dashboard works after reset",
              "/auth/login" not in page.url and "System" in page.content())
        goto("/admin/outbox")
        check("password-changed notice was sent",
              "Your password was changed" in page.content())
        check("notice never contains the password",
              ADMIN_PASSWORD2 not in page.content())
        logout_if_needed()

        # --- security extras --------------------------------------------------
        goto(admin_reset)
        check("consumed reset link replay rejected",
              "not valid" in page.content())
        status = page.evaluate(
            "async () => (await fetch('/auth/forgot', {method: 'POST',"
            " headers: {'Content-Type':"
            " 'application/x-www-form-urlencoded'},"
            " body: 'email=x@y.test'})).status")
        check("forgot without CSRF rejected", status == 400, str(status))
        goto("/auth/login?next=https://evil.example/steal")
        page.fill("input[name=email]", ADMIN_EMAIL)
        page.fill("input[name=password]", ADMIN_PASSWORD2)
        page.click("button:has-text('Log in')")
        page.wait_for_load_state()
        check("redirect abuse neutralized",
              page.url.startswith(base)
              and "evil.example" not in page.url)
        logout_if_needed()

        # --- responsive pass over every auth form ----------------------------
        # a fresh un-consumed reset link renders the set-password form
        request_reset(USER_EMAIL)
        fresh_reset = outbox_link(r"/auth/reset/[A-Za-z0-9_\-]+",
                                  ADMIN_EMAIL, ADMIN_PASSWORD2)
        for width, height in VIEWPORTS:
            page.set_viewport_size({"width": width, "height": height})
            for path in ("/auth/login", "/auth/signup", "/auth/forgot",
                         fresh_reset):
                goto(path)
                overflow = page.evaluate(
                    "() => document.documentElement.scrollWidth"
                    " - document.documentElement.clientWidth")
                check(f"no overflow {path.split('/auth/')[-1][:12]}"
                      f" at {width}x{height}", overflow <= 0, str(overflow))
                labeled = page.evaluate(
                    "() => [...document.querySelectorAll('input')].every(i =>"
                    " i.type === 'hidden' || !!i.closest('label'))")
                check(f"inputs labeled {path.split('/auth/')[-1][:12]}"
                      f" at {width}x{height}", labeled)
            typed = page.evaluate(
                "() => [...document.querySelectorAll("
                "'input[name=password], input[name=confirm]')]"
                ".every(i => i.type === 'password')")
            check(f"password inputs typed at {width}x{height}", typed)
            page.keyboard.press("Tab")
            focused = page.evaluate(
                "() => document.activeElement"
                " && document.activeElement.tagName !== 'BODY'")
            check(f"focus visible at {width}x{height}", bool(focused))

        browser.close()

    server.terminate()
    expected = re.compile(r"status of (400|401|403|404|429)|favicon")
    real_errors = [e for e in console_errors if not expected.search(e)]
    check("zero console errors", not real_errors, "; ".join(real_errors[:3]))
    check("zero 5xx responses", not fivexx, "; ".join(fivexx[:3]))
    print("\nAUTH ACCEPTANCE: " + ("ALL PASS" if ok else "FAILED"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
