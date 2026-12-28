"""Durable SMS/email outbox boundary, not a delivery worker.

Only trusted backend callers may supply an authenticated tenant and verified consent
evidence. Recipient and payload references resolve in a separate authorised store.
No recipient addresses, message bodies, credentials or transport calls here.
"""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import Boolean, Column, MetaData, String, Table, select, update
from sqlalchemy.exc import IntegrityError

metadata = MetaData()
consents = Table(
    "muxo_delivery_consents", metadata,
    Column("tenant", String(36), primary_key=True),
    Column("recipient", String(36), primary_key=True),
    Column("channel", String(8), primary_key=True),
    Column("purpose", String(16), primary_key=True),
    Column("evidence", String(36), nullable=False),
    Column("active", Boolean, nullable=False),
    Column("updated", String(40), nullable=False),
)
outbox = Table(
    "muxo_delivery_outbox", metadata,
    Column("tenant", String(36), primary_key=True),
    Column("idempotency", String(36), primary_key=True),
    Column("id", String(36), unique=True, nullable=False),
    Column("recipient", String(36), nullable=False),
    Column("channel", String(8), nullable=False),
    Column("purpose", String(16), nullable=False),
    Column("payload", String(36), nullable=False),
    Column("evidence", String(36), nullable=False),
    Column("status", String(16), nullable=False),
    Column("created", String(40), nullable=False),
)


def uid(value):
    return str(UUID(str(value)))


def timestamp():
    return datetime.now(UTC).isoformat()


def identity(tenant, recipient, channel, purpose):
    if channel not in {"sms", "email"} or purpose not in {"marketing", "transactional"}:
        raise ValueError("Unsupported channel or purpose")
    return dict(tenant=uid(tenant), recipient=uid(recipient), channel=channel, purpose=purpose)


def conditions(table, fields):
    return [table.c[key] == value for key, value in fields.items()]


def record_consent(db, tenant, recipient, channel, purpose, evidence, active):
    """Evidence is a verified reference from the consent authority, never self-attested by clients."""
    if not isinstance(active, bool):
        raise ValueError("Consent state must be boolean")
    fields = identity(tenant, recipient, channel, purpose)
    evidence = uid(evidence)
    with db.begin() as conn:
        where = conditions(consents, fields)
        existing = conn.execute(select(consents).where(*where).with_for_update()).first()
        values = dict(evidence=evidence, active=active, updated=timestamp())
        if existing:
            conn.execute(update(consents).where(*where).values(**values))
        else:
            conn.execute(consents.insert().values(**fields, **values))
        if not active:
            conn.execute(update(outbox).where(*conditions(outbox, fields),
                         outbox.c.status == "queued").values(status="suppressed"))


def enqueue(db, tenant, recipient, channel, purpose, payload, idempotency):
    """Return a durable job ID; no external communication is performed."""
    fields = identity(tenant, recipient, channel, purpose)
    fields["payload"] = uid(payload)
    key = dict(tenant=fields["tenant"], idempotency=uid(idempotency))
    where = conditions(outbox, key)

    def prior(conn):
        row = conn.execute(select(outbox).where(*where)).mappings().first()
        if row and any(row[name] != value for name, value in fields.items()):
            raise ValueError("Idempotency key reused for a different job")
        return row["id"] if row else None

    try:
        with db.begin() as conn:
            previous = prior(conn)
            if previous:
                return previous
            consent_fields = {name: fields[name] for name in ("tenant", "recipient", "channel", "purpose")}
            consent = conn.execute(select(consents).where(
                *conditions(consents, consent_fields)).with_for_update()).mappings().first()
            if not consent or not consent["active"]:
                raise PermissionError("No active verified consent for channel and purpose")
            job = str(uuid4())
            conn.execute(outbox.insert().values(**fields, idempotency=key["idempotency"], id=job,
                         evidence=consent["evidence"], status="queued", created=timestamp()))
            return job
    except IntegrityError:
        with db.connect() as conn:
            previous = prior(conn)
            if previous:
                return previous
        raise


def get_job(db, tenant, job):
    """Never query by job ID alone; omit payload and recipient references from status."""
    with db.connect() as conn:
        row = conn.execute(select(outbox.c.id, outbox.c.channel, outbox.c.status, outbox.c.created)
                           .where(outbox.c.tenant == uid(tenant), outbox.c.id == uid(job))).mappings().first()
        return dict(row) if row else None
