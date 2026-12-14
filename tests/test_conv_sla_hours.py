"""CA1: business hours and SLA clocks against a written table (no Frappe)."""
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.conversations import hours, sla  # noqa: E402
from reckon_sales_agent.conversations.types import Deadlines, HoursDay, HoursSpec, SlaSpec  # noqa: E402

UTC = timezone.utc

try:
    from zoneinfo import ZoneInfo
    ZoneInfo("Asia/Dhaka")
    HAS_TZ = True
except Exception:  # Windows without tzdata
    HAS_TZ = False


def utc(*a):
    return datetime(*a, tzinfo=UTC)


def office(tz="UTC", holidays=()):
    """Mon-Fri 09:00-17:00 with a lunch break 12:00-13:00."""
    days = []
    for wd in range(5):
        days += [HoursDay(wd, 9 * 60, 12 * 60), HoursDay(wd, 13 * 60, 17 * 60)]
    return HoursSpec(tz, tuple(days), tuple(holidays))


class HoursTable(unittest.TestCase):
    def test_is_open_table(self):
        spec = office()
        rows = [
            (utc(2026, 12, 14, 9, 0), True),    # Monday opening minute
            (utc(2026, 12, 14, 11, 59), True),
            (utc(2026, 12, 14, 12, 0), False),  # lunch
            (utc(2026, 12, 14, 13, 0), True),
            (utc(2026, 12, 14, 17, 0), False),  # closing minute is closed
            (utc(2026, 12, 14, 8, 59), False),
            (utc(2026, 12, 19, 10, 0), False),  # Saturday
            (utc(2026, 12, 20, 10, 0), False),  # Sunday
        ]
        for at, want in rows:
            self.assertEqual(hours.is_open(spec, at), want, at)

    def test_naive_datetime_is_read_as_utc(self):
        self.assertTrue(hours.is_open(office(), datetime(2026, 12, 14, 10, 0)))

    @unittest.skipUnless(HAS_TZ, "no time zone database on this machine")
    def test_time_zone(self):
        spec = office("Asia/Dhaka")  # UTC+6
        self.assertTrue(hours.is_open(spec, utc(2026, 12, 14, 4, 0)))    # 10:00 local
        self.assertTrue(hours.is_open(spec, utc(2026, 12, 14, 9, 0)))    # 15:00 local
        self.assertFalse(hours.is_open(spec, utc(2026, 12, 14, 11, 0)))  # 17:00 local is closed
        self.assertFalse(hours.is_open(spec, utc(2026, 12, 14, 6, 30)))  # 12:30 local, lunch
        # a summer zone: New York is UTC-5 in December, UTC-4 in July
        ny = office("America/New_York")
        self.assertTrue(hours.is_open(ny, utc(2026, 12, 14, 14, 30)))    # 09:30 EST
        self.assertFalse(hours.is_open(ny, utc(2026, 7, 13, 12, 30)))    # 08:30 EDT
        self.assertTrue(hours.is_open(ny, utc(2026, 7, 13, 13, 30)))     # 09:30 EDT

    def test_unknown_zone_falls_back_to_utc(self):
        self.assertTrue(hours.is_open(office("Nowhere/Land"), utc(2026, 12, 14, 10, 0)))

    def test_holiday_is_closed(self):
        spec = office(holidays=("2026-12-16",))
        self.assertFalse(hours.is_open(spec, utc(2026, 12, 16, 10, 0)))
        self.assertTrue(hours.is_open(spec, utc(2026, 12, 17, 10, 0)))

    def test_minutes_between(self):
        spec = office()
        self.assertEqual(hours.minutes_between(spec, utc(2026, 12, 14, 8, 0), utc(2026, 12, 14, 18, 0)), 420)
        self.assertEqual(hours.minutes_between(spec, utc(2026, 12, 14, 11, 0), utc(2026, 12, 14, 14, 0)), 120)
        # Friday 16:00 to Monday 10:00 = 60 + 60
        self.assertEqual(hours.minutes_between(spec, utc(2026, 12, 18, 16, 0), utc(2026, 12, 21, 10, 0)), 120)
        self.assertEqual(hours.minutes_between(None, utc(2026, 12, 14, 8, 0), utc(2026, 12, 14, 9, 0)), 60)
        self.assertEqual(hours.minutes_between(spec, utc(2026, 12, 14, 10, 0), utc(2026, 12, 14, 9, 0)), 0)

    def test_add_minutes(self):
        spec = office()
        self.assertEqual(hours.add_minutes(spec, utc(2026, 12, 14, 10, 0), 30), utc(2026, 12, 14, 10, 30))
        # crosses lunch
        self.assertEqual(hours.add_minutes(spec, utc(2026, 12, 14, 11, 30), 60), utc(2026, 12, 14, 13, 30))
        # starts after close: next morning
        self.assertEqual(hours.add_minutes(spec, utc(2026, 12, 14, 18, 0), 30), utc(2026, 12, 15, 9, 30))
        # Friday evening into Monday
        self.assertEqual(hours.add_minutes(spec, utc(2026, 12, 18, 16, 30), 60), utc(2026, 12, 21, 9, 30))
        # wall clock without hours
        self.assertEqual(hours.add_minutes(None, utc(2026, 12, 14, 18, 0), 90), utc(2026, 12, 14, 19, 30))

    def test_add_minutes_skips_holiday(self):
        spec = office(holidays=("2026-12-15",))
        self.assertEqual(hours.add_minutes(spec, utc(2026, 12, 14, 16, 30), 60), utc(2026, 12, 16, 9, 30))

    def test_never_open_does_not_hang(self):
        never = HoursSpec("UTC", ())
        result = hours.add_minutes(never, utc(2026, 12, 14, 10, 0), 30)
        self.assertGreaterEqual(result, utc(2026, 12, 14, 10, 0))

    def test_spec_from_rows(self):
        spec = hours.spec_from_rows("UTC", [{"weekday": "Monday", "open_time": "09:00:00", "close_time": "17:00:00"}],
                                    ["2026-12-25"])
        self.assertEqual(spec.holidays, ("2026-12-25",))
        self.assertTrue(hours.is_open(spec, utc(2026, 12, 14, 10, 0)))


