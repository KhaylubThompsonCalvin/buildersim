"""Full Playwright v1 pre-acceptance across the entire product."""
import json
import re
import sys

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:5004"
ok = True
console_errors, fivexx, failed_assets = [], [], []
ADMIN = ("admin@accept.test", "acceptance-pass-123")
CUSTOMER = ("v1customer@accept.test", "customer-pass-v1-1")


def check(name, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + name
          + (f" [{detail}]" if detail and not cond else ""))
    ok = ok and cond


def login(page, email, pw):
    page.goto(BASE + "/auth/login")
    if "/auth/login" not in page.url:
        page.click("button:has-text('Log out')")
        page.wait_for_url(re.compile("login"))
    page.fill("input[name=email]", email)
    page.fill("input[name=password]", pw)
    page.click("button:has-text('Log in')")
    page.wait_for_load_state()


def csrf_of(page):
    return json.loads(page.evaluate(
        "document.body.getAttribute('hx-headers')"))["X-CSRF-Token"]


with sync_playwright() as pw:
    browser = pw.chromium.launch()
    page = browser.new_page(viewport={"width": 390, "height": 844})
    page.on("console", lambda m: console_errors.append(m.text[:80])
            if m.type == "error" and "status of 4" not in m.text else None)
    page.on("response", lambda r: (
        fivexx.append(r.url) if r.status >= 500 else
        failed_assets.append(r.url) if (r.status >= 400
                                        and "/static/" in r.url) else None))

    # ===== ADMIN: invitation -> customer activation =====
    login(page, *ADMIN)
    page.goto(BASE + "/admin/users")
    page.fill("input[name=email]", CUSTOMER[0])
    page.select_option("select[name=role]", "end_user")
    page.click("button:has-text('Invite')")
    page.wait_for_url(re.compile("/admin/users/"))
    page.goto(BASE + "/admin/outbox")
    invite = re.search(r"/auth/accept/[A-Za-z0-9_\-]+", page.content())
    check("invite link generated", bool(invite))
    page.goto(BASE + invite.group(0))
    page.fill("input[name=password]", CUSTOMER[1])
    page.fill("input[name=confirm]", CUSTOMER[1])
    page.click("button:has-text('Save password')")
    page.wait_for_url(re.compile("/portal"))
    check("customer verified and active", True)
    # token replay: the consumed invite link is dead
    page.goto(BASE + invite.group(0))
    check("consumed invite link replay rejected",
          "not valid" in page.content())

    # ===== JOB: create -> assign -> measure -> estimate -> reprice =====
    login(page, *ADMIN)
    page.goto(BASE + "/jobs/new")
    page.fill("input[name=name]", "V1 acceptance build")
    page.fill("input[name=site_zip]", "97201")
    page.click("form.card button[type=submit]")
    page.wait_for_url(re.compile("measure"))
    slug = page.url.split("/jobs/")[1].split("/")[0]
    page.goto(BASE + "/admin/users")
    page.click(f"a:has-text('{CUSTOMER[0]}')")
    page.wait_for_load_state()
    page.select_option("form[action*='assign-job'] select[name=job]", slug)
    page.click("button:has-text('Assign job')")
    page.wait_for_load_state()

    page.goto(BASE + f"/jobs/{slug}/measure/")
    page.click("button:has-text('Import measurements')")
    page.wait_for_selector("textarea[name=json]")
    page.fill("textarea[name=json]", json.dumps([
        {"key": "wall_a.length", "label": "Wall A - length", "value": "14",
         "unit": "ft"},
        {"key": "wall_a.height", "label": "Wall A - height", "value": "9",
         "unit": "ft"}]))
    page.click("button:has-text('Import as unverified')")
    page.wait_for_selector(".measurement:has-text('Wall A - length')")
    for _ in range(3):
        buttons = page.locator("button:text-is('Confirm')")
        if buttons.count() == 0:
            break
        buttons.first.click()
        page.wait_for_timeout(600)
    page.click("button:has-text('Add selected to the estimate')")
    page.wait_for_url(lambda u: "measure" not in u)
    check("measurements to engine-priced estimate",
          "Wall A - framing" in page.content())
    page.goto(BASE + f"/jobs/{slug}/lineage")
    check("lineage", "book:" in page.content())
    page.goto(BASE + f"/jobs/{slug}/revisions")
    before = page.locator("section.card h2").count()
    page.click("button:text-is('Reprice')")
    page.wait_for_load_state()
    check("explicit reprice",
          page.locator("section.card h2").count() == before + 1)
    page.goto(BASE + f"/jobs/{slug}/proposal")
    check("proposal", "Scope of work" in page.content())

    # ===== SCHEDULE: crew -> block -> conflict -> complete -> actual =====
    page.goto(BASE + "/admin/crews")
    page.fill("input[name=name]", "V1 Carpenter")
    page.fill("input[name=trade]", "carpenter")
    page.fill("input[name=soc_code]", "47-2031")
    page.click("button:has-text('Add')")
    page.wait_for_load_state()
    page.goto(BASE + f"/jobs/{slug}/schedule")
    page.fill("input[name=work_date]", "2026-09-23")
    page.fill("input[name=start_time]", "08:00")
    page.fill("input[name=end_time]", "16:00")
    page.check("input[name=crew]")
    page.click("button:has-text('Schedule block')")
    page.wait_for_load_state()
    check("block scheduled", "2026-09-23" in page.content())
    # conflicting second block on the seeded kitchen job
    page.goto(BASE + "/jobs/kitchen-smith/schedule")
    page.fill("input[name=work_date]", "2026-09-23")
    page.fill("input[name=start_time]", "10:00")
    page.fill("input[name=end_time]", "12:00")
    page.check("input[name=crew]")
    page.click("button:has-text('Schedule block')")
    page.wait_for_load_state()
    check("conflict named", "Conflict: V1 Carpenter" in page.content())
    page.goto(BASE + f"/jobs/{slug}/schedule")
    page.click("button:has-text('Start work')")
    page.wait_for_load_state()
    page.click("button:has-text('Mark completed')")
    page.wait_for_load_state()
    body = page.content()
    check("actual timestamps recorded, plan intact",
          "actually started" in body and "08:00-16:00" in body)
    page.goto(BASE + f"/jobs/{slug}/actuals")
    page.select_option("select[name=kind]", "labor_hours")
    page.fill("input[name=value]", "7.5")
    page.fill("input[name=soc_code]", "47-2031")
    page.click("button:has-text('Record actual')")
    page.wait_for_load_state()
    check("actual recorded and compared",
          "7.5" in page.content() and "SOC 47-2031" in page.content())

    # ===== DEVICE: credential -> contract ingestion -> revoke =====
    page.goto(BASE + "/admin/devices")
    page.fill("input[name=label]", "V1 test device")
    page.click("button:has-text('Create credential')")
    page.wait_for_selector("text=copy it NOW")
    token = re.search(r"bsd_[A-Za-z0-9_\-\.]+", page.content()).group(0)
    check("device credential created once", token.startswith("bsd_"))
    result = page.evaluate("""async ([slug, token]) => {
        const body = {provider_id: 'external-fixture',
                      client_ref: 'v1-device-1',
                      measurements: [{key: 'room.width', label: 'Room width',
                                      value: '11.5', unit: 'ft',
                                      method: 'lidar_roomplan'}]};
        const opts = {method: 'POST', headers: {
            'Content-Type': 'application/json',
            'Authorization': 'Bearer ' + token},
            body: JSON.stringify(body)};
        const a = await (await fetch(
            `/api/device/v1/jobs/${slug}/measurements`, opts)).json();
        const b = await (await fetch(
            `/api/device/v1/jobs/${slug}/measurements`, opts)).json();
        const bad = await fetch(`/api/device/v1/jobs/${slug}/measurements`,
            {method: 'POST', headers: {'Content-Type': 'application/json',
             'Authorization': 'Bearer bsd_bad.token'},
             body: JSON.stringify(body)});
        return [a, b, bad.status];
    }""", [slug, token])
    check("device contract ingestion + idempotent replay",
          result[0].get("accepted") == 1
          and result[1].get("idempotent_replay") is True)
    check("invalid device credential 401", result[2] == 401)
    page.goto(BASE + "/admin/devices")
    page.click("button:has-text('Revoke')")
    page.wait_for_load_state()
    revoked = page.evaluate("""async ([slug, token]) => {
        return (await fetch(`/api/device/v1/jobs/${slug}/measurements`,
            {method: 'POST', headers: {'Content-Type': 'application/json',
             'Authorization': 'Bearer ' + token},
             body: JSON.stringify({provider_id: 'external-fixture',
                measurements: [{label: 'x', value: '1', unit: 'ft'}]})})).status;
    }""", [slug, token])
    check("revoked device credential 401", revoked == 401)
    page.goto(BASE + f"/jobs/{slug}/measure/")
    check("device measurement visible unverified",
          "Room width" in page.content())

    # ===== PRICE BOOK CSV IMPORT (UI) + ANALYTICS =====
    page.goto(BASE + "/price-book")
    page.set_input_files("input[name=file]", {
        "name": "supplier.csv", "mimeType": "text/csv",
        "buffer": ("sku,item,unit,cost,supplier,quoted_on,confidence\n"
                   "V1-IMP,Imported v1 item,ea,9.99,V1Supply,2026-09-01,"
                   "confirmed\n").encode()})
    page.click("button:has-text('Import CSV')")
    page.wait_for_load_state()
    check("supplier CSV import", "1 created" in page.content())
    page.goto(BASE + "/admin/analytics")
    check("analytics with real data",
          "Labor variance" in page.content()
          and "Jobs by status" in page.content())
    page.goto(BASE + "/price-intelligence/")
    body = page.content()
    check("price intelligence page with honest provider panel",
          "Not configured" in body and "Owner decision required" in body
          and "V1-IMP" in body)
    page.goto(BASE + "/price-intelligence/V1-IMP")
    check("csv import visible as accepted supplier observation",
          "supplier_csv" in page.content()
          and "accepted" in page.content())
    page.goto(BASE + "/price-intelligence/providers/validate")
    body = page.content()
    check("provider validation surface with honest statuses",
          "Provider health" in body and "Not configured" in body
          and "Owner decision required" in body)
    csrf = csrf_of(page)
    page.evaluate(
        """async (t) => await fetch('/price-intelligence/providers/validate',
           {method: 'POST', headers: {'Content-Type':
            'application/x-www-form-urlencoded', 'X-CSRF-Token': t},
            body: 'provider=onebuild&query=controlled+sample&zip=97201'})""",
        csrf)
    page.click("button:has-text('Run synthetic playback')")
    page.wait_for_load_state()
    body = page.content()
    check("synthetic playback labeled and pipelined",
          "Synthetic playback complete" in body and "SYNTHETIC" in body
          and "Raw source evidence" in body
          and "rejected with named reasons" in body)
    page.goto(BASE + "/price-book/V1-IMP")
    check("price book unchanged by provider validation",
          "9.99" in page.content())

    # ===== SECURITY as the customer =====
    login(page, *CUSTOMER)
    page.goto(BASE + f"/portal/jobs/{slug}")
    text = re.sub(r"<[^>]+>", " ", page.content()).lower()
    check("customer proposal, zero economics",
          "scope of work" in text and "margin" not in text
          and "overhead" not in text)
    denials = {}
    for path in ("/admin/", "/admin/database", "/admin/devices",
                 "/admin/analytics", "/schedule", "/admin/crews",
                 f"/jobs/{slug}", "/price-book", "/settings",
                 "/price-intelligence/",
                 "/price-intelligence/providers/validate"):
        denials[path] = page.evaluate(
            "async p => (await fetch(p, {redirect: 'manual'})).status", path)
    check("customer denied all internal surfaces",
          all(status == 403 for status in denials.values()), str(denials))
    csrf = csrf_of(page)
    writes = {}
    for path in ("/price-book/new", "/settings/business",
                 f"/jobs/{slug}/schedule", f"/jobs/{slug}/actuals",
                 "/admin/devices/create"):
        writes[path] = page.evaluate(
            """async ([p, c]) => (await fetch(p, {method: 'POST',
               headers: {'X-CSRF-Token': c}})).status""", [path, csrf])
    check("customer denied all writes",
          all(status == 403 for status in writes.values()), str(writes))
    check("other job 404", page.evaluate(
        "async () => (await fetch('/portal/jobs/kitchen-smith')).status"
    ) == 404)
    # CSRF failure: authenticated POST without token
    no_csrf = page.evaluate(
        "async () => (await fetch('/auth/logout', {method: 'POST'})).status")
    check("missing CSRF rejected", no_csrf == 400)
    # open redirect: next to an absolute URL must not be honored
    page.evaluate("""async (c) => fetch('/auth/logout',
        {method: 'POST', headers: {'X-CSRF-Token': c}})""", csrf)
    page.goto(BASE + "/auth/login?next=https://evil.example/")
    page.fill("input[name=email]", CUSTOMER[0])
    page.fill("input[name=password]", CUSTOMER[1])
    page.click("button:has-text('Log in')")
    page.wait_for_load_state()
    check("open redirect neutralized", "evil.example" not in page.url
          and page.url.startswith(BASE))

    # ===== RESPONSIVE SWEEP: 5 viewports, all major surfaces =====
    login(page, *ADMIN)
    overflow_hits = []
    surfaces = ["/", "/jobs/", "/jobs/kitchen-smith",
                "/jobs/kitchen-smith/lineage", "/jobs/kitchen-smith/revisions",
                "/jobs/kitchen-smith/proposal", f"/jobs/{slug}/schedule",
                f"/jobs/{slug}/actuals", "/schedule", "/admin/",
                "/admin/users", "/admin/database", "/admin/devices",
                "/admin/crews", "/admin/analytics",
                "/admin/measurement-providers", "/price-book", "/settings",
                "/price-intelligence/", "/price-intelligence/V1-IMP",
                "/price-intelligence/providers/validate",
                "/admin/communications"]
    for width, height in ((360, 800), (390, 844), (768, 1024),
                          (1280, 800), (1440, 900)):
        page.set_viewport_size({"width": width, "height": height})
        for path in surfaces:
            page.goto(BASE + path)
            overflow = page.evaluate(
                "document.documentElement.scrollWidth - window.innerWidth")
            if overflow > 2:
                overflow_hits.append(f"{width}x{height} {path} +{overflow}px")
    check("no overflow: 22 surfaces x 5 viewports", not overflow_hits,
          str(overflow_hits[:4]))

    # labels + focus
    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto(BASE + "/admin/crews")
    unlabeled = page.evaluate(
        "[...document.querySelectorAll('input,select,textarea')]"
        ".filter(el => !el.labels?.length && !el.getAttribute('aria-label')"
        " && el.type !== 'hidden').map(el => el.name || el.type)")
    check("forms labeled", not unlabeled, str(unlabeled))
    page.keyboard.press("Tab")
    page.keyboard.press("Tab")
    check("focus visible", page.evaluate(
        "getComputedStyle(document.activeElement).outlineStyle") == "solid")

    check("zero unexpected console errors", not console_errors,
          str(console_errors[:3]))
    check("zero 5xx", not fivexx, str(fivexx[:3]))
    check("zero failed static assets", not failed_assets,
          str(failed_assets[:3]))
    browser.close()

print(f"\nV1 PRE-ACCEPTANCE PART 1: "
      + ("ALL PASS" if ok else "FAILURES"))
sys.exit(0 if ok else 1)
