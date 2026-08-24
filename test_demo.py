import unittest

from demo import Request, Station, find_offer


class ChargingDemoTest(unittest.TestCase):
    def setUp(self):
        self.request = Request(24, 60, "CCS2")
        self.station = Station("A", 12, 50, "CCS2")

    def test_offer_excludes_wrong_connector_and_missed_deadline(self):
        stations = (
            Station("Wrong connector", 1, 100, "CHAdeMO"),
            Station("Too slow", 6, 22, "CCS2"),
        )
        self.assertIsNone(find_offer(self.request, stations))
        self.assertEqual(find_offer(self.request, (*stations, self.station)), "A")
