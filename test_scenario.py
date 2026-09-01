import unittest

from scenario import run_scenario


class ScenarioTest(unittest.TestCase):
    def test_deadline_to_confirmation(self):
        result = run_scenario()
        self.assertEqual(result["minutes_until_deadline"], 510)
        self.assertEqual([offer["station_name"] for offer in result["offers"]], ["B", "A"])
        self.assertTrue(result["confirmed_after_acceptance"])
        self.assertFalse(result["confirmed_after_station_closes"])
        self.assertFalse(result["confirmed_after_expiry"])
