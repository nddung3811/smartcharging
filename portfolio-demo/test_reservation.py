import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from demo import Request, Station
from reservation import confirm_hold, hold_offer


class ReservationTest(unittest.TestCase):
    now = datetime(2026, 8, 30, 12, 0, tzinfo=timezone.utc)

    def setUp(self):
        self.request = Request(24, 42, "CCS2")
        self.station = Station("A", 12, 50, "CCS2", unit_price_vnd=4000)
        self.hold = hold_offer(self.request, self.station, self.now)
        self.assertIsNotNone(self.hold)

    def test_confirmation_requires_acceptance_and_a_live_hold(self):
        stations = (self.station,)
        self.assertTrue(confirm_hold(self.hold, stations, self.now, accepted=True))
        self.assertFalse(confirm_hold(self.hold, stations, self.now, accepted=False))
        self.assertFalse(
            confirm_hold(self.hold, stations, self.hold.expires_at, accepted=True)
        )

    def test_changed_availability_or_price_requires_a_new_offer(self):
        for station in (
            replace(self.station, available=False),
            replace(self.station, unit_price_vnd=5000),
        ):
            with self.subTest(station=station):
                self.assertFalse(confirm_hold(self.hold, (station,), self.now, accepted=True))

    def test_elapsed_time_can_make_the_original_deadline_infeasible(self):
        later = self.now + timedelta(minutes=2)
        self.assertFalse(
            confirm_hold(self.hold, (self.station,), later, accepted=True)
        )

    def test_hold_expires_at_the_last_feasible_start(self):
        self.assertEqual(self.hold.expires_at, self.now + timedelta(seconds=72))
        self.assertTrue(
            confirm_hold(
                self.hold,
                (self.station,),
                self.now + timedelta(seconds=71),
                accepted=True,
            )
        )

    def test_hold_uses_configured_limit_when_deadline_has_enough_slack(self):
        request = replace(self.request, minutes_until_deadline=60)
        hold = hold_offer(request, self.station, self.now)
        self.assertIsNotNone(hold)
        self.assertEqual(hold.expires_at, self.now + timedelta(minutes=5))

    def test_offer_that_finishes_exactly_at_deadline_has_no_hold_window(self):
        station = replace(self.station, power_kw=48)
        self.assertIsNone(hold_offer(self.request, station, self.now))
