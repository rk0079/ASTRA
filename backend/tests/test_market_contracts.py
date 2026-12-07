import unittest

from backend.app.market_contracts import INDEXES, market_overview_payload, system_status_payload


class MarketContractTests(unittest.TestCase):
    def test_missing_provider_returns_unavailable_without_market_values(self):
        result = market_overview_payload()
        self.assertEqual(result["provider_state"], "unavailable")
        self.assertEqual(result["provider_reason"], "market_data_provider_not_configured")
        self.assertEqual([(row["name"], row["symbol"]) for row in result["indices"]], list(INDEXES))
        for row in result["indices"]:
            self.assertIsNone(row["price"])
            self.assertIsNone(row["change_percent"])
            self.assertIsNone(row["source"])
            self.assertEqual(row["state"], "unavailable")

    def test_provider_cannot_be_claimed_until_an_adapter_exists(self):
        with self.assertRaises(NotImplementedError):
            market_overview_payload(adapter_ready=True)

    def test_configured_credentials_do_not_claim_an_unimplemented_adapter(self):
        result = market_overview_payload(provider_configured=True)
        self.assertEqual(result["provider_state"], "unavailable")
        self.assertEqual(result["provider_reason"], "market_data_adapter_not_implemented")
        self.assertTrue(all(row["price"] is None for row in result["indices"]))

    def test_system_status_keeps_live_execution_disabled(self):
        result = system_status_payload()
        self.assertEqual(result["api"], "available")
        self.assertEqual(result["market_data"], "unavailable")
        self.assertEqual(result["openai"], "unavailable")
        self.assertEqual(result["database"], "unavailable")
        self.assertEqual(result["live_execution"], "disabled")


if __name__ == "__main__":
    unittest.main()

