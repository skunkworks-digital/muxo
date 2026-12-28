import os
import time
from types import SimpleNamespace
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from gateway.app import create_app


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
