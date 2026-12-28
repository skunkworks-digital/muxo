import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine

from backend.delivery_outbox import enqueue, get_job, metadata, record_consent


def test_outbox_consent_persistence_and_isolation(tmp_path):
    url = os.environ.get("MUXO_TEST_DB") or "sqlite:///" + str(tmp_path / "delivery.db")
    db = create_engine(url)
    metadata.create_all(db)
    tenant, other, recipient, evidence, payload, key = [uuid4() for _ in range(6)]
    with pytest.raises(PermissionError):
        enqueue(db, tenant, recipient, "email", "marketing", payload, key)
    record_consent(db, tenant, recipient, "email", "marketing", evidence, True)
    with pytest.raises(PermissionError):
        enqueue(db, other, recipient, "email", "marketing", payload, key)
    with pytest.raises(PermissionError):
        enqueue(db, tenant, recipient, "sms", "marketing", payload, key)
    with pytest.raises(PermissionError):
        enqueue(db, tenant, recipient, "email", "transactional", payload, key)
    job = enqueue(db, tenant, recipient, "email", "marketing", payload, key)
    assert enqueue(db, tenant, recipient, "email", "marketing", payload, key) == job
    with pytest.raises(ValueError):
        enqueue(db, tenant, recipient, "email", "marketing", uuid4(), key)
    db.dispose()
    fresh = create_engine(url)
    assert get_job(fresh, tenant, job)["status"] == "queued"
    assert get_job(fresh, other, job) is None
    record_consent(fresh, tenant, recipient, "email", "marketing", uuid4(), False)
    assert get_job(fresh, tenant, job)["status"] == "suppressed"
    with pytest.raises(PermissionError):
        enqueue(fresh, tenant, recipient, "email", "marketing", payload, uuid4())
    record_consent(fresh, tenant, recipient, "email", "marketing", uuid4(), True)
    assert get_job(fresh, tenant, job)["status"] == "suppressed"
    assert get_job(fresh, tenant, enqueue(fresh, tenant, recipient, "email", "marketing", payload, uuid4()))["status"] == "queued"
    fresh.dispose()
