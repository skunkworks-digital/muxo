# Cell C Open Gateway onboarding

App: Muxo (Skunkworks Digital). Separate credentials and provider configuration from MTN.

## Requested API access

Request Cell C's approved sandbox, current OpenAPI specifications, OAuth flows,
consent requirements, scopes, error contracts, rate limits, commercial terms,
and subsequent production approval for Number Verification and SIM Swap
in a consent-based fraud-prevention application.

The GSMA lists those products for Cell C:
https://www.gsma.com/solutions-and-impact/gsma-open-gateway/gsma_orgs/south-africa-launches-and-certifications/

No Cell C developer portal link or live API endpoint was verified in that listing.
Contact Cell C via an official business/partner channel to obtain onboarding details.

## Release gate

The configuration boundary in `backend/cellc_onboarding.py` is deliberately
disabled for live requests. No API credentials, subscriber records, phone
numbers or device identifiers belong in this repository. Before implementing
a live adapter, require provider entitlement, reviewed end-user consent,
secure server-side token storage, tenant-scoped permissions and audit controls.

Number Verification and SIM Swap are not handset-location services and do not
authorise location, subscriber identity, or cell-tower record retrieval.
No live request or recovery entitlement is established by this change.
