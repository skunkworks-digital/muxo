# Muxo release readiness

## Internal alpha 0.4.0-alpha.1 — 28 December 2026

**Release scope:** in-house, self-hosted developer sandbox. No live carrier connections or customer-number lookups. The simulated test domain is intentionally restricted to fictional identities; it is not a source of subscriber information.

| Component | Evidence / status |
| --- | --- |
| API gateway and developer portal | Present on main; see [sandbox runbook](../gateway/README.md). |
| PostgreSQL persistence and sandbox API contracts | [Sandbox CI passed](https://github.com/skunkworks-digital/muxo/actions/runs/52307680929) for commit `17e30fe6ab155279fff0d3a0c7d4e6c7682f1b6e`. |
| Cell C onboarding configuration | [Onboarding CI passed](https://github.com/skunkworks-digital/muxo/actions/runs/52307681057) for the same commit. Configuration checks do not establish carrier access. |
| Public project website | [Pages build and deployment passed](https://github.com/skunkworks-digital/muxo/actions/runs/52299241734); this is the static website, not deployment of the gateway. |
| Entra application management | Code and simulated token tests present. Live registration, assigned-user and unassigned-user tests pending. |
| Developer subscriptions and metering | PR #20 merged: explicitly provisioned monthly owner-account quota, persisted counters, suspension and portal summary. Alpha 0.4.0 adds transactional request-level usage events. No monetary billing enabled. |
| In-house messaging | PR #21 merged: consent-gated delivery outbox and MIME construction. External transport not enabled. |
| Operator APIs | Disabled; confirmed entitlement, consent, secure token handling and commercial agreement pending. |
| Shared/production gateway | Not verified or approved. Keep it loopback-only. |

## Current release evidence

- PR #16 already merged; PR #19 repaired the duplicate CI trigger and passed both checks. PR #22 merged after both checks passed on its rebased head.
- Local integrated suite: 42 pytest cases and 6 subtests passed; React production build and portal JavaScript validation passed. PostgreSQL/Compose and Cell C checks passed on the exact release code commit `17e30fe6ab155279fff0d3a0c7d4e6c7682f1b6e`.
- Documentation-only evidence updates do not change the validated runtime tree.

- [Main branch sandbox workflow history](https://github.com/skunkworks-digital/muxo/actions/workflows/muxo-sandbox.yml?query=branch%3Amain)
- [Main branch onboarding workflow history](https://github.com/skunkworks-digital/muxo/actions/workflows/cellc-onboarding.yml?query=branch%3Amain)
- [All Actions runs](https://github.com/skunkworks-digital/muxo/actions)

A historical green run does not certify a different commit. Before promotion, match the successful workflow head SHA to the exact main commit being released. CI must validate API contracts, authentication and authorisation, test-database persistence and Compose readiness. Preserve the failure logs; do not promote on a failing or incomplete check.

## Next acceptance gates

- [ ] Register the approved single-tenant Entra API and SPA; test sign-in, assignment, owner isolation, revocation and persistence after reconnecting.
- [ ] Approve organisation-level account model, prices, invoicing, tax and payment processing before enabling paid billing.
- [ ] Review retention, consent, privacy, external rate limiting, TLS and monitoring before shared sandbox access.
- [ ] Obtain documented carrier sandbox entitlement and approved API contracts before any operator adapter or live request.
- [ ] Validate an authorised target host, backups, restore procedure and rollback before any deployment of the gateway.

See [Cell C onboarding](cellc-open-gateway.md) and [sandbox operation instructions](../gateway/README.md).
