"""Start BuilderSim for a hands-on contractor walkthrough.

A fresh, isolated, clearly labeled DEMO database (the owner-tour bootstrap):
development data is never touched and email goes to the dev outbox only, so
nothing is ever sent. Prints the sign-in for this run and keeps the server up
until you press Ctrl+C.

Usage (from the repository root):

    .venv\\Scripts\\python scripts\\walkthrough_server.py
    .venv\\Scripts\\python scripts\\walkthrough_server.py --port 5200
"""
from __future__ import annotations

import argparse
import os
import pathlib
import subprocess
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts"))

import owner_tour  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=5200)
    a = ap.parse_args()
    password = owner_tour.bootstrap_database()      # pins the outbox provider
    env = dict(os.environ, BUILDERSIM_DATABASE=str(owner_tour.TOUR_DB),
               BUILDERSIM_SECRET_KEY="walkthrough", BUILDERSIM_EMAIL_PROVIDER="outbox")
    print("BuilderSim walkthrough: DEMO data only; email is never sent.")
    print(f"Open   http://127.0.0.1:{a.port}/")
    print(f"Email  {owner_tour.ADMIN_EMAIL}")
    print(f"Password (this run only)  {password}")
    print("Press Ctrl+C to stop. The next run starts from a fresh demo database.")
    try:
        return subprocess.call([sys.executable, "-m", "flask", "--app", "webapp", "run",
                                "--port", str(a.port)], cwd=REPO, env=env)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
