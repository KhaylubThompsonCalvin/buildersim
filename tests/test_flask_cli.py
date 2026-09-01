"""Owner CLI commands, exercised through the Flask CLI runner."""
from __future__ import annotations

from webapp.models import User


def test_admin_create_and_reset_password(app):
    runner = app.test_cli_runner()
    result = runner.invoke(args=["admin-create"],
                           input="owner@cli.test\nvery-secret-pass1\n"
                                 "very-secret-pass1\n")
    assert result.exit_code == 0, result.output
    assert "created" in result.output
    assert "very-secret-pass1" not in result.output  # never echoed back

    db = app.extensions["session_factory"]()
    user = db.query(User).filter_by(email="owner@cli.test").one()
    assert user.role == "admin" and user.status == "active"
    assert user.password_hash.startswith("$argon2id$")
    epoch_before = user.session_epoch
    db.close()

    result = runner.invoke(args=["admin-reset-password"],
                           input="owner@cli.test\nnew-secret-pass22\n"
                                 "new-secret-pass22\n")
    assert result.exit_code == 0, result.output
    assert "invalidated" in result.output
    db = app.extensions["session_factory"]()
    user = db.query(User).filter_by(email="owner@cli.test").one()
    assert user.session_epoch == epoch_before + 1
    db.close()


def test_admin_create_rejects_short_password(app):
    result = app.test_cli_runner().invoke(
        args=["admin-create"], input="short@cli.test\nshort\nshort\n")
    assert result.exit_code != 0
    assert "10 characters" in result.output


def test_db_status_and_schema_and_backup(app):
    runner = app.test_cli_runner()
    status = runner.invoke(args=["db-status"])
    assert status.exit_code == 0, status.output
    assert "alembic current" in status.output
    assert "foreign_keys pragma: 1" in status.output
    assert "bid_revisions" in status.output

    schema = runner.invoke(args=["db-schema"])
    assert schema.exit_code == 0
    assert "TABLE users" in schema.output
    assert "password_hash" in schema.output

    backup = runner.invoke(args=["db-backup"])
    assert backup.exit_code == 0
    assert "backup written" in backup.output
