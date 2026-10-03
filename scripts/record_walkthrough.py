"""Record the Owner Tour as videos and click-by-click screenshots.

Runs the same 17 sections as scripts/owner_tour.py, against the same isolated,
freshly seeded tour database (development data is never touched, mail goes to
the outbox only). For every section it records one video, and for every step it
saves a screenshot: the element about to be clicked is outlined in red, and the
tour's narration is shown in a caption bar, so each picture explains itself.

Usage (from the repository root):

    .venv\\Scripts\\python scripts\\record_walkthrough.py --out <folder> [--label before]

Output:
    <out>/videos/NN - <section>.webm
    <out>/snapshots/NN - <section>/SSS - <action>.png
    <out>/manifest.json   (sections, narration, every step with its screenshot)
"""
from __future__ import annotations

import argparse
import atexit
import json
import os
import pathlib
import re
import socket
import subprocess
import sys
import time

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts"))

import owner_tour  # noqa: E402

CAPTION_JS = """(text) => {
  // The caption lives in a closed shadow root, so it never appears in page.content()
  // (the tour's privacy checks read the page text and must not see narration).
  let host = document.getElementById('__walkthrough_caption');
  if (!host) {
    host = document.createElement('div');
    host.id = '__walkthrough_caption';
    host.style.cssText = 'position:fixed;left:0;right:0;bottom:0;z-index:2147483647;pointer-events:none;';
    window.__walkthroughBar = host.attachShadow({mode: 'closed'});
    document.body.appendChild(host);
  }
  window.__walkthroughBar.innerHTML = '<div style="background:rgba(17,24,39,.88);color:#fff;' +
    'font:15px/1.4 system-ui,sans-serif;padding:10px 18px"></div>';
  window.__walkthroughBar.firstChild.textContent = text;
}"""
OUTLINE_JS = """(e) => { e.scrollIntoView({block: 'center'});
  e.style.outline = '4px solid #ff3b30'; e.style.outlineOffset = '2px'; }"""
CLEAR_JS = "(e) => { e.style.outline = ''; e.style.outlineOffset = ''; }"


def friendly(target: str) -> str:
    """A selector as a person would say it: "Log in" button, "email" field, a link."""
    m = re.search(r"(?:has-text|text-is)\(['\"](.+?)['\"]\)", target) or re.match(r"text=(.+)", target)
    if m:
        return m.group(1)
    m = re.search(r"\[name=['\"]?([\w-]+)['\"]?\]", target)
    if m:
        rest = target.split(" = ", 1)[1] if " = " in target else ""
        return m.group(1).replace("_", " ") + " field" + (f" = {rest}" if rest else "")
    m = re.search(r"href\*?=['\"]([^'\"]+)", target)
    if m:
        return "link " + m.group(1)
    return target


def slug(text: str, n: int = 60) -> str:
    return re.sub(r"[^A-Za-z0-9 ._-]+", "", text).strip()[:n].strip()


