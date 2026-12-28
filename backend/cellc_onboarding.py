"""Cell C Open Gateway onboarding boundary.

No subscriber or location requests are supported by this module.
Provider-issued entitlements and an independently reviewed consent flow
are prerequisites for any future production adapter.
"""
from dataclasses import dataclass
from typing import Mapping
from urllib.parse import urlsplit


@dataclass(frozen=True)
class CellCOnboarding:
    sandbox_url: str = ""
    client_id: str = ""

    @classmethod
    def from_environment(cls, env: Mapping[str, str]) -> "CellCOnboarding":
        return cls(
            sandbox_url=env.get("CELLC_SANDBOX_URL", "").strip(),
            client_id=env.get("CELLC_CLIENT_ID", "").strip(),
        )

    def readiness(self) -> dict:
        missing = []
        try:
            url = urlsplit(self.sandbox_url)
            valid_url = (
                url.scheme == "https"
                and bool(url.hostname)
                and not url.username
                and not url.password
                and not url.query
                and not url.fragment
            )
            _ = url.port
        except ValueError:
            valid_url = False
        if not valid_url:
            missing.append("operator-issued_https_sandbox_url")
        if not self.client_id:
            missing.append("operator-issued_client_id")
        return {
            "operator": "Cell C",
            "state": "awaiting_entitlement_review",
            "configuration_complete": not missing,
            "missing": missing,
            "live_requests_enabled": False,
            "requested_products": ["number-verification", "sim-swap"],
        }
