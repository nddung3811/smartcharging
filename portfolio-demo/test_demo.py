import unittest
from dataclasses import replace

from demo import Request, Station, confirm_offer, find_offer, rank_offers


class ChargingDemoTest(unittest.TestCase):
    def setUp(self):
        self.request = Request(24, 60, "CCS2")
        self.station = Station("A", 12, 50, "CCS2")

    def test_invalid_request_and_station_inputs(self):
        for energy in (0, -1, float("inf"), float("nan")):
            with self.subTest(energy=energy), self.assertRaises(ValueError):
                Request(energy, 60, "CCS2")
        with self.assertRaises(ValueError):
            Request(24, 0, "CCS2")
        with self.assertRaises(ValueError):
            Request(24, 60, " ")
        with self.assertRaises(ValueError):
            Station("A", -1, 50, "CCS2")
        with self.assertRaises(ValueError):
            Station("A", 12, 0, "CCS2")

    def test_offer_excludes_wrong_connector_and_missed_deadline(self):
        stations = (
            Station("Wrong connector", 1, 100, "CHAdeMO"),
            Station("Too slow", 6, 22, "CCS2"),
        )
        self.assertIsNone(find_offer(self.request, stations))
        self.assertEqual(find_offer(self.request, (*stations, self.station)), "A")

    def test_rank_only_feasible_offers_by_time_or_cost(self):
        fast = replace(self.station, unit_price_vnd=4000)
        cheap = Station("B", 20, 40, "CCS2", unit_price_vnd=2500)
        too_slow = Station("C", 50, 50, "CCS2", unit_price_vnd=1500)
        stations = (cheap, too_slow, fast)
        by_time = rank_offers(self.request, stations)
        self.assertEqual([offer.station_name for offer in by_time], ["A", "B"])
        by_cost = rank_offers(self.request, stations, priority="cheapest")
        self.assertEqual([offer.station_name for offer in by_cost], ["B", "A"])
        self.assertEqual(by_cost[0].estimated_cost_vnd, 60_000)

    def test_confirmation_requires_acceptance_and_current_availability(self):
        self.assertFalse(confirm_offer(self.request, "A", (self.station,), accepted=False))
        self.assertTrue(confirm_offer(self.request, "A", (self.station,), accepted=True))
        unavailable = replace(self.station, available=False)
        self.assertFalse(confirm_offer(self.request, "A", (unavailable,), accepted=True))
