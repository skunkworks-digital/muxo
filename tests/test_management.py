import os
import time
from types import SimpleNamespace
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from gateway.app import create_app
from gateway.commerce import configure


@pytest.fixture
def management(monkeypatch, tmp_path):
    tenant, api, spa, owner = [str(uuid4()) for _ in range(4)]
    for kind, value in zip(["TENANT", "API", "SPA"], [tenant, api, spa], strict=True):
        monkeypatch.setenv("MUXO_" + kind + "_ID", value)
    signing = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(
        jwt.PyJWKClient,
        "get_signing_key_from_jwt",
        lambda self, token: SimpleNamespace(key=signing.public_key()),
    )

    def headers(**changes):
        now = int(time.time())
        payload = {
            "iss": "https://login.microsoftonline.com/" + tenant + "/v2.0",
            "aud": api,
            "azp": spa,
            "tid": tenant,
            "oid": owner,
            "ver": "2.0",
            "exp": now + 360,
            "iat": now,
            "nbf": now - 1,
            "scp": "applications.manage",
            "roles": ["Muxo.Developer"],
        }
        payload.update(changes)
        token = jwt.encode(payload, signing, algorithm="RS256", headers={"kid": "test"})
        return {"Authorization": "Bearer " + token}

    url = os.getenv("MUXO_TEST_DB") or "sqlite:///" + str(tmp_path / "identity.db")
    app = create_app(url)
    with TestClient(app) as c:
        yield c, headers, url
    app.state.db.dispose()


@pytest.mark.parametrize(
    "claim,expected",
    [
        ("tid", 401),
        ("aud", 401),
        ("iss", 401),
        ("azp", 401),
        ("ver", 401),
        ("oid", 401),
        ("scp", 403),
        ("roles", 403),
        ("exp", 401),
    ],
)
def test_denied(management, claim, expected):
    c, headers, _ = management
    assert (
        c.get(
            "/applications",
            headers=headers(**{claim: 1 if claim == "exp" else "wrong"}),
        ).status_code
        == expected
    )


def test_offline_number_validation(management):
    c, headers, _ = management
    path = "/phone-number/validate"
    body = {"phoneNumber": "+1 (202) 555-0100"}

    assert c.post(path, json=body).status_code == 401
    assert c.post(path, json=body, headers=headers(roles=[])).status_code == 403
    invalid_input = c.post(path, json={"phoneNumber": "invalid"}, headers=headers())
    assert invalid_input.status_code == 400

    result = c.post(path, json=body, headers=headers())
    assert result.status_code == 200
    assert result.json() == {
        "valid": True,
        "e164": "+12025550100",
        "region": "US",
        "originalCarrier": None,
        "lineStatus": "not_checked",
    }
    invalid = c.post(path, json={"phoneNumber": "+1 202"}, headers=headers())
    assert invalid.status_code == 200
    assert invalid.json() == {
        "valid": False,
        "e164": None,
        "region": None,
        "originalCarrier": None,
        "lineStatus": "not_checked",
    }
    assert c.get("/subscription", headers=headers()).json()["used"] == 0


def test_lifecycle(management):
    c, headers, url = management
    h = headers()
    assert c.get("/applications").status_code == 401
    assert c.post("/applications", json={"name": " "}, headers=h).status_code == 400
    record = c.post("/applications", json={"name": "Internal QA"}, headers=h).json()
    path = "/applications/" + record["id"]
    other = headers(oid=str(uuid4()))
    assert c.get("/applications", headers=other).json() == []
    assert c.post(path + "/rotate", json={}, headers=other).status_code == 404
    assert c.delete(path + "/key", headers=other).status_code == 404
    with TestClient(create_app(url)) as fresh:
        assert fresh.get("/applications", headers=h).json() == [record]
        fresh.app.state.db.dispose()

    def rotate():
        r = c.post(path + "/rotate", json={}, headers=h)
        assert r.headers["cache-control"] == "no-store"
        return {"Authorization": "Bearer " + r.json()["key"]}

    def check(key):
        return c.post(
            "/sim-swap/v2/check", json={"phoneNumber": "+12025550100"}, headers=key
        ).status_code

    first = rotate()
    assert check(first) == 403
    configure(c.app.state.db, record["id"], 10)
    assert check(first) == 200
    assert c.get("/applications", headers=first).status_code == 401
    assert c.get("/sandbox/events", headers=first).status_code == 403
    second = rotate()
    assert check(first) == 401 and check(second) == 200
    assert c.delete(path + "/key", headers=h).status_code == 200
    assert check(second) == 401


def test_partial_config(monkeypatch, tmp_path):
    monkeypatch.setenv("MUXO_API_ID", str(uuid4()))
    monkeypatch.delenv("MUXO_TENANT_ID", raising=False)
    with pytest.raises(ValueError):
        create_app("sqlite:///" + str(tmp_path / "partial.db"))


def test_shared_subscription_metering(management):
    from sqlalchemy import select
    from gateway.commerce import usage_events
    c, headers, url = management
    h, other = headers(), headers(oid=str(uuid4()))
    first = c.post("/applications", json={"name": "First"}, headers=h).json()
    second = c.post("/applications", json={"name": "Second"}, headers=h).json()
    assert c.get("/subscription").status_code == 401
    assert c.get("/subscription", headers=h).json()["enabled"] is False
    configure(c.app.state.db, first["id"], 2)

    def key(app):
        result = c.post("/applications/" + app["id"] + "/rotate", json={}, headers=h)
        return {"Authorization": "Bearer " + result.json()["key"]}

    k1, k2 = key(first), key(second)
    assert c.get("/subscription", headers=k1).status_code == 401
    r1 = c.post("/number-verification/v2/verify", json={"phoneNumber": "+12025550100"}, headers=k1)
    r2 = c.post("/sim-swap/v2/check", json={"phoneNumber": "+12025550100"}, headers=k2)
    assert r1.status_code == r2.status_code == 200
    new_key = key(first)
    result = c.post("/sim-swap/v2/check", json={"phoneNumber": "+12025550100"}, headers=new_key)
    assert result.status_code == 429
    assert int(result.headers["Retry-After"]) > 0
    actual = c.get("/subscription", headers=h).json()
    assert actual["used"] == 2 and actual["quota"] == 2
    assert actual["numberVerification"] == actual["simSwap"] == 1
    assert actual["billingEnabled"] is False
    assert c.get("/subscription", headers=other).json()["used"] == 0
    with TestClient(create_app(url)) as fresh:
        assert fresh.get("/subscription", headers=h).json() == actual
        fresh.app.state.db.dispose()
    with pytest.raises(ValueError):
        configure(c.app.state.db, second["id"], 1)
    configure(c.app.state.db, second["id"], 5, enabled=False)
    assert c.post("/sim-swap/v2/check", json={"phoneNumber": "+12025550100"}, headers=k2).status_code == 403
    assert c.get("/subscription", headers=h).json()["used"] == 2
    with c.app.state.db.connect() as conn:
        rows = conn.execute(select(usage_events).where(
            usage_events.c.application_id.in_([first["id"], second["id"]])
        )).mappings().all()
    assert len(rows) == 2
    assert {row["request_id"] for row in rows} == {
        r1.headers["x-request-id"], r2.headers["x-request-id"]
    }
    assert {row["application_id"] for row in rows} == {first["id"], second["id"]}
    assert len({row["owner"] for row in rows}) == 1
    assert sum(row["units"] for row in rows) == 2
