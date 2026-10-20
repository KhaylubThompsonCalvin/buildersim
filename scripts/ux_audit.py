"""UX audit harness: counts the clicks a contractor needs for each core job.

Runs against its own isolated, freshly seeded database (the owner-tour
bootstrap: DEMO data, email to the outbox only; development data and real
mail are never touched). Each journey is a list of the exact user actions
needed, starting from the signed-in dashboard; the harness performs them,
counts clicks, typed fields, and full page loads, takes a desktop and a
mobile screenshot at the end, and runs basic accessibility checks on every
page it visits.

Usage (from the repository root):

    .venv\\Scripts\\python scripts\\ux_audit.py --label before
    .venv\\Scripts\\python scripts\\ux_audit.py --label after

Output (gitignored): instance/ux_audit/<label>/ (screenshots, results.json).
The committed summary lives in docs/ux/.
"""
from __future__ import annotations

import argparse
import atexit
import json
import os
import pathlib
import socket
import subprocess
import sys
import time

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts"))

import owner_tour  # noqa: E402  (isolated bootstrap; pins the outbox provider)

A11Y_JS = r"""() => {
  const out = [];
  const visible = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
  // textContent, not innerText: links inside a closed <details> have no rendered text
  const name = e => (e.getAttribute('aria-label') || e.textContent || e.value || e.title || '').trim();
  document.querySelectorAll('input:not([type=hidden]), select, textarea').forEach(e => {
    if (!visible(e)) return;
    const labelled = e.closest('label') || (e.id && document.querySelector(`label[for="${e.id}"]`))
      || e.getAttribute('aria-label') || e.getAttribute('aria-labelledby');
    if (!labelled) out.push(`unlabeled ${e.tagName.toLowerCase()} name=${e.name || '?'}`);
  });
  document.querySelectorAll('button, a[href]').forEach(e => {
    if (visible(e) && !name(e)) out.push(`unnamed ${e.tagName.toLowerCase()}`);
  });
  document.querySelectorAll('img').forEach(e => { if (!e.hasAttribute('alt')) out.push('img without alt'); });
  if (!document.querySelector('h1')) out.push('no h1');
  if (document.querySelectorAll('h1').length > 1) out.push('more than one h1');
  const ids = {}; document.querySelectorAll('[id]').forEach(e => { ids[e.id] = (ids[e.id] || 0) + 1; });
  Object.entries(ids).filter(([, n]) => n > 1).forEach(([id]) => out.push(`duplicate id ${id}`));
  if (document.documentElement.scrollWidth > window.innerWidth + 1) out.push(`horizontal overflow ${document.documentElement.scrollWidth}px > ${window.innerWidth}px`);
  if (window.innerWidth < 500) {
    // WCAG 2.2 SC 2.5.8 (AA) asks for 24x24 CSS px; 44px is the comfortable
    // touch size (SC 2.5.5, AAA). Report both, separately.
    let aa = 0, comfy = 0;
    document.querySelectorAll('button, a.btn, nav a, input, select').forEach(e => {
      if (!visible(e)) return; const r = e.getBoundingClientRect();
      if (r.height < 24 || r.width < 24) aa += 1; else if (r.height < 44) comfy += 1;
    });
    if (aa) out.push(`${aa} tap targets under 24px (WCAG 2.5.8 AA)`);
    if (comfy) out.push(`${comfy} tap targets 24-43px tall (below the 44px comfortable size)`);
  }
  return out;
}"""


