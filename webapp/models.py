"""The complete application schema.

Design rules:

- Money and other exact decimals are stored as TEXT (stringified Decimal),
  never REAL; the engine's Decimal discipline survives the database.
- Enumerations are CHECK-constrained at the database boundary, not only in
  Python.
- Rows that may be exposed externally carry random public identifiers
  (uuid4 hex) alongside their internal integer keys.
- Secrets never land in a column: passwords are Argon2id hashes; one-time
  tokens are stored only as SHA-256 digests.
- bid_revisions and actuals are append-only by service-layer contract; no
  update or delete path exists for them in the application.

The authoritative human documentation is docs/database/schema.md.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from webapp.db import Base, utcnow


def new_public_id() -> str:
    return uuid.uuid4().hex


# --- identity / auth ---------------------------------------------------------

ROLES = ("admin", "end_user")
USER_STATUSES = ("invited", "active", "disabled")
TOKEN_PURPOSES = ("invite", "verify", "reset")


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(f"role IN {ROLES!r}", name="users_role"),
        CheckConstraint(f"status IN {USER_STATUSES!r}", name="users_status"),
        CheckConstraint("email = lower(email)", name="users_email_lower"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(32), unique=True, nullable=False, default=new_public_id)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    #: Argon2id hash only; NULL until the account is activated.
    password_hash: Mapped[str | None] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="invited")
    #: Bumped to invalidate every outstanding session for this user.
    session_epoch: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0)
    failed_logins: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime)
    invited_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime)
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime)

    tokens: Mapped[list[AuthToken]] = relationship(
        back_populates="user", cascade="all, delete-orphan",
        foreign_keys="AuthToken.user_id")


class AuthToken(Base):
    """One-time token metadata. The bearer token itself is NEVER stored;
    only its SHA-256 digest is, so a database read cannot mint a link."""

    __tablename__ = "auth_tokens"
    __table_args__ = (
        CheckConstraint(f"purpose IN {TOKEN_PURPOSES!r}", name="auth_tokens_purpose"),
        Index("ix_auth_tokens_user_purpose", "user_id", "purpose"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    purpose: Mapped[str] = mapped_column(String(16), nullable=False)
    token_hash: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False)
    issued_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)

    user: Mapped[User] = relationship(
        back_populates="tokens", foreign_keys=[user_id])


# --- communication -----------------------------------------------------------

MESSAGE_KINDS = (
    "invitation", "password_reset", "proposal_available", "job_update", "custom",
)
EMAIL_STATUSES = ("queued", "sent", "failed")


class Message(Base):
    """One application message in a customer's thread (audit record).

    user_id is always the CUSTOMER the thread belongs to. created_by_id
    is the author: an admin id for contractor messages, NULL for
    system-generated ones, and equal to user_id when the customer wrote
    it themselves. That equality is the explicit direction marker; no
    schema change was needed to support two-way messaging."""

    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint(f"kind IN {MESSAGE_KINDS!r}", name="messages_kind"),
        Index("ix_messages_user", "user_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(32), unique=True, nullable=False, default=new_public_id)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    job_id: Mapped[int | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow)

    @property
    def from_customer(self) -> bool:
        """True when the thread's customer wrote this message. Survives
        tombstoning (ids remain) and is False for admin (different id)
        and system (NULL author) messages, legacy rows included."""
        return self.created_by_id is not None \
            and self.created_by_id == self.user_id


class EmailEvent(Base):
    """One outbound email attempt, with the provider's HONEST outcome.
    Never claims delivery the provider did not report."""

    __tablename__ = "email_events"
    __table_args__ = (
        CheckConstraint(f"status IN {EMAIL_STATUSES!r}", name="email_events_status"),
        Index("ix_email_events_created", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[int | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL"))
    to_email: Mapped[str] = mapped_column(String(255), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    template: Mapped[str] = mapped_column(String(64), nullable=False)
    #: Rendered text body. In development the outbox surfaces it; tokens it
    #: contains are already single-use digest-backed links.
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    provider_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)


# --- jobs --------------------------------------------------------------------

JOB_STATUSES = ("draft", "bid", "won", "lost", "complete")


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint(f"status IN {JOB_STATUSES!r}", name="jobs_status"),
        Index("ix_jobs_owner", "owner_user_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(48), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    client_name: Mapped[str | None] = mapped_column(String(255))
    site_zip: Mapped[str] = mapped_column(String(10), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="draft")
    owner_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    settings: Mapped[JobSettingsRow | None] = relationship(
        back_populates="job", cascade="all, delete-orphan", uselist=False)
    measurements: Mapped[list[Measurement]] = relationship(
        back_populates="job", cascade="all, delete-orphan",
        order_by="Measurement.id")
    work_items: Mapped[list[WorkItemRow]] = relationship(
        back_populates="job", cascade="all, delete-orphan",
        order_by="WorkItemRow.position")
    revisions: Mapped[list[BidRevision]] = relationship(
        back_populates="job", cascade="all, delete-orphan",
        order_by="BidRevision.revision_number")


class JobSettingsRow(Base):
    """Working estimating settings for a job. Sealed revisions snapshot the
    settings they priced with; this row is only the current working state."""

    __tablename__ = "job_settings"
    __table_args__ = (
        CheckConstraint(
            "overhead_method IN ('per_labor_hour', 'pct_of_direct')",
            name="job_settings_method"),
        CheckConstraint(
            "CAST(target_margin_pct AS REAL) >= 0.0 "
            "AND CAST(target_margin_pct AS REAL) < 0.95",
            name="job_settings_margin_bound"),
        CheckConstraint(
            "CAST(contingency_pct AS REAL) >= 0.0",
            name="job_settings_contingency_nonneg"),
    )

    job_id: Mapped[int] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True)
    overhead_method: Mapped[str] = mapped_column(String(16), nullable=False)
    annual_overhead: Mapped[str | None] = mapped_column(String(32))
    annual_billable_hours: Mapped[str | None] = mapped_column(String(32))
    overhead_pct: Mapped[str | None] = mapped_column(String(32))
    contingency_pct: Mapped[str] = mapped_column(String(32), nullable=False)
    target_margin_pct: Mapped[str] = mapped_column(String(32), nullable=False)
    material_tax_rate: Mapped[str] = mapped_column(String(32), nullable=False)
    labor_taxable: Mapped[bool] = mapped_column(Boolean, nullable=False)
    burden_json: Mapped[str] = mapped_column(Text, nullable=False)
    staleness_windows_json: Mapped[str] = mapped_column(Text, nullable=False)

    job: Mapped[Job] = relationship(back_populates="settings")


# --- measurements ------------------------------------------------------------

MEASUREMENT_METHODS = (
    "manual", "laser", "lidar_roomplan", "arcore_depth",
    "rgb_metric_depth", "imported_plan",
    "photo_marker_plane", "photo_reference_taps",
)
PROVIDER_TYPES = (
    "manual", "laser", "lidar_roomplan", "arcore_depth",
    "rgb_metric_depth", "imported_plan", "external_device", "simulated",
    "photo_plane",
)
SESSION_STATUSES = ("completed", "failed")


class CaptureSession(Base):
    """One measurement-capture interaction with a provider.

    Exists for three concrete reasons: idempotent external ingestion
    (client_ref), grouping a batch of measurements with shared device and
    provider provenance, and admin provider-health visibility (last
    interaction, last error). Sessions are recorded atomically at ingestion
    time, so there is no 'open' state yet; a future streaming capture flow
    would add one deliberately."""

    __tablename__ = "capture_sessions"
    __table_args__ = (
        CheckConstraint(
            f"provider_type IN {PROVIDER_TYPES!r}",
            name="capture_sessions_provider_type"),
        CheckConstraint(
            f"status IN {SESSION_STATUSES!r}", name="capture_sessions_status"),
        Index("ix_capture_sessions_job", "job_id"),
        Index("ix_capture_sessions_provider", "provider_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(32), unique=True, nullable=False, default=new_public_id)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    provider_id: Mapped[str] = mapped_column(String(48), nullable=False)
    provider_type: Mapped[str] = mapped_column(String(24), nullable=False)
    operator_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"))
    device_info: Mapped[str | None] = mapped_column(String(255))
    #: Client-supplied idempotency key; a resubmission with the same ref
    #: returns the original session instead of duplicating measurements.
    client_ref: Mapped[str | None] = mapped_column(String(128), unique=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    accepted_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0)
    started_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)
MEASUREMENT_CONFIDENCES = ("high", "medium", "low")
VERIFICATION_STATUSES = ("unverified", "confirmed", "corrected")


class Measurement(Base):
    """A measured dimension with full provenance (the MeasurementRef
    contract, persisted). Only confirmed/corrected rows may feed the engine;
    that gate lives in the service layer and is regression-tested."""

    __tablename__ = "measurements"
    __table_args__ = (
        UniqueConstraint("job_id", "key", name="uq_measurements_job_key"),
        CheckConstraint(
            f"method IN {MEASUREMENT_METHODS!r}", name="measurements_method"),
        CheckConstraint(
            f"confidence IN {MEASUREMENT_CONFIDENCES!r}",
            name="measurements_confidence"),
        CheckConstraint(
            f"verification_status IN {VERIFICATION_STATUSES!r}",
            name="measurements_verification"),
        CheckConstraint("CAST(value AS REAL) > 0.0", name="measurements_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    value: Mapped[str] = mapped_column(String(32), nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False)
    source: Mapped[str] = mapped_column(String(255), nullable=False)
    method: Mapped[str] = mapped_column(String(24), nullable=False)
    captured_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    confidence: Mapped[str] = mapped_column(String(8), nullable=False)
    verification_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="unverified")
    device_meta: Mapped[str | None] = mapped_column(Text)
    capture_session_id: Mapped[int | None] = mapped_column(
        ForeignKey("capture_sessions.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    job: Mapped[Job] = relationship(back_populates="measurements")


class MeasureCheck(Base):
    """A photo measurement checked against a tape measure (2026-10-15): the evidence of how accurate photo
    measuring really is, collected from the contractor's own corrections. Append-only."""
    __tablename__ = "measure_checks"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"))
    measurement_key: Mapped[str] = mapped_column(String(64), nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    method: Mapped[str] = mapped_column(String(24), nullable=False)
    photo_value: Mapped[str] = mapped_column(String(32), nullable=False)
    tape_value: Mapped[str] = mapped_column(String(32), nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False)
    error: Mapped[str] = mapped_column(String(32), nullable=False)
    error_pct: Mapped[str] = mapped_column(String(32), nullable=False)
    confidence: Mapped[str] = mapped_column(String(8), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class DraftReview(Base):
    """What the contractor did with one AI draft (accuracy rule, 2026-10-18): counts, pack ids and size changes
    only, never the request text. Append-only evidence of how often drafts need fixing."""
    __tablename__ = "draft_reviews"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"))
    drafted: Mapped[int] = mapped_column(nullable=False)
    kept: Mapped[int] = mapped_column(nullable=False)
    removed: Mapped[int] = mapped_column(nullable=False)
    sizes_changed: Mapped[int] = mapped_column(nullable=False)
    questions: Mapped[int] = mapped_column(nullable=False)
    detail_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


# --- work items (working scope) ---------------------------------------------

class WorkItemRow(Base):
    __tablename__ = "work_items"
    __table_args__ = (
        Index("ix_work_items_job", "job_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    #: Stable engine identity (uuid4 hex); survives repricing.
    item_uuid: Mapped[str] = mapped_column(
        String(36), unique=True, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    assembly_id: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    inputs_json: Mapped[str] = mapped_column(Text, nullable=False)
    waste_pct_override: Mapped[str | None] = mapped_column(String(32))
    #: Where each input came from: {input_key: {"measurement": key}} or
    #: {input_key: {"entered": true}}. NULL on rows made before 2026-10-12.
    input_sources_json: Mapped[str | None] = mapped_column(Text)

    job: Mapped[Job] = relationship(back_populates="work_items")


# --- estimating history ------------------------------------------------------

REVISION_REASONS = ("sealed", "repriced", "edited")
ENGINE_SCHEMA_VERSION = 1


class BidRevision(Base):
    """An immutable priced pass. snapshot_json embeds the full priced engine
    Job (every frozen PriceRef), the sealed Rollup, and the bid-time
    GapReport, so reopening never consults today's prices or packs.
    Append-only: the service layer exposes no update or delete."""

    __tablename__ = "bid_revisions"
    __table_args__ = (
        UniqueConstraint("job_id", "revision_number", name="uq_revisions_job_number"),
        CheckConstraint("revision_number >= 1", name="revisions_number_positive"),
        CheckConstraint(f"reason IN {REVISION_REASONS!r}", name="revisions_reason"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    parent_revision_id: Mapped[int | None] = mapped_column(
        ForeignKey("bid_revisions.id", ondelete="SET NULL"))
    reason: Mapped[str] = mapped_column(String(16), nullable=False)
    label: Mapped[str] = mapped_column(String(64), nullable=False)
    book_label: Mapped[str] = mapped_column(String(64), nullable=False)
    priced_on: Mapped[date] = mapped_column(Date, nullable=False)
    engine_schema_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=ENGINE_SCHEMA_VERSION)
    snapshot_json: Mapped[str] = mapped_column(Text, nullable=False)
    # Denormalized read-only conveniences, provably derived from the snapshot.
    direct_cost: Mapped[str | None] = mapped_column(String(32))
    price: Mapped[str | None] = mapped_column(String(32))
    total: Mapped[str | None] = mapped_column(String(32))
    cost_only: Mapped[bool] = mapped_column(Boolean, nullable=False)
    quality_score: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow)

    job: Mapped[Job] = relationship(back_populates="revisions")


# --- pricing -----------------------------------------------------------------

PRICE_CONFIDENCES = ("confirmed", "escalated", "seed", "unresolved")


class PriceBookEntry(Base):
    """The CURRENT price book row per sku. Every change snapshots the prior
    values into price_book_history first, so lineage is never lost. Bid
    reproducibility does not depend on this table at all: revisions carry
    frozen snapshots."""

    __tablename__ = "price_book"
    __table_args__ = (
        CheckConstraint(
            f"confidence IN {PRICE_CONFIDENCES!r}", name="price_book_confidence"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    sku: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    item: Mapped[str] = mapped_column(String(255), nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False)
    cost: Mapped[str | None] = mapped_column(String(32))
    supplier: Mapped[str | None] = mapped_column(String(128))
    quoted_on: Mapped[date | None] = mapped_column(Date)
    confidence: Mapped[str] = mapped_column(String(16), nullable=False)
    #: Inactive rows never reach the pricing chain (they resolve unresolved).
    active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="1")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class PriceBookHistory(Base):
    """Append-only lineage of price book changes: prior values, who, when."""

    __tablename__ = "price_book_history"
    __table_args__ = (
        CheckConstraint(
            f"confidence IN {PRICE_CONFIDENCES!r}",
            name="price_book_history_confidence"),
        CheckConstraint(
            "change IN ('updated', 'deactivated', 'reactivated')",
            name="price_book_history_change"),
        Index("ix_price_book_history_sku", "sku"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    entry_id: Mapped[int] = mapped_column(
        ForeignKey("price_book.id", ondelete="CASCADE"), nullable=False)
    sku: Mapped[str] = mapped_column(String(64), nullable=False)
    item: Mapped[str] = mapped_column(String(255), nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False)
    cost: Mapped[str | None] = mapped_column(String(32))
    supplier: Mapped[str | None] = mapped_column(String(128))
    quoted_on: Mapped[date | None] = mapped_column(Date)
    confidence: Mapped[str] = mapped_column(String(16), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False)
    change: Mapped[str] = mapped_column(String(16), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    changed_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"))
    changed_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow)


class MarketIndexObservation(Base):
    """One observation of a published price index (for example BLS PPI
    construction materials, read as the FRED CSV). Display context only: the
    index never changes a price or a sealed revision. Value is Decimal-as-TEXT
    like every other number; the file hash and importer make each row traceable."""

    __tablename__ = "market_index_observations"
    __table_args__ = (
        UniqueConstraint("series_id", "observation_date",
                         name="uq_market_index_series_date"),
        Index("ix_market_index_series", "series_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    series_id: Mapped[str] = mapped_column(String(32), nullable=False)
    observation_date: Mapped[date] = mapped_column(Date, nullable=False)
    value: Mapped[str] = mapped_column(String(32), nullable=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(255))
    file_name: Mapped[str | None] = mapped_column(String(80))
    file_sha256: Mapped[str | None] = mapped_column(String(64))
    imported_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"))
    imported_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow)


class PriceCacheEntry(Base):
    __tablename__ = "price_cache"
    __table_args__ = (
        UniqueConstraint("provider", "kind", "key", "metro",
                         name="uq_price_cache_lookup"),
        CheckConstraint("kind IN ('material', 'labor')", name="price_cache_kind"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    metro: Mapped[str | None] = mapped_column(String(16))
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    as_of: Mapped[date | None] = mapped_column(Date)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow)


class MaterialPriceObservation(Base):
    """An OBSERVED candidate price from some source. NEVER automatically
    an estimating price: the active book changes only through an explicit
    admin Accept, which writes price_book via the normal
    history-snapshotting service and stamps accepted_at/by here.

    Nullable columns are NAMED GAPS, not zeros: a missing delivery_cost
    means delivery is UNKNOWN and blocks landed-cost claims; it is never
    treated as free shipping. Money is Decimal-as-TEXT throughout."""

    __tablename__ = "material_price_observations"
    __table_args__ = (
        # literal SQL: a one-element tuple repr would break SQLite
        CheckConstraint("confidence IN ('confirmed', 'seed')",
                        name="mpo_confidence"),
        Index("ix_mpo_sku", "sku"),
        Index("ix_mpo_observed", "observed_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(32), unique=True, nullable=False, default=new_public_id)
    #: Matching price_book sku when known; NULL for not-yet-linked items.
    sku: Mapped[str | None] = mapped_column(String(64))
    item: Mapped[str] = mapped_column(String(255), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    provider_ref: Mapped[str | None] = mapped_column(String(128))
    unit_price: Mapped[str] = mapped_column(String(32), nullable=False)
    uom: Mapped[str] = mapped_column(String(16), nullable=False)
    location_zip: Mapped[str | None] = mapped_column(String(10))
    availability: Mapped[str | None] = mapped_column(String(32))
    delivery_cost: Mapped[str | None] = mapped_column(String(32))
    fees: Mapped[str | None] = mapped_column(String(32))
    source_url: Mapped[str | None] = mapped_column(String(500))
    #: Canonical identity metadata: enough to tell whether two prices
    #: refer to the SAME product. All optional (named gaps when absent);
    #: attributes_json holds structured facts like grade/species/length.
    brand: Mapped[str | None] = mapped_column(String(128))
    model_number: Mapped[str | None] = mapped_column(String(128))
    upc: Mapped[str | None] = mapped_column(String(32))
    pack_quantity: Mapped[str | None] = mapped_column(String(16))
    attributes_json: Mapped[str | None] = mapped_column(Text)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow)
    valid_until: Mapped[date | None] = mapped_column(Date)
    confidence: Mapped[str] = mapped_column(String(16), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime)
    accepted_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"))
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow)
    #: Sanitized raw-evidence snapshot: allowlisted provider fields only
    #: (never headers, tokens, or account data), bounded in size, admin
    #: rendered escaped. evidence_sha256 fingerprints the snapshot so a
    #: normalization mismatch can be audited later.
    raw_evidence_json: Mapped[str | None] = mapped_column(Text)
    evidence_sha256: Mapped[str | None] = mapped_column(String(64))


class ProviderEvent(Base):
    """Append-only provider diagnostics: validation successes and
    honestly categorized failures. detail is sanitized and bounded;
    secrets never reach this table."""

    __tablename__ = "provider_events"
    __table_args__ = (
        CheckConstraint("kind IN ('success', 'failure')",
                        name="provider_events_kind"),
        Index("ix_provider_events_provider", "provider"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    #: e.g. validated / not_configured / timeout / auth / rate_limit /
    #: malformed / empty / normalization
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    detail: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow)


# --- actuals (future estimate-vs-actual; append-only) ------------------------

class Actual(Base):
    __tablename__ = "actuals"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('labor_hours', 'material_qty', 'material_cost')",
            name="actuals_kind"),
        CheckConstraint("CAST(value AS REAL) > 0.0", name="actuals_positive"),
        Index("ix_actuals_job", "job_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    revision_id: Mapped[int | None] = mapped_column(
        ForeignKey("bid_revisions.id", ondelete="SET NULL"))
    work_item_uuid: Mapped[str | None] = mapped_column(String(36))
    soc_code: Mapped[str | None] = mapped_column(String(16))
    sku: Mapped[str | None] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    value: Mapped[str] = mapped_column(String(32), nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False)
    recorded_on: Mapped[date] = mapped_column(Date, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow)


# --- customer approval of a proposal (append-only) ----------------------------

class ProposalApproval(Base):
    """A customer's approval of one sealed price version, with a typed
    signature. Append-only: a later reprice never edits an approval; the
    job page compares the approved version with the current one."""
    __tablename__ = "proposal_approvals"
    __table_args__ = (
        Index("ix_proposal_approvals_job", "job_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(32), unique=True, nullable=False, default=new_public_id)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    total: Mapped[str | None] = mapped_column(String(32))
    signer_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"))
    signer_name: Mapped[str] = mapped_column(String(128), nullable=False)
    approved_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow)


CHANGE_ORDER_STATUSES = ("sent", "approved", "declined")


class ChangeOrder(Base):
    """A priced change after the customer signed: what changed between the signed
    version and the current one, why, and the difference; the customer signs or
    declines it. Append-only like approvals (brother pilot, 2026-10-15)."""
    __tablename__ = "change_orders"
    __table_args__ = (
        Index("ix_change_orders_job", "job_id"),
        UniqueConstraint("job_id", "number", name="uq_change_orders_job_number"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(32), unique=True, nullable=False, default=new_public_id)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    from_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    to_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    delta: Mapped[str] = mapped_column(String(32), nullable=False)
    lines_json: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="sent")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)
    signer_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"))
    signer_name: Mapped[str | None] = mapped_column(String(128))


class Invoice(Base):
    """A bill for one unit (brother pilot, direction A, 2026-10-15): rate-card work items from the
    version the customer signed, at their signed amounts. Lines are frozen when issued; an invoice
    is never edited, only marked paid or void."""
    __tablename__ = "invoices"
    __table_args__ = (Index("ix_invoices_job", "job_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(32), unique=True, nullable=False, default=new_public_id)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    number: Mapped[int] = mapped_column(Integer, unique=True, nullable=False)
    unit: Mapped[str] = mapped_column(String(24), nullable=False)
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    item_ids_json: Mapped[str] = mapped_column(Text, nullable=False)
    lines_json: Mapped[str] = mapped_column(Text, nullable=False)
    total: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="sent")
    issued_on: Mapped[date] = mapped_column(Date, nullable=False)
    due_on: Mapped[date] = mapped_column(Date, nullable=False)
    paid_on: Mapped[date | None] = mapped_column(Date)
    paid_note: Mapped[str | None] = mapped_column(String(140))
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow)


# --- scheduling --------------------------------------------------------------

BLOCK_STATUSES = ("planned", "started", "completed", "cancelled")


class CrewMember(Base):
    __tablename__ = "crew_members"

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(32), unique=True, nullable=False, default=new_public_id)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    trade: Mapped[str] = mapped_column(String(64), nullable=False)
    soc_code: Mapped[str | None] = mapped_column(String(16))
    notes: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="1")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow)


class ScheduleBlock(Base):
    """One unit of PLANNED work. Actual timestamps are separate columns:
    marking started/completed never rewrites the plan, and actual labor
    HOURS only exist when a human records them in actuals."""

    __tablename__ = "schedule_blocks"
    __table_args__ = (
        CheckConstraint(f"status IN {BLOCK_STATUSES!r}",
                        name="schedule_blocks_status"),
        CheckConstraint(
            "(start_time IS NULL AND end_time IS NULL) OR "
            "(start_time IS NOT NULL AND end_time IS NOT NULL "
            "AND start_time < end_time)",
            name="schedule_blocks_times"),
        Index("ix_schedule_blocks_date", "work_date"),
        Index("ix_schedule_blocks_job", "job_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(32), unique=True, nullable=False, default=new_public_id)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    work_item_uuid: Mapped[str | None] = mapped_column(String(36))
    work_date: Mapped[date] = mapped_column(Date, nullable=False)
    start_time: Mapped[str | None] = mapped_column(String(5))   # "08:00"
    end_time: Mapped[str | None] = mapped_column(String(5))
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="planned")
    notes: Mapped[str | None] = mapped_column(Text)
    actual_started_at: Mapped[datetime | None] = mapped_column(DateTime)
    actual_completed_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow)

    job: Mapped[Job] = relationship()
    assignments: Mapped[list[ScheduleAssignment]] = relationship(
        back_populates="block", cascade="all, delete-orphan")


class ScheduleAssignment(Base):
    __tablename__ = "schedule_assignments"
    __table_args__ = (
        UniqueConstraint("block_id", "crew_member_id",
                         name="uq_schedule_assignment"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    block_id: Mapped[int] = mapped_column(
        ForeignKey("schedule_blocks.id", ondelete="CASCADE"), nullable=False)
    crew_member_id: Mapped[int] = mapped_column(
        ForeignKey("crew_members.id", ondelete="CASCADE"), nullable=False)

    block: Mapped[ScheduleBlock] = relationship(back_populates="assignments")
    crew_member: Mapped[CrewMember] = relationship()


# --- device credentials ------------------------------------------------------

DEVICE_SCOPES = ("measurements:ingest",)


class DeviceCredential(Base):
    """A registered capture client's credential. The bearer secret is shown
    exactly once at creation; only its SHA-256 digest is stored, so a
    database read cannot impersonate a device. Never a login: it
    authenticates the device API blueprint only."""

    __tablename__ = "device_credentials"
    __table_args__ = (
        CheckConstraint("scope IN ('measurements:ingest')",
                        name="device_credentials_scope"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    #: Public credential id: the lookup half of the bearer token.
    public_id: Mapped[str] = mapped_column(
        String(32), unique=True, nullable=False, default=new_public_id)
    label: Mapped[str] = mapped_column(String(128), nullable=False)
    secret_hash: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False)
    scope: Mapped[str] = mapped_column(
        String(32), nullable=False, default="measurements:ingest")
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime)
    use_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


# --- phone capture links ------------------------------------------------------

class PhoneLink(Base):
    """A short-lived link that lets a phone's browser send photos and
    measurements to ONE job, with no app install and no login (the pattern
    of a contractor texting a capture link). Only the SHA-256 digest of the
    secret is stored; the link is shown once, expires, and can be revoked.
    Everything it sends lands unverified behind the confirm gate."""

    __tablename__ = "phone_links"
    __table_args__ = (Index("ix_phone_links_job", "job_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(32), unique=True, nullable=False, default=new_public_id)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    secret_hash: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime)
    use_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class JobPhoto(Base):
    """A site photo attached to a job. The file lives under the instance
    folder; the row holds its provenance. Phones send a re-encoded JPEG,
    so location and camera metadata never reach the server."""

    __tablename__ = "job_photos"
    __table_args__ = (Index("ix_job_photos_job", "job_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(32), unique=True, nullable=False, default=new_public_id)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    phone_link_id: Mapped[int | None] = mapped_column(
        ForeignKey("phone_links.id", ondelete="SET NULL"))
    crew_link_id: Mapped[int | None] = mapped_column(
        ForeignKey("crew_links.id", ondelete="SET NULL"))
    caption: Mapped[str | None] = mapped_column(String(140))
    # Photo proof (2026-10-15): which unit the photo shows and when it was taken
    # (before, after, or condition); both empty for an ordinary site photo.
    unit: Mapped[str | None] = mapped_column(String(24))
    stage: Mapped[str | None] = mapped_column(String(12))
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow)


# --- crew day links ----------------------------------------------------------

class CrewLink(Base):
    """A crew member's own phone link (no app, no login): their assigned
    jobs, each job's steps, pick list, timer, photos, and problem reports.
    Only the secret's digest is stored; it expires and can be turned off.
    It reaches only jobs the member is scheduled on."""

    __tablename__ = "crew_links"
    __table_args__ = (Index("ix_crew_links_member", "crew_member_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(32), unique=True, nullable=False, default=new_public_id)
    crew_member_id: Mapped[int] = mapped_column(
        ForeignKey("crew_members.id", ondelete="CASCADE"), nullable=False)
    secret_hash: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime)
    use_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class StepCheck(Base):
    """A field step ticked off by the crew: which job, which work item,
    which step, who, and when. Unticking deletes the row."""

    __tablename__ = "step_checks"
    __table_args__ = (
        UniqueConstraint("job_id", "work_item_uuid", "step_index",
                         name="uq_step_checks_step"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    work_item_uuid: Mapped[str] = mapped_column(String(36), nullable=False)
    step_index: Mapped[int] = mapped_column(Integer, nullable=False)
    crew_member_id: Mapped[int | None] = mapped_column(
        ForeignKey("crew_members.id", ondelete="SET NULL"))
    checked_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow)


class TimeEntry(Base):
    """Start and finish taps from the crew. Finishing records the hours as a
    labor_hours actual, so nobody retypes a timesheet."""

    __tablename__ = "time_entries"
    __table_args__ = (Index("ix_time_entries_job", "job_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    crew_member_id: Mapped[int] = mapped_column(
        ForeignKey("crew_members.id", ondelete="CASCADE"), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)
    hours: Mapped[str | None] = mapped_column(String(16))
    actual_id: Mapped[int | None] = mapped_column(
        ForeignKey("actuals.id", ondelete="SET NULL"))


ISSUE_STATUSES = ("open", "resolved")


class JobIssue(Base):
    """A problem the crew flagged on site (a note, often with a photo),
    open until the office resolves it."""

    __tablename__ = "job_issues"
    __table_args__ = (
        CheckConstraint(f"status IN {ISSUE_STATUSES!r}", name="job_issues_status"),
        Index("ix_job_issues_job", "job_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(32), unique=True, nullable=False, default=new_public_id)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    crew_member_id: Mapped[int | None] = mapped_column(
        ForeignKey("crew_members.id", ondelete="SET NULL"))
    note: Mapped[str] = mapped_column(String(500), nullable=False)
    photo_id: Mapped[int | None] = mapped_column(
        ForeignKey("job_photos.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)

    photo: Mapped["JobPhoto | None"] = relationship()


# --- application settings ----------------------------------------------------

class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value_json: Mapped[str] = mapped_column(Text, nullable=False)
