"""Owner-account sandbox entitlements. No invoicing, payment or live delivery."""

import argparse
import os
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import Boolean, Column, Integer, MetaData, String, Table, create_engine, select, update

ledger = MetaData()
subscriptions = Table(
    "muxo_sandbox_subscriptions",
    ledger,
    Column("owner", String(64), primary_key=True),
    Column("period", String(7), primary_key=True),
    Column("quota", Integer, nullable=False),
    Column("enabled", Boolean, nullable=False),
    Column("used", Integer, nullable=False),
    Column("verify", Integer, nullable=False),
    Column("swap", Integer, nullable=False),
)
usage_events = Table(
    "muxo_sandbox_usage_events", ledger,
    Column("request_id", String(36), primary_key=True),
    Column("owner", String(64), nullable=False, index=True),
    Column("application_id", String(36), nullable=False),
    Column("period", String(7), nullable=False),
    Column("operation", String(64), nullable=False),
    Column("at", String(40), nullable=False),
    Column("units", Integer, nullable=False),
)


def period(now=None):
    date = datetime.now(UTC) if now is None else datetime.fromtimestamp(now, UTC)
    return date.strftime("%Y-%m")


def entitlement(owner, month):
    return (subscriptions.c.owner == owner) & (subscriptions.c.period == month)


def status(conn, owner, month=None):
    month = month or period()
    row = conn.execute(select(subscriptions).where(entitlement(owner, month))).mappings().first()
    if not row:
        return {"period": month, "enabled": False, "quota": None, "used": 0,
                "numberVerification": 0, "simSwap": 0, "billingEnabled": False}
    return {"period": month, "enabled": row["enabled"], "quota": row["quota"],
            "used": row["used"], "numberVerification": row["verify"],
            "simSwap": row["swap"], "billingEnabled": False}


def configure(db, app_id, quota, enabled=True, month=None):
    """Trusted host operator only; change quota without resetting consumption."""
    from gateway.management import apps

    if not isinstance(quota, int) or isinstance(quota, bool) or not 0 <= quota <= 10000000:
        raise ValueError("Quota must be an integer from 0 to 10000000")
    month = month or period()
    with db.begin() as conn:
        owner = conn.scalar(select(apps.c.owner).where(apps.c.id == str(app_id)))
        if not owner:
            raise ValueError("Unknown application")
        condition = entitlement(owner, month)
        previous = conn.execute(select(subscriptions).where(condition).with_for_update()).mappings().first()
        if previous:
            result = conn.execute(update(subscriptions).where(condition, subscriptions.c.used <= quota)
                                  .values(quota=quota, enabled=enabled))
            if result.rowcount != 1:
                raise ValueError("Quota cannot be lower than recorded consumption")
        else:
            conn.execute(subscriptions.insert().values(owner=owner, period=month, quota=quota,
                         enabled=enabled, used=0, verify=0, swap=0))
        return status(conn, owner, month)


def reserve(conn, partition, scope, now, request_id):
    """Reserve one authorised attempted operation atomically across all owner's apps."""
    from gateway.management import apps

    counters = {"number-verification:verify": subscriptions.c.verify,
                "sim-swap:check": subscriptions.c.swap}
    counter = counters.get(scope)
    if counter is None:
        raise HTTPException(403)
    owner = conn.scalar(select(apps.c.owner).where(apps.c.id == partition[4:]))
    if not owner:
        raise HTTPException(403)
    month = period(now)
    condition = entitlement(owner, month)
    result = conn.execute(update(subscriptions).where(
        condition, subscriptions.c.enabled.is_(True), subscriptions.c.used < subscriptions.c.quota
    ).values({subscriptions.c.used: subscriptions.c.used + 1, counter: counter + 1}))
    if result.rowcount == 1:
        conn.execute(usage_events.insert().values(
            request_id=request_id, owner=owner, application_id=partition[4:],
            period=month, operation=scope,
            at=datetime.fromtimestamp(now, UTC).isoformat(), units=1,
        ))
        return
    row = status(conn, owner, month)
    if not row["enabled"]:
        raise HTTPException(403)
    raise HTTPException(429, headers={"Retry-After": str(seconds_to_next_month(now))})


def seconds_to_next_month(now):
    date = datetime.fromtimestamp(now, UTC)
    year, month = (date.year + 1, 1) if date.month == 12 else (date.year, date.month + 1)
    return max(1, int(datetime(year, month, 1, tzinfo=UTC).timestamp() - now))


if __name__ == "__main__":
    from uuid import UUID
    import json

    parser = argparse.ArgumentParser(description="Manage current UTC month sandbox quotas; no billing")
    parser.add_argument("app_id", type=UUID)
    parser.add_argument("--quota", type=int, required=True)
    parser.add_argument("--disabled", action="store_true")
    args = parser.parse_args()
    db = create_engine(os.environ["MUXO_SANDBOX_DB"])
    ledger.create_all(db)
    print(json.dumps(configure(db, args.app_id, args.quota, not args.disabled)))
    db.dispose()
