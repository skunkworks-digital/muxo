# In-house messaging delivery architecture

**Phase 1: durable, consent-gated outbox and MIME construction.** No transport worker,
public send API, hardware connection or live mail relay is activated by this change.

- Own the SMS hardware gateway and email relay; carrier subscriptions and delivery
  authorisation remain separate commercial dependencies.
- Use a dedicated PostgreSQL database for messaging, separate from the CAMARA test
  identity database and the legacy SMS prototype. Initialise only in a controlled
  migration. No seed records or recipient identities are included.
- An authenticated service derives the actual tenant from server-side authorisation.
  It must verify consent evidence with the authorised system of record, including
  channel and purpose, before calling the outbox library. Do not expose these
  functions directly as client-controlled endpoints.
- The outbox stores opaque recipient, payload and consent evidence references only.
  Resolve them from a protected tenant-scoped store; no customer information is
  accepted by the CAMARA sandbox. The database must have encrypted storage, restricted
  access, retention and backup policies.
- Duplicate submission with the same tenant and idempotency ID returns the original
  queued job. Changed content is rejected; revocation suppresses pending work.
- The email message builder constructs one recipient per envelope and rejects
  header injection. It does not connect to the network.

## Production gates

1. Implement authenticated tenant/organisation membership and server-side reference
   resolution; complete a threat model and consent/suppression review.
2. Replace the legacy in-memory SMS stores with durable job, segment, receipt and
   deduplication records; remove PDU/message logs and bound modem response times.
3. Add a separate leased worker that rechecks consent at dispatch, enforces rate
   and spend budgets, handles uncertain delivery without automatic duplicate
   retries, and records delivery receipts. Use a verified sender, provider-approved
   SIMs and a self-hosted SMTP relay with verified TLS and authenticated submission.
4. Configure and verify domain authentication (SPF, DKIM, DMARC), bounce and unsubscribe
   handling, and recipient-level suppression. Obtain infrastructure and carrier approvals.
5. Test offline first, then perform a specifically authorised opt-in hardware/relay
   smoke test. No bulk delivery until those tests and operating controls pass.

Existing prototype SMS sender remains separate and is not claimed production-ready.
