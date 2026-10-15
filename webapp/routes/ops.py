"""Owner automation endpoints (2026-10-15). Off unless a token is configured; every refusal is a plain 404."""
from __future__ import annotations

import hmac
import os
import sqlite3
import tempfile

from flask import Blueprint, abort, after_this_request, current_app, request, send_file

bp = Blueprint("ops", __name__, url_prefix="/ops")


def _authorized() -> bool:
    token = current_app.config.get("OPS_BACKUP_TOKEN") or ""
    given = request.headers.get("Authorization", "")
    return bool(token) and len(token) >= 32 and hmac.compare_digest(given, f"Bearer {token}")


@bp.get("/backup")
def backup():
    """A consistent copy of the database (SQLite online backup), for the owner's off-server copy."""
    if not _authorized():
        abort(404)
    fd, path = tempfile.mkstemp(suffix=".sqlite")
    os.close(fd)
    src = sqlite3.connect(current_app.config["DATABASE"])
    dst = sqlite3.connect(path)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()

    @after_this_request
    def _cleanup(response):
        try:
            os.remove(path)
        except OSError:
            pass
        return response

    resp = send_file(path, mimetype="application/octet-stream", as_attachment=True, download_name="manors-bid-backup.sqlite", max_age=0)
    resp.headers["Cache-Control"] = "no-store"
    return resp
