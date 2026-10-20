"""Off-server backup download for the owner's automation (2026-10-15).

Render keeps daily disk snapshots on Render; this adds a copy on the owner's own computer. A worker started from dev n8n
downloads a consistent copy of the database with a secret token.

REQ-OB1 Without a configured token the address does not exist (404), so nothing is exposed by default.
REQ-OB2 A missing or wrong token gets the same 404 (no hint that the address exists).
REQ-OB3 The right token (Authorization: Bearer) returns a consistent SQLite copy as a download, never cached.
"""
from __future__ import annotations

import sqlite3
import tempfile
from pathlib import Path

TOKEN = "t" * 48


def test_off_by_default(app, client):
    app.config["OPS_BACKUP_TOKEN"] = ""
    assert client.get("/ops/backup", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 404


def test_wrong_or_missing_token_is_a_plain_404(app, client):
    app.config["OPS_BACKUP_TOKEN"] = TOKEN
    assert client.get("/ops/backup").status_code == 404
    assert client.get("/ops/backup", headers={"Authorization": "Bearer nope"}).status_code == 404


def test_right_token_downloads_a_consistent_copy(app, client):
    app.config["OPS_BACKUP_TOKEN"] = TOKEN
    r = client.get("/ops/backup", headers={"Authorization": f"Bearer {TOKEN}"})
    assert r.status_code == 200 and r.data.startswith(b"SQLite format 3")
    assert "no-store" in r.headers.get("Cache-Control", "")
    assert "attachment" in r.headers.get("Content-Disposition", "")
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "copy.sqlite"
        p.write_bytes(r.data)
        con = sqlite3.connect(p)
        assert con.execute("SELECT count(*) FROM jobs").fetchone()[0] >= 1
        assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        con.close()