class Recorder:
    """Stands in for a Playwright page: every action becomes a numbered step."""

    def __init__(self, page, shots: pathlib.Path, steps: list, caption: list):
        self._page = page
        self._shots = shots
        self._steps = steps
        self._caption = caption

    def __getattr__(self, name):
        return getattr(self._page, name)

    # -- internals -------------------------------------------------------------
    def _paint_caption(self) -> None:
        try:
            self._page.evaluate(CAPTION_JS, self._caption[-1] if self._caption else "")
        except Exception:
            pass

    def _shot(self, action: str, target: str, before: bool) -> None:
        n = len(self._steps) + 1
        self._paint_caption()
        label = f"{action} {friendly(target)}".strip()
        name = f"{n:03d} - {slug(label, 44)}.png"  # short: Windows paths stop at 260 characters
        for attempt in range(3):  # a navigation can race the first capture
            try:
                self._page.screenshot(path=str(self._shots / name))
                break
            except Exception as exc:
                last_error = exc
                time.sleep(0.4)
        else:
            print(f"  screenshot skipped at step {n}: {type(last_error).__name__}: {str(last_error)[:160]}")
            name = ""
        self._steps.append({"n": n, "action": action, "label": label, "target": target,
                            "when": "before" if before else "after",
                            "url": self._page.url, "narration": self._caption[-1] if self._caption else "",
                            "screenshot": name})

    def _outline(self, selector: str, on: bool) -> None:
        try:
            loc = self._page.locator(selector).first
            if loc.count():
                loc.evaluate(OUTLINE_JS if on else CLEAR_JS)
        except Exception:
            pass

    # -- recorded actions --------------------------------------------------------
    def goto(self, url, **kw):
        r = self._page.goto(url, **kw)
        self._page.wait_for_load_state()
        self._shot("Open page", url.split("127.0.0.1")[-1].split(":", 1)[-1].lstrip("0123456789"), before=False)
        return r

    def click(self, selector, **kw):
        self._outline(selector, True)
        self._shot("Click", selector, before=True)
        r = self._page.click(selector, **kw)
        try:
            self._page.wait_for_load_state()
        except Exception:
            pass
        return r

    def check(self, selector, **kw):
        self._outline(selector, True)
        self._shot("Tick", selector, before=True)
        return self._page.check(selector, **kw)

    def select_option(self, selector, value=None, **kw):
        r = self._page.select_option(selector, value, **kw)
        self._outline(selector, True)
        self._shot("Choose", f"{selector} = {value}", before=False)
        self._outline(selector, False)
        return r

    def fill(self, selector, value, **kw):
        r = self._page.fill(selector, value, **kw)
        self._outline(selector, True)
        shown = "(password)" if "password" in selector or "confirm" in selector else value
        self._shot("Type", f"{selector} = {shown}", before=False)
        self._outline(selector, False)
        return r


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--label", default="")
    ap.add_argument("--slow-mo", type=int, default=250)
    ap.add_argument("--port", type=int, default=5098)
    ap.add_argument("--section", type=int, help="record only this section (1..17)")
    a = ap.parse_args()
    out = pathlib.Path(a.out)
    (out / "videos").mkdir(parents=True, exist_ok=True)
    (out / "snapshots").mkdir(parents=True, exist_ok=True)

    narration: list[str] = []
    owner_tour.say = lambda text: (narration.append(text), print("  " + text))

    admin_password = owner_tour.bootstrap_database()
    port = owner_tour._free_port(a.port)
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ, BUILDERSIM_DATABASE=str(owner_tour.TOUR_DB), BUILDERSIM_SECRET_KEY="owner-tour")
    server = subprocess.Popen([sys.executable, "-m", "flask", "--app", "webapp", "run", "--port", str(port)],
                              cwd=REPO, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    atexit.register(server.terminate)
    for _ in range(50):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                break
        except OSError:
            time.sleep(0.2)

    from playwright.sync_api import sync_playwright
    manifest = {"label": a.label, "recorded": time.strftime("%Y-%m-%d %H:%M"), "base": base,
                "commit": subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO,
                                         capture_output=True, text=True).stdout.strip(),
                "sections": []}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, slow_mo=a.slow_mo)
        tour = owner_tour.Tour(None, base, admin_password, pause=False)
        methods = sorted((getattr(tour, n) for n in dir(tour)
                          if callable(getattr(tour, n)) and hasattr(getattr(tour, n), "tour_number")),
                         key=lambda fn: fn.tour_number)
        for fn in methods:
            if a.section and fn.tour_number != a.section:
                continue
            title = f"{fn.tour_number:02d} - {slug(re.sub(r' \(.*\)', '', fn.tour_title), 36)}"
            shots = out / "snapshots" / title
            shots.mkdir(parents=True, exist_ok=True)
            ctx = browser.new_context(viewport={"width": 1280, "height": 800},
                                      record_video_dir=str(out / "videos" / "_raw"),
                                      record_video_size={"width": 1280, "height": 800})
            page = ctx.new_page()
            steps: list = []
            narration.clear()
            narration.append(f"Section {fn.tour_number}: {fn.tour_title}")
            tour.page = Recorder(page, shots, steps, narration)
            status, error = "ok", ""
            print(f"\n== {title}")
            try:
                fn()
                tour.page._shot("Section end", fn.tour_title, before=False)
            except Exception as exc:  # keep recording the rest; report honestly
                status, error = "failed", f"{type(exc).__name__}: {exc}"[:400]
                tour.page._shot("Stopped here", status, before=False)
                print("  FAILED:", error)
            video_raw = page.video.path() if page.video else None
            ctx.close()
            video = ""
            if video_raw:
                video = f"{title}.webm"
                pathlib.Path(video_raw).replace(out / "videos" / video)
            manifest["sections"].append({"number": fn.tour_number, "title": fn.tour_title, "folder": title,
                                         "video": video, "status": status, "error": error,
                                         "narration": [l for l in narration[1:]], "steps": steps})
        browser.close()
    server.terminate()
    raw = out / "videos" / "_raw"
    if raw.exists() and not any(raw.iterdir()):
        raw.rmdir()
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    ok = sum(s["status"] == "ok" for s in manifest["sections"])
    print(f"\nRecorded {ok}/{len(manifest['sections'])} sections -> {out}")
    return 0 if ok == len(manifest["sections"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
