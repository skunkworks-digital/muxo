"""Optional single-tenant Entra management plane. Sandbox keys cannot administer apps."""

import os
from hashlib import sha256
from typing import Literal
from uuid import UUID, uuid4

import jwt
from fastapi import Depends, HTTPException, Request
from phonenumbers import (
    NumberParseException,
    PhoneNumberFormat,
    carrier,
    format_number,
    is_valid_number,
    parse,
    region_code_for_number,
)
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Column, MetaData, String, Table, select

registry = MetaData()
apps = Table(
    "muxo_sandbox_apps",
    registry,
    Column("id", String(36), primary_key=True),
    Column("owner", String(64), nullable=False, index=True),
    Column("name", String(60), nullable=False),
)


class Registration(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,59}$")


class PhoneNumberInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    phoneNumber: str = Field(max_length=40, pattern=r"^\+?[0-9 ().-]+$")


class PhoneNumberValidation(BaseModel):
    valid: bool
    e164: str | None = None
    region: str | None = None
    originalCarrier: str | None = None
    lineStatus: Literal["not_checked"] = "not_checked"


def install(app, clients, issue, key_dependency):
    values = [os.getenv("MUXO_" + name + "_ID") for name in ("TENANT", "API", "SPA")]
    if not any(values):
        return
    if not all(values):
        raise ValueError("Configure all three Entra identifiers")
    tenant, audience, spa = [str(UUID(v)) for v in values]
    if len({tenant, audience, spa}) != 3:
        raise ValueError("Use separate tenant, API and SPA IDs")
    base = "https://login.microsoftonline.com/" + tenant
    keys = jwt.PyJWKClient(base + "/discovery/v2.0/keys", timeout=5)
    db = app.state.db
    registry.create_all(db)
    app.state.management_enabled = True

    def principal(request: Request, credential=key_dependency):
        if not credential:
            raise HTTPException(401)
        token = credential.credentials
        try:
            header = jwt.get_unverified_header(token)
            if header.get("alg") != "RS256" or not header.get("kid"):
                raise HTTPException(401)
            key = keys.get_signing_key_from_jwt(token)
            data = jwt.decode(
                token,
                key.key,
                algorithms=["RS256"],
                audience=audience,
                issuer=base + "/v2.0",
                options={
                    "require": ["exp", "nbf", "iat", "tid", "oid", "azp", "ver"],
                    "strict_aud": True,
                },
            )
            if data["tid"] != tenant or data["ver"] != "2.0" or data["azp"] != spa:
                raise HTTPException(401)
            owner = sha256(
                (tenant + ":" + str(UUID(str(data["oid"])))).encode()
            ).hexdigest()
        except jwt.exceptions.PyJWKClientConnectionError:
            raise HTTPException(503) from None
        except (jwt.PyJWTError, ValueError, TypeError):
            raise HTTPException(401) from None
        if "applications.manage" not in str(
            data.get("scp", "")
        ).split() or "Muxo.Developer" not in (
            data.get("roles") if isinstance(data.get("roles"), list) else []
        ):
            raise HTTPException(403)
        request.state.tenant = owner
        request.state.operation = "management:" + request.scope["route"].name
        return owner

    identity = Depends(principal)

    @app.get("/identity/config", include_in_schema=False)
    def config():
        return {"tenant": tenant, "spa": spa, "api": audience}

    @app.post(
        "/phone-number/validate",
        response_model=PhoneNumberValidation,
        dependencies=[identity],
    )
    def validate_number(body: PhoneNumberInput):
        try:
            number = parse(body.phoneNumber, "ZA")
        except NumberParseException:
            return PhoneNumberValidation(valid=False)
        if not is_valid_number(number):
            return PhoneNumberValidation(valid=False)
        return PhoneNumberValidation(
            valid=True,
            e164=format_number(number, PhoneNumberFormat.E164),
            region=region_code_for_number(number),
            originalCarrier=carrier.name_for_number(number, "en") or None,
        )

    @app.get("/subscription")
    def subscription(owner=identity):
        from gateway.commerce import status

        with db.connect() as conn:
            return status(conn, owner)

    @app.get("/applications")
    def listing(owner=identity):
        with db.connect() as conn:
            rows = conn.execute(
                select(apps.c.id, apps.c.name)
                .where(apps.c.owner == owner)
                .order_by(apps.c.name)
            )
            return [dict(row) for row in rows.mappings()]

    @app.post("/applications", status_code=201)
    def register(body: Registration, owner=identity):
        record = {"id": str(uuid4()), "name": body.name}
        with db.begin() as conn:
            conn.execute(apps.insert().values(**record, owner=owner))
        return record

    def change(app_id, owner, rotate):
        with db.begin() as conn:
            ident = str(app_id)
            record = conn.execute(
                select(apps.c.id)
                .where(apps.c.id == ident, apps.c.owner == owner)
                .with_for_update()
            ).first()
            if not record:
                raise HTTPException(404)
            partition = "app_" + ident
            conn.execute(clients.delete().where(clients.c.tenant == partition))
            if rotate:
                token = issue(
                    db,
                    partition,
                    ["number-verification:verify", "sim-swap:check"],
                    transaction=conn,
                )
                return {"key": token, "expiresIn": 28800}
            return {"revoked": True}

    @app.post("/applications/{app_id}/rotate")
    def rotate(app_id: UUID, owner=identity):
        return change(app_id, owner, True)

    @app.delete("/applications/{app_id}/key")
    def revoke(app_id: UUID, owner=identity):
        return change(app_id, owner, False)
