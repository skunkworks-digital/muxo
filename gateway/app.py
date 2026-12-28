"""Standalone sandbox. No operator client or production mode."""

import argparse
import hashlib
import os
import re
import secrets
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import Depends, FastAPI, Request, Security
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import HTTPBearer
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import (
    Column,
    Integer,
    MetaData,
    String,
    Table,
    create_engine,
    select,
    update,
)
from starlette.exceptions import HTTPException

VERIFY = "number-verification:verify"
CHECK = "sim-swap:check"
SCOPES = (VERIFY, CHECK, "audit:read")
# Reserved fictional numbers. The first is the simulated device identity.
FIXTURES = {"+12025550100": 3, "+12025550101": 720}
metadata = MetaData()
clients = Table(
    "muxo_sandbox_clients",
    metadata,
    Column("digest", String(64), primary_key=True),
    Column("tenant", String(64), nullable=False),
    Column("scopes", String(160), nullable=False),
    Column("expires", Integer, nullable=False),
    Column("minute", Integer, default=0),
    Column("used", Integer, default=0),
)
events = Table(
    "muxo_sandbox_events",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("tenant", String(64), index=True),
    Column("at", String(40)),
    Column("operation", String(64)),
    Column("status", Integer),
    Column("request_id", String(36)),
)


def issue(db, tenant, scopes, hours=8, *, transaction=None):
    if (
        not re.fullmatch("[a-zA-Z0-9_-]{1,64}", tenant)
        or not scopes
        or not set(scopes) <= set(SCOPES)
        or not 1 <= hours <= 168
    ):
        raise ValueError("Invalid tenant, scope or lifetime")
    token = "mx_test_" + secrets.token_urlsafe(32)
    from contextlib import nullcontext

    with db.begin() if transaction is None else nullcontext(transaction) as conn:
        conn.execute(
            clients.insert().values(
                digest=hashlib.sha256(token.encode()).hexdigest(),
                tenant=tenant,
                scopes=" ".join(scopes),
                expires=int(time.time()) + hours * 3600,
            )
        )
    return token


