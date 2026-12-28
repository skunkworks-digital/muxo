import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from gateway.app import SCOPES, VERIFY, clients, create_app, issue

A = "+12025550100"
B = "+12025550101"
NV = "/number-verification/v2/verify"
SS = "/sim-swap/v2/check"


@pytest.fixture
def api(tmp_path):
    url = os.environ.get("MUXO_TEST_DB") or "sqlite:///" + str(tmp_path / "test.db")
    app = create_app(url)
    tenant = uuid.uuid4().hex
    token = issue(app.state.db, tenant, SCOPES)
    with TestClient(app) as client:
        client.headers["Authorization"] = "Bearer " + token
        yield client, app.state.db, tenant, url
    app.state.db.dispose()


@pytest.mark.parametrize(
    "path,body,expected",
    [
        (NV, {"phoneNumber": A}, {"devicePhoneNumberVerified": True}),
        (NV, {"phoneNumber": B}, {"devicePhoneNumberVerified": False}),
        (SS, {"phoneNumber": B}, {"swapped": False}),
        (SS, {"phoneNumber": B, "maxAge": 720}, {"swapped": True}),
        (SS, {"phoneNumber": A, "maxAge": 2}, {"swapped": False}),
        (SS, {"phoneNumber": A}, {"swapped": True}),
    ],
)
def test_contract(api, path, body, expected):
    r = api[0].post(path, json=body, headers={"x-correlator": "abc-1"})
    assert r.status_code == 200 and r.json() == expected
    assert r.headers["x-correlator"] == "abc-1"
    assert r.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"phoneNumber": "+12025550199"},
        {"phoneNumber": "x"},
        {"phoneNumber": A, "maxAge": 0},
        {"phoneNumber": A, "maxAge": 2401},
        {"phoneNumber": A, "maxAge": True},
        {"phoneNumber": A, "maxAge": "2"},
        {"phoneNumber": A, "operator": "live"},
    ],
)
def test_invalid(api, body):
    r = api[0].post(SS, json=body)
    assert r.status_code == 400 and r.json()["code"] == "INVALID_ARGUMENT"
    assert "+1202" not in r.text


def test_credentials(api):
    c, db, tenant, _ = api
    token = c.headers.pop("authorization")
    assert c.post(NV, json={"phoneNumber": A}).status_code == 401
    assert (
        c.post(
            NV, json={"phoneNumber": A}, headers={"authorization": "Bearer wrong"}
        ).status_code
        == 401
    )
    with db.begin() as conn:
        assert (
            conn.scalar(select(clients.c.digest).where(clients.c.tenant == tenant))
            != token.split()[1]
        )
        conn.execute(
            update(clients).where(clients.c.tenant == tenant).values(expires=0)
        )
    assert (
        c.post(
            NV, json={"phoneNumber": A}, headers={"authorization": token}
        ).status_code
        == 401
    )


def test_permissions(api):
    c, db, tenant, _ = api
    c.headers["Authorization"] = "Bearer " + issue(db, tenant, [VERIFY])
    assert c.post(SS, json={"phoneNumber": A}).status_code == 403
    assert c.get("/sandbox/events").status_code == 403


def test_retention_and_isolation(api):
    c, db, _tenant, url = api
    request_id = c.post(NV, json={"phoneNumber": A}).headers["x-request-id"]
    other = issue(db, uuid.uuid4().hex, SCOPES)
    with TestClient(create_app(url)) as fresh:
        assert (
            fresh.get(
                "/sandbox/events", headers={"authorization": "Bearer " + other}
            ).json()
            == []
        )
        result = fresh.get("/sandbox/events", headers=c.headers)
        assert result.json()[0]["request_id"] == request_id
        assert A not in result.text and "mx_test_" not in result.text


def test_limit(api, monkeypatch):
    c, db, tenant, _ = api
    from types import SimpleNamespace

    import gateway.app as service

    monkeypatch.setattr(service, "time", SimpleNamespace(time=lambda: 600))
    with db.begin() as conn:
        conn.execute(
            update(clients).where(clients.c.tenant == tenant).values(minute=10, used=59)
        )
    assert c.post(NV, json={"phoneNumber": A}).status_code == 200
    assert c.post(NV, json={"phoneNumber": A}).status_code == 429
    service.time.time = lambda: 660
    assert c.post(NV, json={"phoneNumber": A}).status_code == 200


def test_surface(api):
    c = api[0]
    assert c.get("/health").json()["operatorConnections"] is False
    assert c.get("/portal/app.py").status_code == 404
    assert c.post("/live", json={}).status_code == 404
    assert c.post(NV, content="bad").status_code == 415
    assert c.post(NV, json={"phoneNumber": "a" * 2100}).status_code == 413
    for path in ("/", "/portal/app.js", "/portal/tokens.css", "/portal/style.css"):
        assert c.get(path).status_code == 200
    assert set(c.get("/openapi.json").json()["paths"]) == {
        NV,
        SS,
        "/health",
        "/sandbox/events",
    }
