"""Database foundation: migrations, constraints, FK enforcement, backup,
restart persistence."""
from __future__ import annotations

import shutil
import sqlite3

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from webapp import create_app
from webapp import migrate as migrate_mod
from webapp.db import make_engine, make_session_factory, utcnow
from webapp.models import BidRevision, Job, Measurement, User
from webapp.services.jobs import DbStore, backup_database

EXPECTED_TABLES = {
    "users", "auth_tokens", "messages", "email_events", "jobs",
    "job_settings", "measurements", "work_items", "bid_revisions",
    "price_book", "price_book_history", "price_cache", "actuals",
    "material_price_observations", "provider_events",
    "market_index_observations",
    "capture_sessions", "device_credentials", "crew_members",
    "schedule_blocks", "schedule_assignments", "app_settings",
    "proposal_approvals", "phone_links", "job_photos", "crew_links", "step_checks",
    "time_entries", "job_issues", "change_orders", "invoices", "measure_checks", "draft_reviews",
    "alembic_version",
}


def test_fresh_database_migrates_base_to_head(tmp_path):
    path = tmp_path / "fresh.sqlite"
    migrate_mod.upgrade_to_head(str(path))
    assert migrate_mod.current_revision(str(path)) == \
        migrate_mod.head_revision(str(path))
    engine = make_engine(str(path))
    assert set(inspect(engine).get_table_names()) == EXPECTED_TABLES
    engine.dispose()


def test_models_match_migrations_no_drift(tmp_path):
    """Alembic autogenerate against a head database finds nothing to do."""
    from alembic.autogenerate import compare_metadata
    from alembic.runtime.migration import MigrationContext
    from webapp.db import Base
    from webapp import models  # noqa: F401
    path = tmp_path / "drift.sqlite"
    migrate_mod.upgrade_to_head(str(path))
    engine = make_engine(str(path))
    with engine.connect() as conn:
        ctx = MigrationContext.configure(
            conn, opts={"compare_type": True, "render_as_batch": True})
        diffs = compare_metadata(ctx, Base.metadata)
    engine.dispose()
    assert diffs == [], f"schema drift: {diffs}"


def test_populated_database_downgrades_and_upgrades(template_db, tmp_path):
    """The migration machinery works both directions on a real file. The
    downgrade is destructive by definition, so it runs on a throwaway copy."""
    path = tmp_path / "cycle.sqlite"
    shutil.copy2(template_db, path)
    migrate_mod.downgrade_to_base(str(path))
    engine = make_engine(str(path))
    remaining = set(inspect(engine).get_table_names()) - {"alembic_version"}
    engine.dispose()
    assert remaining == set()
    migrate_mod.upgrade_to_head(str(path))
    assert migrate_mod.current_revision(str(path)) == \
        migrate_mod.head_revision(str(path))


def test_foreign_keys_are_enforced(db_path):
    engine = make_engine(str(db_path))
    factory = make_session_factory(engine)
    db = factory()
    with pytest.raises(IntegrityError):
        db.add(Measurement(
            job_id=999999, key="x", label="x", value="1", unit="ft",
            source="s", method="manual", captured_at=utcnow(),
            confidence="high", verification_status="confirmed"))
        db.flush()
    db.rollback()
    db.close()
    engine.dispose()


def test_check_constraints_hold_at_the_database_boundary(db_path):
    engine = make_engine(str(db_path))
    factory = make_session_factory(engine)
    db = factory()
    with pytest.raises(IntegrityError):
        db.add(User(email="UPPER@x.com", role="admin", status="active"))
        db.flush()  # email must be lowercase
    db.rollback()
    with pytest.raises(IntegrityError):
        db.add(User(email="a@x.com", role="superuser", status="active"))
        db.flush()  # role CHECK
    db.rollback()
    job = db.query(Job).first()
    with pytest.raises(IntegrityError):
        db.add(BidRevision(
            job_id=job.id, revision_number=0, reason="sealed", label="x",
            book_label="x", priced_on=utcnow().date(), snapshot_json="{}",
            cost_only=False, quality_score="0"))
        db.flush()  # revision_number >= 1
    db.rollback()
    with pytest.raises(IntegrityError):
        db.add(Measurement(
            job_id=job.id, key="neg", label="x", value="-2", unit="ft",
            source="s", method="manual", captured_at=utcnow(),
            confidence="high", verification_status="confirmed"))
        db.flush()  # value > 0
    db.rollback()
    db.close()
    engine.dispose()