class Number(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    phoneNumber: str = Field(pattern=r"^\+[1-9][0-9]{4,14}$")


class Swap(Number):
    maxAge: int = Field(240, ge=1, le=2400)


class VerificationResult(BaseModel):
    devicePhoneNumberVerified: bool


class SwapResult(BaseModel):
    swapped: bool


def error(status, code, message):
    return JSONResponse(
        {"status": status, "code": code, "message": message}, status_code=status
    )


bearer = HTTPBearer(auto_error=False)


key_dependency = Security(bearer)


def permit(scope):
    def auth(request: Request, credential=key_dependency):
        if not credential:
            raise HTTPException(401)
        digest = hashlib.sha256(credential.credentials.encode()).hexdigest()
        now = int(time.time())
        with request.app.state.db.begin() as conn:
            client = (
                conn.execute(
                    select(clients).where(clients.c.digest == digest).with_for_update()
                )
                .mappings()
                .first()
            )
            if not client or client["expires"] <= now:
                raise HTTPException(401)
            request.state.tenant = client["tenant"]
            request.state.operation = scope
            if scope not in client["scopes"].split():
                raise HTTPException(403)
            minute = now // 60
            count = client["used"] if client["minute"] == minute else 0
            if count >= 60:
                raise HTTPException(429)
            if client["tenant"].startswith("app_"):
                if not request.app.state.management_enabled:
                    raise HTTPException(403)
                from gateway.commerce import reserve

                reserve(conn, client["tenant"], scope, now, request.state.request_id)
            conn.execute(
                update(clients)
                .where(clients.c.digest == digest)
                .values(minute=minute, used=count + 1)
            )
        return client["tenant"]

    return auth


def create_app(url=None):
    db = create_engine(url or os.environ["MUXO_SANDBOX_DB"], pool_pre_ping=True)
    metadata.create_all(db)
    app = FastAPI(
        title="Muxo developer sandbox",
        version="0.4.0-alpha.1",
        docs_url=None,
        redoc_url=None,
    )
    app.state.db = db
    from gateway.commerce import ledger
    from gateway.management import install

    ledger.create_all(db)
    app.state.management_enabled = False
    install(app, clients, issue, key_dependency)
    static = Path(__file__).parent / "portal"

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        rid = str(uuid.uuid4())
        request.state.request_id = rid
        corr = request.headers.get("x-correlator", rid)
        if not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,128}", corr):
            corr = rid
            response = error(400, "INVALID_ARGUMENT", "Invalid correlator")
        elif (
            request.method == "POST"
            and request.headers.get("content-type", "").split(";")[0]
            != "application/json"
        ):
            response = error(415, "UNSUPPORTED_MEDIA_TYPE", "Use application/json")
        elif request.method == "POST" and (
            not request.headers.get("content-length", "").isdigit()
            or len(request.headers["content-length"]) > 4
            or int(request.headers["content-length"]) > 2048
            or "transfer-encoding" in request.headers
        ):
            response = error(
                413, "INVALID_ARGUMENT", "Supply Content-Length up to 2048 bytes"
            )
        else:
            response = await call_next(request)
        if hasattr(request.state, "tenant"):
            with db.begin() as conn:
                conn.execute(
                    events.insert().values(
                        tenant=request.state.tenant,
                        at=datetime.now(UTC).isoformat(),
                        operation=request.state.operation,
                        status=response.status_code,
                        request_id=rid,
                    )
                )
        response.headers.update(
            {
                "x-correlator": corr,
                "x-request-id": rid,
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'self'; connect-src 'self' https://login.microsoftonline.com; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            }
        )
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return error(400, "INVALID_ARGUMENT", "Check the sandbox request schema")

    @app.exception_handler(HTTPException)
    async def failed(request, exc):
        status = exc.status_code
        code = {
            401: "UNAUTHENTICATED",
            403: "PERMISSION_DENIED",
            404: "NOT_FOUND",
            405: "METHOD_NOT_ALLOWED",
            429: "RESOURCE_EXHAUSTED",
            400: "INVALID_ARGUMENT",
        }.get(status, "UNKNOWN")
        response = error(status, code, "Sandbox request rejected")
        if status == 401:
            response.headers["WWW-Authenticate"] = "Bearer"
        if status == 429:
            response.headers["Retry-After"] = (exc.headers or {}).get("Retry-After", str(60 - int(time.time()) % 60))
        return response

    @app.get("/", include_in_schema=False)
    def portal():
        return FileResponse(static / "index.html")

    @app.get("/portal/{asset}", include_in_schema=False)
    def assets(asset: str):
        if asset not in ("app.js", "style.css", "logo.svg", "tokens.css"):
            raise HTTPException(404)
        return FileResponse(static / asset)

    @app.get("/health")
    def health():
        with db.connect() as conn:
            conn.execute(select(1))
        return {"environment": "sandbox", "operatorConnections": False}

    @app.post(
        "/number-verification/v2/verify",
        response_model=VerificationResult,
        dependencies=[Depends(permit(VERIFY))],
    )
    def verify(body: Number):
        if body.phoneNumber not in FIXTURES:
            raise HTTPException(400)
        return {"devicePhoneNumberVerified": body.phoneNumber == "+12025550100"}

    @app.post(
        "/sim-swap/v2/check",
        response_model=SwapResult,
        dependencies=[Depends(permit(CHECK))],
    )
    def check(body: Swap):
        if body.phoneNumber not in FIXTURES:
            raise HTTPException(400)
        return {"swapped": FIXTURES[body.phoneNumber] <= body.maxAge}

    audit_dependency = Depends(permit("audit:read"))

    @app.get("/sandbox/events")
    def history(tenant=audit_dependency):
        with db.connect() as conn:
            rows = conn.execute(
                select(
                    events.c.at,
                    events.c.operation,
                    events.c.status,
                    events.c.request_id,
                )
                .where(events.c.tenant == tenant)
                .order_by(events.c.id.desc())
                .limit(50)
            )
            return [dict(row) for row in rows.mappings()]

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Manage short-lived sandbox keys locally"
    )
    parser.add_argument("action", choices=["issue", "revoke-all"])
    parser.add_argument("tenant")
    parser.add_argument("--scope", action="append", choices=SCOPES)
    parser.add_argument("--hours", type=int, default=8)
    args = parser.parse_args()
    engine = create_engine(os.environ["MUXO_SANDBOX_DB"])
    metadata.create_all(engine)
    if args.tenant.startswith("app_"):
        parser.error("Managed app partitions require Entra application management")
    if args.action == "issue":
        print(issue(engine, args.tenant, args.scope or [VERIFY, CHECK], args.hours))
    else:
        with engine.begin() as conn:
            conn.execute(clients.delete().where(clients.c.tenant == args.tenant))
