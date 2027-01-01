# Muxo developer sandbox

Run independently of the SMS backend. This is an internal alpha. No operator credentials, SMS jobs, device discovery, subscriber lookup or live mode exist in this service.

## Start on a private workstation

From the repository root, set MUXO_DB_PASSWORD to a fresh random URL-safe password through your secret manager. Keep it out of source control and logs. The Compose database is dedicated to this service. Never point it at the SMS or production database.

```sh
docker compose -f compose.sandbox.yaml up -d --build --wait
docker compose -f compose.sandbox.yaml exec gateway python -m gateway.app issue my-team
```

Open http://127.0.0.1:8080 and paste the one-time display of the key. It expires in eight hours. Clear the session afterwards. For a read-only reviewer, append --scope audit:read. For narrower app access use --scope number-verification:verify or --scope sim-swap:check. The lifetime option --hours accepts 1 through 168. To invalidate all keys for my-team, replace issue my-team with revoke-all my-team. Only trusted host operators may run these commands.

The PostgreSQL volume retains key digests and tenant audit records through restarts. Stop with docker compose -f compose.sandbox.yaml down. Keep the volume. Restrict access to the Docker host and back up the volume before upgrades.

## Supported subset

| Reference | Operation | Sandbox behaviour |
| --- | --- | --- |
| [CAMARA Number Verification 2.1.1](https://github.com/camaraproject/NumberVerification/releases/tag/r4.2) | POST /number-verification/v2/verify | Plain phoneNumber only. Device A matches. |
| [CAMARA SIM Swap 2.2.0](https://github.com/camaraproject/SimSwap/releases/tag/r4.3) | POST /sim-swap/v2/check | Required phoneNumber. Optional maxAge is 1–2400 hours, default 240 inclusive. |

Only +12025550100 and +12025550101 are accepted. These fictional test identities have fixed swap ages of 3 and 720 hours. Never submit customer data. Responses are simulated. The portal does not persist keys. GET /openapi.json describes the implemented API. Requests require JSON with Content-Length up to 2048 bytes. Pass Authorization with a Bearer key. Per-key quota is 60 authorised requests per UTC minute. The gateway returns a unique x-request-id and accepts a restricted x-correlator. GET /sandbox/events shows the latest 50 events for the key's tenant, excluding the current request. Events record authenticated operations, status, time and request ID, never the request body or key.

This subset uses locally issued keys in place of operator OAuth and network authentication. It does not establish CAMARA certification or provider entitlement. No hashed-number verification, date retrieval or subscriptions. Keep loopback-only until Entra identity, consent handling, TLS, external rate limiting, retention policy and security review are complete.

## Tests

Use Python 3.12 in an isolated environment. Install gateway/requirements.txt, pytest and httpx. Run python -m pytest -q tests/test_gateway.py. Default tests use temporary SQLite files. MUXO_TEST_DB may point to a disposable PostgreSQL database only. The CI workflow also starts the Compose stack and checks its HTTP endpoints.

## Optional Microsoft Entra application management

Use two single-tenant registrations. The API must issue v2 access tokens, expose api://<API ID>/applications.manage as a delegated scope and define the Muxo.Developer user role. Assign only approved developers. Grant the SPA that delegated scope. Register the exact portal origin with a trailing slash as an SPA redirect URI. Use HTTPS for shared deployments. Never add a client secret to the SPA.

Set MUXO_TENANT_ID, MUXO_SPA_ID and MUXO_API_ID to their GUIDs before starting Compose. All unset leaves management disabled. Partial configuration stops startup. The hosted release dashboard is separate from the portal. Use the portal root for login. Disable query-string logging on any upstream proxy.

The console uses authorisation code with PKCE, a short-lived state check and an in-memory access token. End local session clears this page without signing out of Microsoft globally. Application names and ownership persist in PostgreSQL. Each application has one active eight-hour sandbox key for the two simulated operations. Rotation invalidates its predecessor. Revocation leaves registration and history intact. Management events use an owner partition. A sandbox key cannot administer apps or read audit logs.

Before enabling shared access, verify assigned and unassigned users, cross-owner denial, sign-out and fresh sign-in against the real directory. Automated tests use ephemeral signing keys and a substituted signing-key resolver. No live Microsoft session or operator integration is exercised.

### Offline phone number validation

Signed-in developers can validate a number from **My applications** or send
`POST /phone-number/validate` with a JSON `phoneNumber` string. South African
national numbers default to `ZA`. Use international notation beginning with
`+` for other countries. The route uses the Python port of
[Google libphonenumber](https://github.com/google/libphonenumber) to check
numbering-plan validity and return E.164 format, region and original carrier
metadata when available. The response always reports `lineStatus: "not_checked"`.
Number data is processed locally without carrier requests or storing the input
in the gateway audit. The audit records the operation and status. Validation
does not consume CAMARA sandbox quota.


## Developer subscription and usage controls

Managed applications share one monthly sandbox quota per authenticated developer account
(the existing single-tenant Entra tenant + object-ID owner partition). This is not
yet an external organisation or reseller tenancy model. Local operator-issued
test keys remain separate, for private diagnostics only.

After an authorised user registers an application, a trusted host operator can grant
that owner's current UTC-month quota:

```sh
docker compose -f compose.sandbox.yaml exec gateway python -m gateway.commerce <registered-app-uuid> --quota <approved-limit>
```

Set an approved quota explicitly; no commercial price is assumed. Append `--disabled`
to suspend the account's managed API access. Quota changes cannot reset usage or
reduce the limit below recorded consumption. No entitlement is automatically
renewed at the UTC month boundary. Application key rotation does not reset usage.
Authenticated attempted operations are reserved atomically before handler execution;
schema failures after authorisation may consume quota. Invalid credentials,
unauthorised scopes and rejected quota requests do not consume quota.
`GET /subscription` and the signed-in portal read the persisted current month's
quota and operation counters. They do not expose another owner's account.
No invoices, payment collection, monetary charges or live operator calls are enabled.

As of alpha 0.4.0, every admitted managed API request also creates a durable
usage event in the same transaction as its quota reservation. Each event stores
the server-generated request ID, owner partition, application, UTC month,
operation, timestamp and one unit. Denied requests create no usage event.
No request body, subscriber number or key is stored. Existing historical
aggregate counters are preserved; pre-upgrade events are not fabricated.