def test_unique_revision_numbers_per_job(db_path):
    engine = make_engine(str(db_path))
    db = make_session_factory(engine)()
    job = db.query(Job).filter_by(public_id="kitchen-smith").one()
    with pytest.raises(IntegrityError):
        db.add(BidRevision(
            job_id=job.id, revision_number=1, reason="sealed", label="dup",
            book_label="x", priced_on=utcnow().date(), snapshot_json="{}",
            cost_only=False, quality_score="0"))
        db.flush()
    db.rollback()
    db.close()
    engine.dispose()


def test_backup_is_byte_identical(db_path):
    dest = backup_database(str(db_path), label="test")
    assert dest.exists()
    assert dest.read_bytes() == db_path.read_bytes()


def test_data_survives_application_restart(db_path, app):
    """Create data through app A, dispose it, open app B on the same file."""
    store = DbStore(app.extensions["session_factory"](),
                    app.extensions["packs"], app.extensions["crosswalk"])
    view = store.create_job("Restart proof", "QA", "97201")
    store.simulate_scan(view)
    store.confirm_measurement(view, "wall_a.length")
    slug = view.slug
    store.db.commit()
    store.db.close()
    app.extensions["db_engine"].dispose()

    app2 = create_app({
        "DATABASE": str(db_path), "SKIP_MIGRATIONS": True,
        "SEED_DEMO": False, "SECRET_KEY": "test", "TESTING": True,
    })
    store2 = DbStore(app2.extensions["session_factory"](),
                     app2.extensions["packs"], app2.extensions["crosswalk"])
    fresh = store2.get(slug)
    assert fresh is not None
    assert fresh.name == "Restart proof"
    assert len(fresh.revisions) == 1
    by_key = {m.key: m for m in fresh.measurements}
    assert by_key["wall_a.length"].verification_status == "confirmed"
    assert by_key["wall_b.length"].verification_status == "unverified"
    store2.db.close()
    app2.extensions["db_engine"].dispose()


def test_sqlite_file_contains_no_plaintext_secrets(template_db):
    raw = sqlite3.connect(str(template_db))
    hashes = raw.execute("SELECT password_hash FROM users "
                         "WHERE password_hash IS NOT NULL").fetchall()
    raw.close()
    assert hashes, "template has an admin"
    for (h,) in hashes:
        assert h.startswith("$argon2id$"), "only Argon2id hashes may be stored"
        assert "test-password" not in h


def test_populated_database_upgrades_stepwise_from_first_revision(tmp_path):
    """Regression: a POPULATED database at the first revision must upgrade
    through every later migration (SQLite rejects adding NOT NULL columns
    without constant defaults on populated tables; fresh creates hid it)."""
    from alembic import command
    from sqlalchemy import text
    from webapp.migrate import alembic_config
    path = tmp_path / "stepwise.sqlite"
    command.upgrade(alembic_config(str(path)), "12bbbb9ae1e8")
    engine = make_engine(str(path))
    with engine.connect() as conn:
        conn.execute(text(
            "INSERT INTO price_book (sku, item, unit, cost, supplier, "
            "quoted_on, confidence) VALUES ('STEP-1', 'Stepwise item', "
            "'ea', '4.00', 'Golden', '2026-08-01', 'confirmed')"))
        conn.execute(text(
            "INSERT INTO users (public_id, email, role, status, "
            "session_epoch, failed_logins, created_at) VALUES "
            "('abc123', 'step@test.local', 'admin', 'active', 0, 0, "
            "'2026-08-01 00:00:00')"))
        conn.commit()
    engine.dispose()
    migrate_mod.upgrade_to_head(str(path))
    assert migrate_mod.current_revision(str(path)) == \
        migrate_mod.head_revision(str(path))
    engine = make_engine(str(path))
    with engine.connect() as conn:
        row = conn.execute(text(
            "SELECT cost, active, updated_at FROM price_book "
            "WHERE sku='STEP-1'")).one()
        assert row[0] == "4.00"
        assert row[1] == 1
        assert row[2] is not None
    engine.dispose()


def test_backup_restore_cycle(db_path, app):
    """The documented restore flow: back up, damage, copy the backup over,
    reopen intact."""
    from sqlalchemy import text
    dest = backup_database(str(db_path), label="restore-test")
    engine = make_engine(str(db_path))
    with engine.connect() as conn:
        conn.execute(text("UPDATE jobs SET name = 'DAMAGED'"))
        conn.commit()
    engine.dispose()
    app.extensions["db_engine"].dispose()
    shutil.copy2(dest, db_path)
    engine = make_engine(str(db_path))
    with engine.connect() as conn:
        names = [r[0] for r in conn.execute(text("SELECT name FROM jobs"))]
    engine.dispose()
    assert "DAMAGED" not in names
    assert any("Kitchen remodel" in n for n in names)
