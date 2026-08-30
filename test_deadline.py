import unittest
from datetime import datetime, timedelta, timezone

from deadline import minutes_until_deadline


class DeadlineTest(unittest.TestCase):
    now = datetime(2026, 8, 30, 22, 30, tzinfo=timezone(timedelta(hours=7)))

    def test_today_and_tomorrow(self):
        self.assertEqual(minutes_until_deadline("23h00 hôm nay", self.now), 30)
        self.assertEqual(minutes_until_deadline("07:00 ngày mai", self.now), 510)

    def test_invalid_or_elapsed_deadlines(self):
        for text in ("tối nay", "23:60 hôm nay", "22:30 hôm nay", "20:00 hôm nay"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                minutes_until_deadline(text, self.now)
        with self.assertRaises(ValueError):
            minutes_until_deadline("07:00 ngày mai", self.now.replace(tzinfo=None))
