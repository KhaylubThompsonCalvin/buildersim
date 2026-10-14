"""Start the Manors Bid demonstration: a fresh, isolated, clearly fictional demo you can use yourself.

It builds on the owner-tour bootstrap (scripts/owner_tour.py): a brand-new database under
instance/owner_tour/ in THIS working tree, the sample price book and three sample jobs, email held
in the dev outbox (never sent). Then it adds what a demonstration needs:
- a fictional business name and proposal terms that say "DEMO, not an offer";
- the BLS construction-materials index (FRED WPUSI012011) with its provenance, so the estimate
  shows market context and which months are still preliminary.
Your development database is never touched, and nothing leaves this computer.

Usage (from the repository root of this worktree):

    <python> scripts\\manors_demo.py                    # http://127.0.0.1:5300/
    <python> scripts\\manors_demo.py --port 5301 --index-csv <FRED CSV>
"""
from __future__ import annotations

import argparse
import os
import pathlib
import socket
import subprocess
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
try:
    sys.stdout.reconfigure(line_buffering=True)  # sign-in lines appear at once even when output is redirected
except Exception:  # noqa: BLE001
    pass
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts"))

DEFAULT_INDEX = pathlib.Path(r"C:\Users\Admin\Projects\infra\n8n-dev\local-files\market-index\WPUSI012011__2026-10-14.csv")
FALLBACK_INDEX = REPO / "tests" / "fixtures" / "fred_WPUSI012011_2026.csv"
BUSINESS_NAME = "Cedar & Pine Remodeling (fictional demo business)"
PROPOSAL_TERMS = ("DEMO PROPOSAL: the business, customer, and job are fictional, and every price and wage is a sample. "
                  "This is not an offer and must not be used for a real bid. Proposal valid 30 days. Work scheduled on acceptance.")


def enrich(db, index_csv: pathlib.Path) -> dict:
    """Make the demo self-describing. Idempotent; acts only on the session it is given."""
    from webapp.services import market_index
    from webapp.services import settings as settings_service
    settings_service.save_business(db, name=BUSINESS_NAME, proposal_terms=PROPOSAL_TERMS)
    notes: list[str] = []
    index = None
    path = pathlib.Path(index_csv)
    if path.is_file():
        index = market_index.import_csv(db, path.read_text(encoding="utf-8-sig"), series_id="WPUSI012011",
                                        source_url="https://fred.stlouisfed.org/series/WPUSI012011", file_name=path.name)
    else:
        notes.append(f"market index not loaded: {path} not found")
    db.commit()
    return {"business": BUSINESS_NAME, "index": index, "notes": notes}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=5300)
    ap.add_argument("--index-csv", type=pathlib.Path, default=DEFAULT_INDEX if DEFAULT_INDEX.is_file() else FALLBACK_INDEX)
    ap.add_argument("--prepare-only", action="store_true", help="build the demo database, print the sign-in, do not start the server")
    a = ap.parse_args()
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", a.port)) == 0:
            print(f"Something is already running at http://127.0.0.1:{a.port}/ (an earlier demo?). Close it with Ctrl+C, or use --port.")
            return 1
    import owner_tour
    try:
        password = owner_tour.bootstrap_database()
    except OSError:
        print("The demo database is still open in another window. Close that window with Ctrl+C, then run this again.")
        return 1
    from webapp import create_app
    app = create_app({"SECRET_KEY": "manors-demo", "SEED_DEMO": False, "DEMO_MODE": True})
    db = app.extensions["session_factory"]()
    out = enrich(db, a.index_csv)
    db.close()
    app.extensions["db_engine"].dispose()
    print("Manors Bid DEMONSTRATION: fictional business, sample prices and wages, email never sent.")
    print(f"Database   {owner_tour.TOUR_DB}  (this worktree only)")
    if out["index"]:
        i = out["index"]
        print(f"Market index loaded from {a.index_csv.name}: {i.get('created', 0)} new, {i.get('unchanged', 0)} unchanged (preliminary months are labelled)")
    for n in out["notes"]:
        print("Note:", n)
    print(f"Open       http://127.0.0.1:{a.port}/")
    print(f"Email      {owner_tour.ADMIN_EMAIL}")
    print(f"Password   {password}   (this run only)")
    if a.prepare_only:
        return 0
    print("Press Ctrl+C to stop. Running this again starts a fresh demo.")
    env = dict(os.environ, BUILDERSIM_DATABASE=str(owner_tour.TOUR_DB), BUILDERSIM_SECRET_KEY="manors-demo",
               BUILDERSIM_EMAIL_PROVIDER="outbox")
    try:
        return subprocess.call([sys.executable, "-m", "flask", "--app", "webapp", "run", "--host", "127.0.0.1", "--port", str(a.port)], cwd=REPO, env=env)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