class SlaTable(unittest.TestCase):
    start = utc(2026, 12, 14, 10, 0)

    def policy(self, **kw):
        base = dict(first_response_minutes=60, resolution_minutes=480, only_business_hours=False, at_risk_percent=80)
        base.update(kw)
        return SlaSpec(**base)

    def test_deadlines_wall_clock(self):
        d = sla.compute_deadlines(self.policy(), self.start, None)
        self.assertEqual(d.first_response_due, utc(2026, 12, 14, 11, 0))
        self.assertEqual(d.resolution_due, utc(2026, 12, 14, 18, 0))

    def test_deadlines_business_hours(self):
        d = sla.compute_deadlines(self.policy(only_business_hours=True), utc(2026, 12, 14, 16, 30), office())
        self.assertEqual(d.first_response_due, utc(2026, 12, 15, 9, 30))

    def test_no_target_gives_none(self):
        d = sla.compute_deadlines(self.policy(first_response_minutes=None, resolution_minutes=None), self.start, None)
        self.assertIsNone(d.first_response_due)
        self.assertEqual(sla.sla_state(d, self.start, None, None, 80, self.start), "None")

    def test_state_table(self):
        d = Deadlines(utc(2026, 12, 14, 11, 0), None)
        rows = [
            (utc(2026, 12, 14, 10, 10), None, "Ok"),
            (utc(2026, 12, 14, 10, 48), None, "At risk"),     # 80% of 60 minutes
            (utc(2026, 12, 14, 10, 47), None, "Ok"),
            (utc(2026, 12, 14, 11, 1), None, "Breached"),
            (utc(2026, 12, 14, 12, 0), utc(2026, 12, 14, 10, 30), "Ok"),        # answered in time
            (utc(2026, 12, 14, 12, 0), utc(2026, 12, 14, 11, 30), "Breached"),  # answered late
        ]
        for now, replied, want in rows:
            self.assertEqual(sla.sla_state(d, now, replied, None, 80, self.start), want, (now, replied))

    def test_worst_target_wins(self):
        d = Deadlines(utc(2026, 12, 14, 11, 0), utc(2026, 12, 14, 12, 0))
        now = utc(2026, 12, 14, 11, 40)  # 85% of the resolution time, first reply already in time
        self.assertEqual(sla.sla_state(d, now, utc(2026, 12, 14, 10, 30), None, 80, self.start), "At risk")
        self.assertEqual(sla.sla_state(d, utc(2026, 12, 14, 12, 30), utc(2026, 12, 14, 10, 30), None, 80, self.start),
                         "Breached")

    def test_pause_shifts_deadlines(self):
        d = Deadlines(utc(2026, 12, 14, 11, 0), utc(2026, 12, 14, 18, 0))
        shifted = sla.shift_deadlines(d, timedelta(hours=3))
        self.assertEqual(shifted.first_response_due, utc(2026, 12, 14, 14, 0))
        self.assertEqual(shifted.resolution_due, utc(2026, 12, 14, 21, 0))
        self.assertEqual(sla.shift_deadlines(d, timedelta(hours=-3)), d)
        self.assertIsNone(sla.shift_deadlines(Deadlines(None, None), timedelta(hours=1)).first_response_due)

    def test_policy_applies(self):
        self.assertTrue(sla.policy_applies(None, "High"))
        self.assertTrue(sla.policy_applies("High", "High"))
        self.assertFalse(sla.policy_applies("High", "Low"))
        self.assertTrue(sla.policy_applies("None", None))

    def test_spec_of(self):
        s = sla.spec_of({"first_response_minutes": 15, "resolution_minutes": 0, "only_business_hours": 1})
        self.assertEqual((s.first_response_minutes, s.resolution_minutes, s.only_business_hours, s.at_risk_percent),
                         (15, None, True, 80))

    def test_paused_statuses(self):
        self.assertEqual(set(sla.PAUSED_STATUSES), {"Snoozed", "Pending"})


if __name__ == "__main__":
    unittest.main()
