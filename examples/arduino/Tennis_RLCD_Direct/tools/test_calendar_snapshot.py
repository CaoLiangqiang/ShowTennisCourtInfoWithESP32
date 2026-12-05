from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
import unittest

from calendar_snapshot import CalendarUnavailable, MAX_RESPONSE_BYTES, load_calendar_wire, load_window_calendar_wire
from serve_snapshot import DisplayRecovery, SnapshotHandler, SnapshotServer


UTC = timezone.utc


class CalendarSnapshotTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "calendar.json"
        self.now = datetime(2026, 12, 6, 20, 5, 6, tzinfo=UTC)  # Monday, 04:05 in Shanghai

    def publish(self, observations):
        self.path.write_text(json.dumps({"observations": observations}))

    def observation(self, *, period="E", date="2026-12-07", state="F", captured_at=None):
        captured_at = captured_at or self.now
        return {"period": period, "date": date, "state": state,
                "captured_at": captured_at.isoformat()}

    def publish_grid(self, days):
        self.path.with_name("calendar-grids.json").write_text(json.dumps({
            "source": "live",
            "venues": [{"id": "green-tennis-center", "days": days, "inventory_court_ids": ["a", "b"]}],
        }))

    def grid_observation(self, *slots, coverage="partial", captured_at=None):
        return {"coverage": coverage, "captured_at": (captured_at or self.now).isoformat(), "slots": [
            {"start": start, "end": end, "status": status, "court": court, "stable": True}
            for start, end, status, court in slots
        ]}

    def test_formats_shanghai_header_rows_and_sorts_by_day_then_period(self):
        self.publish([
            self.observation(period="L", date="2026-12-08", state="H"),
            self.observation(period="L", state="U"),
            self.observation(period="E", state="F"),
        ])
        self.assertEqual(
            b"TENNIS_CAL1\n2026-12-07,0\n"
            b"E,0,F,2026-12-07 04:05:06\n"
            b"L,0,U,2026-12-07 04:05:06\n"
            b"L,1,H,2026-12-07 04:05:06\n",
            load_calendar_wire(self.path, now=self.now),
        )

    def test_omits_stale_future_malformed_and_ambiguous_rows_without_synthesizing_states(self):
        self.publish([
            self.observation(state="F", captured_at=self.now - timedelta(minutes=36)),
            self.observation(period="L", state="H", captured_at=self.now + timedelta(seconds=1)),
            {"period": "E", "date": "bad", "state": "F", "captured_at": self.now.isoformat()},
            self.observation(period="L", state="F"),
            self.observation(period="L", state="F"),
        ])
        self.assertEqual(b"TENNIS_CAL1\n2026-12-07,0\n", load_calendar_wire(self.path, now=self.now))

    def test_bounds_rows_and_keeps_a_valid_header(self):
        observations = []
        for offset in range(14):
            for period in ("E", "L"):
                observations.append(self.observation(
                    period=period, date=f"2026-12-{7 + offset:02d}",
                    captured_at=self.now - timedelta(minutes=1),
                ))
        self.publish(observations)
        wire = load_calendar_wire(self.path, now=self.now)
        self.assertTrue(wire.startswith(b"TENNIS_CAL1\n2026-12-07,0\n"))
        self.assertLessEqual(len(wire), MAX_RESPONSE_BYTES)

    def test_omits_sessions_at_or_after_their_shanghai_start_time(self):
        cases = (
            ("E", datetime(2026, 12, 6, 21, 59, 59, tzinfo=UTC), True),
            ("E", datetime(2026, 12, 6, 22, 0, 0, tzinfo=UTC), False),
            ("L", datetime(2026, 12, 7, 9, 59, 59, tzinfo=UTC), True),
            ("L", datetime(2026, 12, 7, 10, 0, 0, tzinfo=UTC), False),
        )
        for period, now, expected in cases:
            with self.subTest(period=period, now=now):
                self.publish([self.observation(period=period, captured_at=now)])
                wire = load_calendar_wire(self.path, now=now)
                self.assertEqual(expected, f"{period},0,".encode("ascii") in wire)

    def test_midnight_header_and_second_sunday_range(self):
        midnight = datetime(2026, 12, 6, 16, 30, tzinfo=UTC)  # Monday 00:30 Shanghai
        self.publish([
            self.observation(period="E", captured_at=midnight),
            self.observation(period="L", date="2026-12-20", captured_at=midnight),
            self.observation(period="E", date="2026-12-21", captured_at=midnight),
        ])
        self.assertEqual(
            b"TENNIS_CAL1\n2026-12-07,0\n"
            b"E,0,F,2026-12-07 00:30:00\n"
            b"L,13,F,2026-12-07 00:30:00\n",
            load_calendar_wire(self.path, now=midnight),
        )

    def test_post_login_cutoff_remains_for_all_periods_after_one_new_observation(self):
        class Reader:
            state = "login"
            def read(self):
                return self.state, 21, bytes([0x80]) * 63

        reader = Reader()
        seconds = [0.0]
        now = [self.now]
        requested = []
        recovery = DisplayRecovery(reader, monotonic=lambda: seconds[0], wall_clock=lambda: now[0],
                                   request_collection=lambda: requested.append(seconds[0]))
        recovery.calendar_response(self.path)  # observe the logout/login state
        reader.state = "ready"
        now[0] += timedelta(seconds=1)
        self.assertEqual(b"TENNIS_WAIT_STOCK\n", recovery.calendar_response(self.path)[0])
        self.assertEqual([0.0], requested)
        self.publish([
            self.observation(period="E", captured_at=self.now - timedelta(minutes=1)),
            self.observation(period="L", captured_at=now[0]),
        ])
        body, _ = recovery.calendar_response(self.path)
        self.assertEqual(b"TENNIS_CAL1\n2026-12-07,0\nL,0,F,2026-12-07 04:05:07\n", body)
        self.assertEqual([0.0], requested)

    def test_bad_document_fails_closed(self):
        self.path.write_text("[]")
        with self.assertRaises(CalendarUnavailable):
            load_calendar_wire(self.path, now=self.now)

    def test_selected_window_classifies_current_dated_court_evidence(self):
        available_a = (600, 720, "available", "a")
        sold_a = (600, 720, "sold", "a")
        self.publish_grid({
            "2026-12-07": self.grid_observation(available_a, captured_at=self.now - timedelta(minutes=20)),
            "2026-12-08": self.grid_observation((600, 660, "available", "a"), (660, 720, "available", "b")),
            "2026-12-09": self.grid_observation(sold_a, (600, 720, "sold", "b"), coverage="complete"),
            "2026-12-10": self.grid_observation(sold_a),
            "2026-12-11": self.grid_observation((960, 1080, "available", "a")),
            "2026-12-12": self.grid_observation(available_a, captured_at=self.now - timedelta(minutes=36)),
            "2026-12-13": self.grid_observation(available_a, captured_at=self.now + timedelta(seconds=1)),
            "2026-12-20": self.grid_observation(available_a),
            "2026-12-21": self.grid_observation(available_a),
        })
        expected = (b"TENNIS_CAL2\n2026-12-07,0,10,12\n"
                    b"0,F,2026-12-07 03:45:06\n1,H,2026-12-07 04:05:06\n"
                    b"2,N,2026-12-07 04:05:06\n3,U,2026-12-07 04:05:06\n"
                    b"13,F,2026-12-07 04:05:06\n")
        self.assertEqual((expected, True), load_window_calendar_wire(self.path, (10, 12), now=self.now))
        self.assertEqual(
            (b"TENNIS_CAL2\n2026-12-07,0,16,18\n4,F,2026-12-07 04:05:06\n", True),
            load_window_calendar_wire(self.path, (16, 18), now=self.now),
        )
        self.assertLess(len(expected), MAX_RESPONSE_BYTES)

    def test_selected_window_omits_today_at_start_time_but_leaves_other_dates(self):
        now = datetime(2026, 12, 7, 2, tzinfo=UTC)  # 10:00 Shanghai
        record = self.grid_observation((600, 660, "available", "a"), captured_at=now - timedelta(seconds=1))
        self.publish_grid({"2026-12-07": record, "2026-12-08": record})
        self.assertEqual(
            (b"TENNIS_CAL2\n2026-12-07,0,10,11\n1,F,2026-12-07 09:59:59\n", True),
            load_window_calendar_wire(self.path, (10, 11), now=now),
        )

    def test_selected_window_rejects_an_oversize_grid(self):
        self.path.with_name("calendar-grids.json").write_bytes(b" " * (256 * 1024 + 1))
        with self.assertRaisesRegex(CalendarUnavailable, "size limit"):
            load_window_calendar_wire(self.path, (10, 11), now=self.now)

    def test_selected_window_recovery_waits_for_a_fresh_grid_then_returns_uncovered_dates_blank(self):
        class Reader:
            state = "login"
            def read(self):
                return self.state, 21, bytes(63)

        reader = Reader()
        requested = []
        now = [self.now]
        recovery = DisplayRecovery(reader, monotonic=lambda: 0, wall_clock=lambda: now[0],
                                   request_collection=lambda: requested.append(True))
        window = (10, 12)
        self.assertTrue(recovery.calendar_response(self.path, window=window)[0].startswith(b"TENNIS_QR "))
        reader.state = "ready"
        now[0] += timedelta(seconds=1)
        self.publish_grid({"2026-12-07": self.grid_observation((600, 720, "available", "a"))})
        self.assertEqual(b"TENNIS_WAIT_STOCK\n", recovery.calendar_response(self.path, window=window)[0])
        self.publish_grid({
            "2026-12-07": self.grid_observation((600, 720, "available", "a")),
            "2026-12-08": self.grid_observation((960, 1080, "available", "a"), captured_at=now[0]),
        })
        self.assertEqual(b"TENNIS_CAL2\n2026-12-07,0,10,12\n", recovery.calendar_response(self.path, window=window)[0])
        self.assertEqual([True], requested)

    def test_fresh_legacy_stock_does_not_cancel_calendar_recovery(self):
        class Reader:
            state = "login"
            def read(self):
                return self.state, 21, bytes(63)

        reader = Reader()
        requests = []
        recovery = DisplayRecovery(reader, monotonic=lambda: 10, wall_clock=lambda: self.now,
                                   request_collection=lambda: requests.append(True))
        recovery.calendar_response(self.path)
        reader.state = "ready"
        legacy = self.path.with_name("snapshot.json")
        legacy.write_text(json.dumps({"captured_at": self.now.isoformat(), "lines": ["ok"] * 6}))
        self.assertEqual(recovery.response(legacy)[0], b"ok\nok\nok\nok\nok\nok")
        self.assertEqual(recovery.calendar_response(self.path)[0], b"TENNIS_WAIT_STOCK\n")
        self.assertEqual(requests, [True])

    def test_calendar_is_opt_in_and_keeps_auth_and_legacy_requests_unchanged(self):
        class Reader:
            def read(self):
                return "ready", 0, b""

        snapshot = self.path.with_name("snapshot.json")
        token = self.path.with_name("token")
        current = datetime.now(UTC)
        snapshot.write_text(json.dumps({"captured_at": current.isoformat(), "lines": ["venue"] * 6}))
        token.write_text("fixture-device-token")
        tomorrow = (current + timedelta(days=1)).astimezone(timezone(timedelta(hours=8))).date().isoformat()
        self.publish([self.observation(date=tomorrow, captured_at=current)])
        self.publish_grid({tomorrow: self.grid_observation((600, 720, "available", "a"), captured_at=current)})
        recovery = DisplayRecovery(Reader(), wall_clock=lambda: current)
        with SnapshotServer(("127.0.0.1", 0), SnapshotHandler, snapshot, token, None,
                            recovery, self.path) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                def get(headers, duplicate_window=None):
                    connection = HTTPConnection(*server.server_address, timeout=3)
                    try:
                        connection.putrequest("GET", "/v1/snapshot")
                        for name, value in headers.items():
                            connection.putheader(name, value)
                        if duplicate_window is not None:
                            connection.putheader("X-Tennis-Calendar", duplicate_window)
                        connection.endheaders()
                        response = connection.getresponse()
                        return response.status, response.getheader("X-Tennis-Display"), \
                            response.getheader("X-Tennis-Calendar"), response.read()
                    finally:
                        connection.close()

                calendar_headers = {"X-Tennis-Display": "1", "X-Tennis-Calendar": "1"}
                self.assertEqual((401, None, None, b"Unauthorized\n"), get(calendar_headers))
                authorized = {"Authorization": "Bearer fixture-device-token"}
                self.assertEqual((200, None, None, b"\n".join([b"venue"] * 6)), get(authorized))
                display_only = {**authorized, "X-Tennis-Display": "1"}
                self.assertEqual((200, "1", None, b"\n".join([b"venue"] * 6)), get(display_only))
                calendar = {**display_only, "X-Tennis-Calendar": "1"}
                status, display, calendar_header_value, body = get(calendar)
                self.assertEqual((200, "1", "1"), (status, display, calendar_header_value))
                self.assertTrue(body.startswith(b"TENNIS_CAL1\n"))

                selected = {**display_only, "X-Tennis-Calendar": "2,10,12"}
                self.assertEqual((401, None, None, b"Unauthorized\n"),
                                 get({**calendar_headers, "X-Tennis-Calendar": "2,10,12"}))
                status, display, calendar_header_value, body = get(selected)
                self.assertEqual((200, "1", "2,10,12"), (status, display, calendar_header_value))
                self.assertTrue(body.startswith(b"TENNIS_CAL2\n"))
                self.assertIn(b"1,F,", body)
                self.assertEqual(400, get(selected, duplicate_window="2,10,12")[0])
                for invalid in ("2", "2,10,2", "2,24,24", "2,00,25", "2,12,10", "2,10,12,13"):
                    self.assertEqual(400, get({**selected, "X-Tennis-Calendar": invalid})[0], invalid)
            finally:
                server.shutdown()
                worker.join()


if __name__ == "__main__":
    unittest.main()
