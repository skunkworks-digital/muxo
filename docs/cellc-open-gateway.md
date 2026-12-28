# Cell C Open Gateway onboarding

App: Muxo (Skunkworks Digital). Separate credentials and provider configuration from MTN.

## Requested API access

Request Cell C's approved sandbox, current OpenAPI specifications, OAuth flows,
consent requirements, scopes, error contracts, rate limits, commercial terms,
and subsequent production approval for Number Verification and SIM Swap
in a consent-based fraud-prevention application.

## Public evidence — verified 28 December 2026

| Evidence | Finding |
| --- | --- |
| [GSMA South Africa launches and certifications](https://www.gsma.com/solutions-and-impact/gsma-open-gateway/gsma_orgs/south-africa-launches-and-certifications/) | Lists Cell C Number Verification and SIM Swap as launched. Cell C's certification cell is blank and no developer-portal URL is linked. The page was last modified on 4 March 2024; it is not a current entitlement confirmation. |
| [GSMA Open Gateway API Sandbox](https://open-gateway.gsma.com/sandbox) | Separate standards-testing environment with CAMARA APIs, supporting Client Credentials, CIBA, Authorization Code and JWT Bearer flows. It is not a Cell C operator sandbox or commercial entitlement. |
| [Cell C business contact](https://www.cellc.co.za/cellc/contact-us-business) | Official business desk: business@cellc.co.za; business sales: 084 1234. Request referral to the Open Gateway / network API team. No dedicated API contact was verified. |

The self-hosted Muxo sandbox remains the default for development and uses only
fictional test identities. No external sandbox credentials or production
endpoint have been obtained. No Cell C-specific developer documentation or
sandbox entitlement was confirmed in the public research.

## Provider request checklist

- Official developer portal/contact and approved operator sandbox URL.
- Current supported API versions and OpenAPI files for Number Verification
  and SIM Swap.
- Onboarding eligibility, commercial terms, test identities, scope and
  authentication/consent requirements.
- Sandbox client provisioning, permitted test flows, error semantics,
  quotas, security requirements and production acceptance criteria.
- Data-processing and retention requirements, incident support and explicit
  approval of Muxo's intended consent-based fraud-prevention use case.

Do not use live subscriber data while these gates are outstanding.

## Release gate

The configuration boundary in `backend/cellc_onboarding.py` is deliberately
disabled for live requests. No API credentials, subscriber records, phone
numbers or device identifiers belong in this repository. Before implementing
a live adapter, require provider entitlement, reviewed end-user consent,
secure server-side token storage, tenant-scoped permissions and audit controls.

Number Verification and SIM Swap are not handset-location services and do not
authorise location, subscriber identity, or cell-tower record retrieval.
No live request or recovery entitlement is established by this change.
