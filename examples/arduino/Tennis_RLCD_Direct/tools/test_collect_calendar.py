#!/usr/bin/env python3
"""Focused checks for the conservative calendar evidence classifier."""

from datetime import datetime, timedelta
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import collect_calendar
from collect_green import SHANGHAI


DAY = "2026-12-06"
NOW = datetime(2026, 12, 5, 12, 0, tzinfo=SHANGHAI)


def slot(start, end, court="Court 1", status="available", stable=True):
    return {"start": start, "end": end, "court": court, "status": status, "stable": stable}


def snapshot(slots, coverage="partial", *, inventory=None, day=DAY, captured_at=None):
    venue = {"id": collect_calendar.VENUE_ID, "days": {
        day: {"coverage": coverage, "captured_at": (captured_at or NOW - timedelta(minutes=1)).isoformat(), "slots": slots},
    }}
    if inventory is not None:
        venue["inventory_court_ids"] = inventory
    return {"source": "live", "venues": [venue]}


class CalendarEvidenceTests(unittest.TestCase):
    def classify(self, data, period="E", start=360, end=420):
        return collect_calendar.calendar_observation(data, DAY, period, start, end, NOW)

    def test_two_half_hours_stitch_only_on_the_same_stable_court(self):
        same = self.classify(snapshot([slot(360, 390), slot(390, 420)]))
        split = self.classify(snapshot([slot(360, 390, "Court 1"), slot(390, 420, "Court 2")]))
        self.assertEqual("F", same["state"])
        self.assertEqual("U", split["state"])

    def test_full_hour_precedes_the_hourly_state(self):
        result = self.classify(snapshot([slot(360, 420), slot(360, 420, "Court 2")]))
        self.assertEqual("F", result["state"])

    def test_partial_hole_cannot_become_no_availability(self):
        result = self.classify(snapshot([slot(360, 390, status="sold")], "partial", inventory=["Court 1"]))
        self.assertEqual("U", result["state"])

    def test_complete_named_inventory_can_prove_no_availability(self):
        result = self.classify(snapshot([slot(360, 420, status="sold")], "complete", inventory=["Court 1"]))
        self.assertEqual("N", result["state"])

    def test_a_partial_available_reading_cannot_become_no_availability(self):
        result = self.classify(snapshot([
            slot(360, 390, status="available"), slot(390, 420, status="sold"),
        ], "complete", inventory=["Court 1"]))
        self.assertEqual("U", result["state"])

    def test_rolling_days_end_on_second_sunday_including_month_rollover(self):
        self.assertEqual(("2026-12-05", "2026-12-13"),
                         (collect_calendar.rolling_days(datetime(2026, 12, 5).date())[0],
                          collect_calendar.rolling_days(datetime(2026, 12, 5).date())[-1]))
        self.assertEqual(("2026-12-06", "2026-12-13"),
                         (collect_calendar.rolling_days(datetime(2026, 12, 6).date())[0],
                          collect_calendar.rolling_days(datetime(2026, 12, 6).date())[-1]))
        self.assertEqual(("2026-12-07", "2026-12-20"),
                         (collect_calendar.rolling_days(datetime(2026, 12, 7).date())[0],
                          collect_calendar.rolling_days(datetime(2026, 12, 7).date())[-1]))
        self.assertEqual("2026-02-08", collect_calendar.rolling_days(datetime(2026, 1, 30).date())[-1])

    def test_today_skips_started_profiles(self):
        self.assertEqual((collect_calendar.PERIODS[1],),
                         collect_calendar.eligible_profiles(DAY, datetime(2026, 12, 6, 7, 0, tzinfo=SHANGHAI)))
        self.assertEqual((), collect_calendar.eligible_profiles(DAY, datetime(2026, 12, 6, 20, 0, tzinfo=SHANGHAI)))
        self.assertEqual(collect_calendar.PERIODS,
                         collect_calendar.eligible_profiles("2026-12-07", datetime(2026, 12, 6, 20, 0, tzinfo=SHANGHAI)))

    def test_main_publishes_whole_grid_and_legacy_windows_from_one_capture(self):
        late = slot(1080, 1200, "Court 3")
        early = slot(360, 420, "Court 1")
        midday = {**slot(720, 780, "Court 2"), "price_fen": 16000}
        calls, published = [], []
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            output = root / "snapshot.json"
            calendar = root / "calendar.json"

            def fake_capture(project, monitor, day, start, end, timeout, *, day_end):
                calls.append((day, day_end, start, end, timeout))
                return snapshot([early, midday, late], day=day)

            def fake_publish(path, value):
                published.append((path, value))
                path.write_text(json.dumps(value), encoding="utf-8")

            with patch.object(collect_calendar, "monitor_environment", return_value={}), \
                 patch.object(collect_calendar, "capture", side_effect=fake_capture), \
                 patch.object(collect_calendar, "publish", side_effect=fake_publish), \
                 patch.object(collect_calendar, "display_snapshot", return_value={"lines": ["x"] * 6}), \
                 patch.object(collect_calendar, "datetime") as mocked_datetime:
                mocked_datetime.now.return_value = NOW
                mocked_datetime.fromisoformat.side_effect = datetime.fromisoformat
                with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                    exit_code = collect_calendar.main([
                        "--project", str(root), "--snapshot", str(output), "--calendar", str(calendar),
                        "--monitor-pid", "9", "--date", DAY, "--timeout", "41", "--budget", "80",
                    ])

        self.assertEqual(0, exit_code)
        self.assertEqual([(DAY, DAY, 0, 1440, 41)], calls)
        grids = [value for path, value in published if path.name == "calendar-grids.json"]
        self.assertEqual([early, midday, late], grids[0]["venues"][0]["days"][DAY]["slots"])
        arbitrary = collect_calendar.calendar_observation(grids[0], DAY, None, 720, 780, NOW)
        self.assertEqual("F", arbitrary["state"])
        self.assertEqual(NOW - timedelta(minutes=1), datetime.fromisoformat(arbitrary["captured_at"]))
        self.assertIsNone(collect_calendar.calendar_observation(grids[0], DAY, None, 600, 660, NOW))
        calendar_writes = [value for path, value in published if path.name == "calendar.json"]
        self.assertEqual(["E", "L"], [item["period"] for item in calendar_writes[0]["observations"]])
        self.assertEqual([{"lines": ["x"] * 6}], [value for path, value in published if path == output])
        self.assertEqual([NOW - timedelta(minutes=1), NOW - timedelta(minutes=1)], [
            datetime.fromisoformat(item["captured_at"]) for item in calendar_writes[0]["observations"]
        ])

    def test_extended_freshness_can_use_a_recent_cached_grid(self):
        data = snapshot([slot(720, 780)], captured_at=NOW - timedelta(minutes=15))
        self.assertIsNone(self.classify(data, None, 720, 780))
        cached = collect_calendar.calendar_observation(data, DAY, None, 720, 780, NOW,
                                                       freshness=collect_calendar.RETAINED_CAPTURE)
        self.assertEqual("F", cached["state"])

    def test_grid_omits_prices_without_stable_available_integer_evidence(self):
        priced = slot(360, 420)
        readings = [*({**priced, "price_fen": price} for price in (0, 1_000_000)),
                    priced,
                    *({**priced, "price_fen": price} for price in (None, True, "12000", 12000.0, -1, 1_000_001)),
                    {**priced, "stable": False, "price_fen": 12000},
                    {**priced, "status": "sold", "price_fen": 12000},
                    {**priced, "status": "unknown", "price_fen": 12000}]
        day = snapshot(readings)["venues"][0]["days"][DAY]
        normalized = collect_calendar._normalize_grid(day, NOW, collect_calendar.FRESH_CAPTURE)["slots"]
        self.assertEqual(len(readings), len(normalized))
        self.assertEqual([0, 1_000_000], [item["price_fen"] for item in normalized if "price_fen" in item])

    def test_retained_observations_and_replacement_are_date_wise(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "calendar.json"
            path.write_text(json.dumps({"observations": [
                {"date": "2026-12-06", "period": "E", "state": "F", "captured_at": (NOW - timedelta(minutes=5)).isoformat()},
                {"date": "2026-12-07", "period": "E", "state": "U", "captured_at": (NOW - timedelta(minutes=5)).isoformat()},
                {"date": "2026-12-20", "period": "L", "state": "F", "captured_at": (NOW - timedelta(minutes=5)).isoformat()},
            ]}), encoding="utf-8")
            kept = collect_calendar.retained_observations(path, ["2026-12-06", "2026-12-07"], NOW)
        updated = collect_calendar.replace_observation(kept, {
            "date": "2026-12-07", "period": "E", "state": "F", "captured_at": NOW.isoformat(),
        })["observations"]
        self.assertEqual([(item["date"], item["period"], item["state"]) for item in updated],
                         [("2026-12-06", "E", "F"), ("2026-12-07", "E", "F")])

    def test_failed_date_leaves_other_retained_and_new_dates_published(self):
        next_day = "2026-12-06"
        following_day = "2026-12-07"
        calls, writes = [], []
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            output = root / "snapshot.json"
            calendar = root / "calendar.json"
            calendar.write_text(json.dumps({"observations": [{
                "date": following_day, "period": "E", "state": "U",
                "captured_at": (NOW - timedelta(minutes=5)).isoformat(),
            }]}), encoding="utf-8")
            old_slots = [{**slot(720, 780), "price_fen": 16000}, slot(780, 840)]
            old = snapshot(old_slots, day=following_day, captured_at=NOW - timedelta(minutes=16))
            old["venues"][0]["days"]["2026-12-08"] = {
                "coverage": "partial", "captured_at": (NOW - timedelta(minutes=36)).isoformat(),
                "slots": [slot(720, 780)],
            }
            collect_calendar.grid_snapshot_path(calendar).write_text(json.dumps(old), encoding="utf-8")

            def fake_capture(project, monitor, day, start, end, timeout, *, day_end):
                calls.append((day, day_end, start, end))
                if day_end == next_day:
                    return snapshot([slot(360, 420), slot(1080, 1200)], day=day_end)
                if day == following_day:
                    data = snapshot([], day=following_day, coverage="failed")
                    data["venues"][0]["days"][day_end] = {"coverage": "partial", "slots": []}
                    return data
                raise ValueError("local fixture failure")

            def fake_publish(path, value):
                writes.append((path, value))
                path.write_text(json.dumps(value), encoding="utf-8")

            with patch.object(collect_calendar, "monitor_environment", return_value={}), \
                 patch.object(collect_calendar, "capture", side_effect=fake_capture), \
                 patch.object(collect_calendar, "publish", side_effect=fake_publish), \
                 patch.object(collect_calendar, "display_snapshot", return_value={"lines": ["x"] * 6}), \
                 patch.object(collect_calendar, "datetime") as mocked_datetime:
                mocked_datetime.now.return_value = NOW
                mocked_datetime.fromisoformat.side_effect = datetime.fromisoformat
                with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                    exit_code = collect_calendar.main([
                        "--project", str(root), "--snapshot", str(output), "--calendar", str(calendar),
                        "--monitor-pid", "9", "--budget", "80",
                    ])

        self.assertEqual(0, exit_code)
        self.assertEqual([("2026-12-05", next_day, 0, 1440),
                          (following_day, "2026-12-08", 0, 1440)], calls[:2])
        grids = [value for path, value in writes if path.name == "calendar-grids.json"]
        self.assertEqual(1, len(grids))
        days = grids[0]["venues"][0]["days"]
        self.assertEqual({next_day, following_day}, set(days))
        self.assertEqual(old_slots, days[following_day]["slots"])
        self.assertEqual(NOW - timedelta(minutes=16), datetime.fromisoformat(days[following_day]["captured_at"]))
        calendar_writes = [value for path, value in writes if path.name == "calendar.json"]
        self.assertEqual([(next_day, "E"), (next_day, "L"), (following_day, "E")], [
            (item["date"], item["period"]) for item in calendar_writes[0]["observations"]
        ])

    def test_verified_login_required_stops_the_remaining_dates(self):
        calls = []
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with patch.object(collect_calendar, "monitor_environment", return_value={}), \
                 patch.object(collect_calendar, "capture", side_effect=lambda *args, **kwargs: (
                     calls.append(args[2]) or (_ for _ in ()).throw(
                         ValueError("TENNIS_SOURCE_STATUS=NEARBY_WECHAT_LOGIN_REQUIRED")))), \
                 patch.object(collect_calendar, "datetime") as mocked_datetime:
                mocked_datetime.now.return_value = NOW
                mocked_datetime.fromisoformat.side_effect = datetime.fromisoformat
                with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                    exit_code = collect_calendar.main([
                        "--project", str(root), "--snapshot", str(root / "snapshot.json"),
                        "--monitor-pid", "9", "--budget", "80",
                    ])

        self.assertEqual(1, exit_code)
        self.assertEqual(["2026-12-05"], calls)


if __name__ == "__main__":
    unittest.main()
