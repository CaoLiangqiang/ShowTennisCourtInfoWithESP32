from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
import unittest

from calendar_snapshot import MAX_RESPONSE_BYTES
from court_detail import load_detail_wire, parse_detail_header
from serve_snapshot import DisplayRecovery, SnapshotHandler, SnapshotServer


NOW = datetime(2026, 12, 6, 20, 5, 6, tzinfo=timezone.utc)  # Monday 04:05 in Shanghai.
EVENING = "3,2026-12-07,18,21"
EMPTY = b"TENNIS_DETAIL1\n2026-12-07,18,21,-\n"
CAPTURED = b"TENNIS_DETAIL1\n2026-12-07,18,21,2026-12-07 04:05:06\n"
TIMETABLE = "4,2026-12-07,18,21"
DAY_CAPTURED = b"TENNIS_DAY1\n2026-12-07,18,21,2026-12-07 04:05:06\n"


def day_row(court, values):
    return f"{court},{','.join(values.get(hour, '-') for hour in range(24))}\n".encode("ascii")


def slot(start, end, *, court="室外01", price=None, status="available", stable=True):
    reading = {"court": court, "start": int(start * 60), "end": int(end * 60), "status": status, "stable": stable}
    if price is not None:
        reading["price_fen"] = price
    return reading


class Reader:
    state = "ready"

    def read(self):
        return self.state, 21, bytes(63)


class CourtDetailTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "calendar.json"

    def observation(self, slots, captured_at=NOW):
        return {"coverage": "partial", "captured_at": captured_at.isoformat(), "slots": slots}

    def publish(self, days):
        venue = {"id": "green-tennis-center", "days": days}
        self.path.with_name("calendar-grids.json").write_text(json.dumps({"source": "live", "venues": [venue]}))

    def details(self, selector=EVENING, now=NOW):
        return load_detail_wire(self.path, parse_detail_header(selector), now=now)

    def timetable(self, selector=TIMETABLE, *, now=NOW):
        return load_detail_wire(self.path, parse_detail_header(selector, timetable=True), now=now, timetable=True)

    def test_merges_hours_per_verified_court_and_sums_its_prices(self):
        self.publish({"2026-12-07": self.observation([
            slot(17, 18, price=12000),
            slot(18, 19, price=12000),
            slot(18, 19, price=12000),
            slot(19, 20, price=14000),
            slot(20, 21, price=9000, stable=False),
            slot(19, 20, court="室外02", price=9500),
            slot(20, 21, court="室外02", price=10050),
            slot(18, 19, court="室外03", price=12000, status="sold"),
            slot(18.5, 19.5, court="室外03", price=100),
            slot(20, 21, court="预约列03", price=12000),
        ])})
        self.assertEqual((CAPTURED + b"OUT01,18,20,26000\nOUT02,19,21,19550\n", True), self.details())

    def test_keeps_unknown_price_unknown_and_omits_conflicting_availability(self):
        self.publish({"2026-12-07": self.observation([
            slot(18, 19, price=12000),
            slot(19, 20),  # Older cached grid with no price for this hour.
            slot(20, 21, price=14000, status="unknown"),
            slot(20, 21, price=14000),
            slot(18, 19, court="室外02", price=12000),
            slot(18, 19, court="室外02", price=13000),
            slot(20, 21, court="室外02", price=0),
            slot(18, 19, court="室外03", price=True),
            slot(19, 20, court="室外03", price=1000001),
        ])})
        self.assertEqual((CAPTURED + b"OUT01,18,20,-\nOUT02,18,19,-\nOUT03,18,20,-\nOUT02,20,21,0\n", True),
                         self.details())

    def test_distinguishes_captured_without_verified_slots_from_no_capture(self):
        self.publish({"2026-12-07": self.observation([slot(18, 19, status="sold")])})
        self.assertEqual((CAPTURED, True), self.details())
        self.publish({"2026-12-08": self.observation([slot(18, 19, price=12000)])})
        self.assertEqual((EMPTY, True), self.details())
        for time in (NOW - timedelta(minutes=36), NOW + timedelta(seconds=1)):
            with self.subTest(time=time):
                self.publish({"2026-12-07": self.observation([slot(18, 19, price=12000)], time)})
                self.assertEqual((EMPTY, False), self.details())

    def test_closes_started_sessions_and_limits_the_calendar_horizon(self):
        at_start = datetime(2026, 12, 7, 10, tzinfo=timezone.utc)
        today_record = self.observation([slot(18, 19, price=12000)], captured_at=at_start - timedelta(seconds=1))
        self.publish({"2026-12-07": today_record})
        self.assertEqual((EMPTY, True), self.details(now=at_start))
        self.publish({day: self.observation([slot(18, 19, price=12000)]) for day in ("2026-12-20", "2026-12-21")})
        last_sunday, fresh = self.details("3,2026-12-20,18,21")
        self.assertTrue(fresh)
        self.assertIn(b"OUT01,18,19,12000\n", last_sunday)
        beyond, _ = self.details("3,2026-12-21,18,21")
        self.assertEqual(b"TENNIS_DETAIL1\n2026-12-21,18,21,-\n", beyond)

    def test_alternating_hours_fit_the_protocol_limit(self):
        self.publish({"2026-12-08": self.observation([
            slot(hour, hour + 1, court=court, price=1000000)
            for court in ("室外01", "室外02", "室外03") for hour in range(0, 24, 2)
        ])})
        body, _ = self.details("3,2026-12-08,00,24")
        self.assertLessEqual(len(body), MAX_RESPONSE_BYTES)
        self.assertEqual(36, len(body.splitlines()) - 2)

    def test_timetable_keeps_hours_outside_the_highlight_and_hides_started_hours(self):
        self.publish({"2026-12-07": self.observation([
            slot(0, 1, price=12000),
            slot(4, 5, price=12000),  # Already started at 04:05 local time.
            slot(5, 6, price=12500),
            slot(18, 19, price=13000),
            slot(19, 20, price=13500),
            slot(22, 23, court="室外02", status="sold"),
            slot(23, 24, court="室外02", price=0),
            slot(2, 3, court="室外03", status="sold"),  # A court known only from past evidence.
        ])})
        rows = (day_row("OUT01", {5: "12500", 18: "13000", 19: "13500"})
                + day_row("OUT02", {22: "X", 23: "0"}) + day_row("OUT03", {}))
        self.assertEqual((DAY_CAPTURED + rows, True), self.timetable())
        self.assertEqual((DAY_CAPTURED.replace(b",18,21,", b",04,05,") + rows, True),
                         self.timetable("4,2026-12-07,04,05"))

    def test_timetable_uses_only_stable_hourly_evidence_and_flags_conflicts(self):
        self.publish({"2026-12-08": self.observation([
            slot(0, 1, price=1000000),
            slot(1, 2, price=12000),
            slot(1, 2, price=13000),
            slot(2, 3, price=12000),
            slot(2, 3, status="sold"),
            slot(3, 4, status="sold"),
            slot(3, 4, status="sold"),
            slot(4, 5, status="sold"),
            slot(4, 5, status="unknown"),
            slot(5, 6, price=12000),
            slot(5, 6),  # Available, but the two readings do not verify one price.
            slot(6, 7, price=True),
            slot(7, 8, status="unknown"),
            slot(8, 9, price=12000, stable=False),
            slot(9, 10, court="室外02", stable=False),
            slot(10.5, 11.5, court="室外03", price=12000),
            slot(12, 13, court="预约列03", price=12000),
        ])})
        header = DAY_CAPTURED.replace(b"2026-12-07,18,21", b"2026-12-08,18,21")
        rows = day_row("OUT01", {0: "1000000", 1: "A", 3: "X", 5: "A", 6: "A"})
        self.assertEqual((header + rows, True), self.timetable("4,2026-12-08,18,21"))

    def test_timetable_limit_horizon_and_expiry(self):
        observations = self.observation([
            slot(hour, hour + 1, court=court, price=1000000)
            for court in ("室外01", "室外02", "室外03") for hour in range(24)
        ])
        self.publish({day: observations for day in ("2026-12-20", "2026-12-21")})
        body, fresh = self.timetable("4,2026-12-20,18,21")
        self.assertTrue(fresh)
        self.assertLessEqual(len(body), MAX_RESPONSE_BYTES)
        rows = body.splitlines()[2:]
        self.assertEqual(3, len(rows))
        self.assertTrue(all(row.split(b",")[1:] == [b"1000000"] * 24 for row in rows))
        self.assertEqual((b"TENNIS_DAY1\n2026-12-21,18,21,-\n", True), self.timetable("4,2026-12-21,18,21"))
        self.assertEqual((b"TENNIS_DAY1\n2026-12-20,18,21,-\n", False),
                         self.timetable("4,2026-12-20,18,21", now=NOW + timedelta(minutes=36)))

    def test_recovery_requires_fresh_grid_after_login_even_for_an_uncovered_day(self):
        reader = Reader()
        reader.state = "login"
        requested = []
        current = [NOW]
        detail = parse_detail_header(EVENING)
        recovery = DisplayRecovery(reader, request_collection=lambda: requested.append(True),
                                   wall_clock=lambda: current[0])
        self.publish({"2026-12-07": self.observation([slot(18, 19, price=12000)])})
        self.assertTrue(recovery.detail_response(self.path, detail)[0].startswith(b"TENNIS_QR "))
        reader.state = "ready"
        current[0] += timedelta(seconds=1)
        self.assertEqual(b"TENNIS_WAIT_STOCK\n", recovery.detail_response(self.path, detail)[0])
        self.publish({
            "2026-12-07": self.observation([slot(18, 19, price=12000)]),
            "2026-12-08": self.observation([slot(18, 19, price=12000)], captured_at=current[0]),
        })
        self.assertEqual(EMPTY, recovery.detail_response(self.path, detail)[0])
        self.assertEqual(b"TENNIS_DAY1\n2026-12-07,18,21,-\n",
                         recovery.detail_response(self.path, detail, timetable=True)[0])
        self.assertEqual([True], requested)

    def test_http_detail_keeps_authentication_and_cal1_cal2_routes(self):
        self.publish({"2026-12-07": self.observation([slot(18, 19, price=12000)])})
        token = self.path.with_name("token")
        token.write_text("fixture-detail-token")
        recovery = DisplayRecovery(Reader(), wall_clock=lambda: NOW)
        with SnapshotServer(("127.0.0.1", 0), SnapshotHandler, self.path, token, None, recovery, self.path) as server:
            worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
            worker.start()
            try:
                def get(selector, *, authorized=True, duplicate=False):
                    connection = HTTPConnection(*server.server_address, timeout=3)
                    try:
                        connection.putrequest("GET", "/v1/snapshot")
                        connection.putheader("X-Tennis-Display", "1")
                        connection.putheader("X-Tennis-Calendar", selector)
                        if duplicate:
                            connection.putheader("X-Tennis-Calendar", selector)
                        if authorized:
                            connection.putheader("Authorization", "Bearer fixture-detail-token")
                        connection.endheaders()
                        response = connection.getresponse()
                        return response.status, response.getheader("X-Tennis-Calendar"), response.read()
                    finally:
                        connection.close()

                self.assertEqual((401, None, b"Unauthorized\n"), get(EVENING, authorized=False))
                self.assertEqual((200, EVENING, CAPTURED + b"OUT01,18,19,12000\n"), get(EVENING))
                self.assertEqual(400, get(EVENING, duplicate=True)[0])
                self.assertEqual((401, None, b"Unauthorized\n"), get(TIMETABLE, authorized=False))
                self.assertEqual((200, TIMETABLE, DAY_CAPTURED + day_row("OUT01", {18: "12000"})), get(TIMETABLE))
                self.assertEqual(400, get(TIMETABLE, duplicate=True)[0])
                for invalid in ("3", "3,2026-02-30,18,21", "3,2026-12-07,8,21", "3,2026-12-07,18,25",
                                "3,2026-12-07,18,18", "3,2026-12-07,21,18", "4,2026-02-30,18,21",
                                "4,2026-12-07,18,25", "4,2026-12-07,18,18"):
                    self.assertEqual(400, get(invalid)[0], invalid)
                self.assertEqual((200, "1", b"TENNIS_CAL1\n2026-12-07,0\n"), get("1"))
                self.assertEqual((200, "2,18,19", b"TENNIS_CAL2\n2026-12-07,0,18,19\n0,F,2026-12-07 04:05:06\n"),
                                 get("2,18,19"))
            finally:
                server.shutdown()
                worker.join()


if __name__ == "__main__":
    unittest.main()