class Run:
    def __init__(self, page, base: str) -> None:
        self.page = page
        self.base = base
        self.clicks = 0
        self.typed = 0
        self.loads = 0
        self.pages: list[str] = []
        self.issues: dict[str, list[str]] = {}
        page.on("framenavigated", self._nav)

    def _nav(self, frame) -> None:
        if frame == self.page.main_frame:
            self.loads += 1
            self.pages.append(frame.url.replace(self.base, ""))

    def reset(self) -> None:
        self.clicks = self.typed = self.loads = 0
        self.pages = []

    def check(self) -> None:
        self.page.wait_for_load_state("networkidle")
        path = self.page.url.replace(self.base, "").split("?")[0]
        found = self.page.evaluate(A11Y_JS)
        if found:
            self.issues.setdefault(path, [])
            for f in found:
                if f not in self.issues[path]:
                    self.issues[path].append(f)

    # user actions ---------------------------------------------------------
    def click(self, selector: str) -> None:
        self.page.locator(selector).first.click()
        self.clicks += 1
        self.page.wait_for_load_state("networkidle")
        self.check()

    def fill(self, selector: str, value: str) -> None:
        self.page.locator(selector).first.fill(value)
        self.typed += 1

    def select(self, selector: str, value: str) -> None:
        self.page.locator(selector).first.select_option(value)
        self.typed += 1


def start(port: int, label: str):
    out = REPO / "instance" / "ux_audit" / label
    out.mkdir(parents=True, exist_ok=True)
    password = owner_tour.bootstrap_database()   # pins BUILDERSIM_EMAIL_PROVIDER=outbox
    env = dict(os.environ, BUILDERSIM_DATABASE=str(owner_tour.TOUR_DB),
               BUILDERSIM_SECRET_KEY="ux-audit", BUILDERSIM_EMAIL_PROVIDER="outbox")
    server = subprocess.Popen(
        [sys.executable, "-m", "flask", "--app", "webapp", "run", "--port", str(port)],
        cwd=REPO, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    atexit.register(server.terminate)
    for _ in range(80):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                break
        except OSError:
            time.sleep(0.25)
    return out, password


def login(page, base: str, password: str) -> None:
    page.goto(base + "/auth/login")
    page.fill("input[name=email]", owner_tour.ADMIN_EMAIL)
    page.fill("input[name=password]", password)
    page.locator("form button[type=submit]").first.click()
    page.wait_for_load_state("networkidle")


def main() -> int:
    import journeys  # noqa: E402  (scripts/ux_journeys.py, the step lists)
    ap = argparse.ArgumentParser(description="BuilderSim UX audit")
    ap.add_argument("--label", required=True)
    ap.add_argument("--port", type=int, default=5111)
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    out, password = start(a.port, a.label)
    base = f"http://127.0.0.1:{a.port}"
    from playwright.sync_api import sync_playwright
    results = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for viewport, tag in (({"width": 1280, "height": 860}, "desktop"),
                              ({"width": 390, "height": 844}, "mobile")):
            ctx = browser.new_context(viewport=viewport)
            page = ctx.new_page()
            login(page, base, password)
            run = Run(page, base)
            for j in journeys.JOURNEYS:
                if a.only and j["id"] not in a.only.split(","):
                    continue
                page.goto(base + "/")
                page.wait_for_load_state("networkidle")
                run.reset()
                ok, error = True, ""
                try:
                    j["steps"](run)
                except Exception as exc:  # a failed journey is a finding, not a crash
                    ok, error = False, str(exc).splitlines()[0][:300]
                shot = out / f"{j['id']}-{tag}.png"
                page.screenshot(path=str(shot), full_page=True)
                results.append(dict(journey=j["id"], title=j["title"], viewport=tag, completed=ok,
                                    error=error, clicks=run.clicks, typed_fields=run.typed,
                                    page_loads=run.loads, pages=run.pages, screenshot=shot.name))
            for path, issues in run.issues.items():
                results.append(dict(page=path, viewport=tag, a11y=issues))
            ctx.close()
        browser.close()
    (out / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    for r in results:
        if "journey" in r:
            print(f"{r['viewport']:7} {r['journey']:4} {'OK  ' if r['completed'] else 'FAIL'} "
                  f"clicks={r['clicks']:2} typed={r['typed_fields']:2} loads={r['page_loads']:2}  {r['title']}"
                  + (f"  !! {r['error']}" if r['error'] else ""))
    print(f"a11y pages with findings: {sum(1 for r in results if 'a11y' in r)}  -> {out / 'results.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
