"""Configuration-only tests; no network requests or subscriber data."""
import unittest

from backend.cellc_onboarding import CellCOnboarding


class CellCOnboardingTests(unittest.TestCase):
    def test_empty_configuration_is_disabled(self):
        result = CellCOnboarding.from_environment({}).readiness()
        self.assertFalse(result["configuration_complete"])
        self.assertFalse(result["live_requests_enabled"])
        self.assertEqual(len(result["missing"]), 2)

    def test_complete_configuration_remains_disabled(self):
        result = CellCOnboarding.from_environment(
            {"CELLC_SANDBOX_URL": "https://sandbox.example.invalid",
             "CELLC_CLIENT_ID": "test-configuration"}
        ).readiness()
        self.assertTrue(result["configuration_complete"])
        self.assertFalse(result["live_requests_enabled"])
        self.assertEqual(result["state"], "awaiting_entitlement_review")

    def test_invalid_urls_fail_closed(self):
        for url in (
            "http://example.invalid", "https://[broken", "https://example.invalid:bad",
            "https://user:pass@example.invalid", "https://example.invalid?a=b",
            "https://example.invalid/#fragment",
        ):
            with self.subTest(url=url):
                result = CellCOnboarding(url, "test-configuration").readiness()
                self.assertFalse(result["configuration_complete"])
                self.assertFalse(result["live_requests_enabled"])

    def test_client_id_not_exposed(self):
        result = CellCOnboarding("https://example.invalid", "private-client").readiness()
        self.assertNotIn("private-client", repr(result))


if __name__ == "__main__":
    unittest.main()
