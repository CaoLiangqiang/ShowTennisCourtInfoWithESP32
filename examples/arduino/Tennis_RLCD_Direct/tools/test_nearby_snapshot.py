from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
import json
from math import degrees
from pathlib import Path
import tempfile
import threading
import unittest

from calendar_snapshot import CalendarUnavailable, MAX_RESPONSE_BYTES
from nearby_snapshot import load_nearby_wire, parse_nearby_header
from serve_snapshot import DisplayRecovery, SnapshotHandler, SnapshotServer


NOW = datetime(2026, 12, 6, 20, 5, 6, tzinfo=timezone.utc)
DAY = "2026-12-07"
QUERY = f"5,{DAY},18,20"
THREE_VENUES_QUERY = f"6,{DAY},18,20"
STAMP = "2026-12-07 04:05:06"
GREEN = "green-tennis-center"
SECOND = "second-verified-court"
THIRD = "third-verified-court"
GREEN_NAME = "绿茵网球中心"
SECOND_NAME = "第二网球中心"
THIRD_NAME = "第三网球中心"


def slot(hour, status="available", *, court="court-1", price=None, stable=True, offset=0):
    start = hour * 60 + offset
    return {"court": court, "start": start, "end": start + 60,
            "status": status, "stable": stable, "price_fen": price}


def observation(slots, *, captured=NOW, coverage="partial"):
    return {"coverage": coverage, "captured_at": captured.isoformat(), "slots": slots}


def wire(green, second, *, day=DAY, start=18, end=20, third=None):
    version = 1 if third is None else 2
    body = (f"TENNIS_NEAR{version}\n{day},{start:02d},{end:02d}\n"
            f"GREEN,{GREEN_NAME},1112,{green}\nSECOND,{SECOND_NAME},2224,{second}\n")
    if third is not None:
        body += f"THIRD,{THIRD_NAME},3336,{third}\n"
    return body.encode("utf-8")


class Reader:
    state = "ready"

    def read(self):
        return self.state, 21, bytes(63)


class NearbySnapshotTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.path = root / "calendar.json"
        self.registry = root / "nearby_jinqiao.json"
        self.enrollment = {
            "center": {"longitude": 0, "latitude": 0},
            "radius_km": 10,
            "venues": [
                {"code": "SECOND", "id": SECOND, "name": SECOND_NAME, "longitude": 0.02, "latitude": 0},
                {"code": "GREEN", "id": GREEN, "name": GREEN_NAME, "longitude": 0, "latitude": 0.01},
            ],
        }
        self.write_registry()

    def write_registry(self):
        self.registry.write_text(json.dumps(self.enrollment), encoding="utf-8")

    def enroll_third(self):
        self.enrollment["venues"].insert(0, {
            "code": "THIRD", "id": THIRD, "name": THIRD_NAME, "longitude": 0, "latitude": 0.03,
        })
        self.write_registry()

    def publish(self, venue_id, days, *, inventory=None, source="live"):
        venue = {"id": venue_id, "days": days}
        if inventory is not None:
            venue["inventory_court_ids"] = inventory
        name = {GREEN: "calendar-grids.json", SECOND: "nearby-second-grids.json",
                THIRD: "nearby-third-grids.json"}[venue_id]
        self.path.with_name(name).write_text(json.dumps({"source": source, "venues": [venue]}), encoding="utf-8")

    def nearby(self, selector=QUERY, *, now=NOW, not_before=None):
        return load_nearby_wire(self.path, parse_nearby_header(selector), now=now,
                                not_before=not_before, registry_path=self.registry, version=int(selector[0]))

    def test_two_venues_share_selected_date_and_hours_but_keep_own_capture_time(self):
        self.publish(GREEN, {DAY: observation([
            slot(17, price=1), slot(18, price=10000), slot(19, price=12000), slot(20, price=1),
            slot(18, court="court-2", price=12500), slot(19, court="court-2", price=13500),
        ])})
        self.publish(SECOND, {
            DAY: observation([slot(18, price=8000), slot(19, court="court-2", price=8500)],
                             captured=NOW - timedelta(seconds=1)),
            "2026-12-08": observation([slot(18, price=1), slot(19, price=1)]),
        })
        expected = wire(f"F,2,22000,{STAMP}", "H,0,-,2026-12-07 04:05:05")
        self.assertEqual((expected, True), self.nearby())
        self.assertLessEqual(len(expected), MAX_RESPONSE_BYTES)

    def test_three_venues_keep_matching_date_hours_and_separate_capture_times(self):
        self.enroll_third()
        self.publish(GREEN, {DAY: observation([slot(18, price=10000), slot(19, price=12000)])})
        self.publish(SECOND, {DAY: observation([slot(18, price=8000)], captured=NOW - timedelta(seconds=1))})
        self.publish(THIRD, {
            DAY: observation([slot(18, price=15000), slot(19, price=17000), slot(20, price=1)],
                             captured=NOW - timedelta(seconds=2)),
            "2026-12-08": observation([slot(18, price=1), slot(19, price=1)]),
        })
        green, second = f"F,1,22000,{STAMP}", "H,0,-,2026-12-07 04:05:05"
        expected = wire(green, second, third="F,1,32000,2026-12-07 04:05:04")
        self.assertEqual((expected, True), self.nearby(THREE_VENUES_QUERY))
        self.assertEqual((wire(green, second), True), self.nearby(QUERY))
        self.assertLessEqual(len(expected), MAX_RESPONSE_BYTES)

        # Wrong hours, a stale observation, or no third cache must not reuse the last result.
        for slots, captured in (([slot(17), slot(20)], NOW),
                                ([slot(18), slot(19)], NOW - timedelta(minutes=36))):
            with self.subTest(slots=slots, captured=captured):
                self.publish(THIRD, {DAY: observation(slots, captured=captured)})
                self.assertEqual((wire(green, second, third="U,0,-,-"), True),
                                 self.nearby(THREE_VENUES_QUERY))
        self.path.with_name("nearby-third-grids.json").unlink()
        self.assertEqual((wire(green, second, third="U,0,-,-"), True), self.nearby(THREE_VENUES_QUERY))

    def test_legacy_registry_works_for_two_rows_and_third_requires_verified_enrollment(self):
        empty = wire("U,0,-,-", "U,0,-,-")
        self.assertEqual((empty, False), self.nearby())
        with self.assertRaisesRegex(CalendarUnavailable, "missing required venues"):
            self.nearby(THREE_VENUES_QUERY)
        self.enroll_third()
        self.enrollment["venues"][0]["longitude"] = 1
        self.write_registry()
        self.assertEqual((empty, False), self.nearby())
        with self.assertRaisesRegex(CalendarUnavailable, "outside"):
            self.nearby(THREE_VENUES_QUERY)

    def test_whole_window_price_requires_all_full_court_prices_without_conflicts(self):
        for extra in ([slot(18, court="court-2", price=0), slot(19, court="court-2")],
                      [slot(18, price=20000)]):
            with self.subTest(extra=extra):
                self.publish(GREEN, {DAY: observation([slot(18, price=10000), slot(19, price=12000), *extra])})
                count = 2 if len(extra) == 2 else 1
                self.assertEqual((wire(f"F,{count},-,{STAMP}", "U,0,-,-"), True), self.nearby())
        self.publish(GREEN, {DAY: observation([slot(18, price=0), slot(19, price=0)])})
        self.assertEqual((wire(f"F,1,0,{STAMP}", "U,0,-,-"), True), self.nearby())

    def test_conflicting_hour_fails_closed_and_unstable_or_unaligned_offers_do_not_prove_availability(self):
        self.publish(GREEN, {DAY: observation([
            slot(18, price=10000), slot(18, status="sold"), slot(19, price=10000),
            slot(17, status="sold", offset=30),  # Overlap must also invalidate hour 18.
            slot(18, court="court-2", price=1, offset=30),
            slot(18, court="court-3", price=1, stable=False),
            slot(19, court="court-3", price=1, stable=False),
        ])})
        self.assertEqual((wire(f"H,0,-,{STAMP}", "U,0,-,-"), True), self.nearby())

    def test_negative_requires_complete_exact_inventory_without_gaps_or_conflicts(self):
        self.publish(GREEN, {DAY: observation([slot(18, "sold"), slot(19, "sold")], coverage="complete")},
                     inventory=["court-1"])
        for slots, coverage, inventory in (
            ([slot(18, "sold"), slot(19, "sold")], "partial", ["court-1"]),
            ([slot(18, "sold"), slot(19, "sold")], "complete", ["court-1", "court-2"]),
            ([slot(18, "sold"), slot(19, "unknown")], "complete", ["court-1"]),
            ([slot(18, "sold"), slot(19, "sold"), slot(19, "unknown")], "complete", ["court-1"]),
        ):
            with self.subTest(slots=slots, coverage=coverage, inventory=inventory):
                self.publish(SECOND, {DAY: observation(slots, coverage=coverage)}, inventory=inventory)
                self.assertEqual((wire(f"N,0,-,{STAMP}", "U,0,-,-"), True), self.nearby())

    def test_date_and_window_changes_use_only_matching_evidence(self):
        sunday = "2026-12-20"
        later_stamp = "2026-12-07 04:05:04"
        self.publish(GREEN, {
            DAY: observation([slot(18, price=8000)]),
            sunday: observation([slot(18, price=12000)]),
        })
        self.publish(SECOND, {
            DAY: observation([slot(18, price=10000)]),
            sunday: observation([slot(19, price=16000)], captured=NOW - timedelta(seconds=2)),
        })
        for day, start, green, second in (
            (DAY, 18, f"F,1,8000,{STAMP}", f"F,1,10000,{STAMP}"),
            (sunday, 18, f"F,1,12000,{STAMP}", "U,0,-,-"),
            (sunday, 19, "U,0,-,-", f"F,1,16000,{later_stamp}"),
            ("2026-12-19", 18, "U,0,-,-", "U,0,-,-"),
        ):
            with self.subTest(day=day, start=start):
                self.assertEqual((wire(green, second, day=day, start=start, end=start + 1), True),
                                 self.nearby(f"5,{day},{start},{start + 1}"))

    def test_missing_stale_wrong_day_future_and_replay_are_unknown(self):
        self.publish(GREEN, {DAY: observation([slot(18, price=10000), slot(19, price=12000)],
                                             captured=NOW - timedelta(minutes=35))})
        self.assertEqual((wire("F,1,22000,2026-12-07 03:30:06", "U,0,-,-"), True), self.nearby())
        empty = wire("U,0,-,-", "U,0,-,-")
        for days, source in (
            ({DAY: observation([slot(18)], captured=NOW - timedelta(minutes=35, seconds=1))}, "live"),
            ({DAY: observation([slot(18)], captured=NOW + timedelta(seconds=1))}, "live"),
            ({DAY: observation([slot(18)])}, "replay"),
            ({"2026-12-08": observation([slot(18)])}, "live"),
        ):
            with self.subTest(days=days, source=source):
                self.publish(GREEN, days, source=source)
                self.assertEqual((empty, "2026-12-08" in days), self.nearby())

    def test_shanghai_horizon_and_today_start_hide_even_a_fresh_result(self):
        at_start = datetime(2026, 12, 7, 10, tzinfo=timezone.utc)
        self.publish(GREEN, {DAY: observation([slot(18), slot(19)], captured=at_start - timedelta(seconds=1))})
        self.assertEqual((wire("U,0,-,-", "U,0,-,-"), True), self.nearby(now=at_start))
        self.publish(GREEN, {day: observation([slot(18), slot(19)]) for day in ("2026-12-20", "2026-12-21")})
        self.assertEqual((wire(f"F,1,-,{STAMP}", "U,0,-,-", day="2026-12-20"), True),
                         self.nearby("5,2026-12-20,18,20"))
        self.assertEqual((wire("U,0,-,-", "U,0,-,-", day="2026-12-21"), True),
                         self.nearby("5,2026-12-21,18,20"))

    def test_radius_is_checked_before_rounding_and_registry_controls_wire_labels(self):
        self.enrollment["venues"][0]["longitude"] = degrees(10.0001 / 6371.0088)
        self.write_registry()
        with self.assertRaisesRegex(CalendarUnavailable, "outside"):
            self.nearby()
        self.enrollment["venues"][0]["longitude"] = 0.02
        for name in ("bad,name", "bad\nname", "网" * 17, "\ud800"):
            with self.subTest(name=name):
                self.enrollment["venues"][0]["name"] = name
                self.write_registry()
                with self.assertRaisesRegex(CalendarUnavailable, "name"):
                    self.nearby()

    def test_wechat_recovery_preserves_cutoff_for_each_venue(self):
        current = [NOW]
        reader = Reader()
        requests = []
        recovery = DisplayRecovery(reader, wall_clock=lambda: current[0],
                                   request_collection=lambda: requests.append(True))
        for venue_id in (GREEN, SECOND):
            self.publish(venue_id, {DAY: observation([slot(18), slot(19)])})

        def get():
            return recovery.nearby_response(self.path, parse_nearby_header(QUERY), registry_path=self.registry)[0]

        reader.state = "login"
        self.assertTrue(get().startswith(b"TENNIS_QR "))
        reader.state = "ready"
        current[0] += timedelta(seconds=1)
        self.assertEqual(b"TENNIS_WAIT_STOCK\n", get())
        self.publish(GREEN, {DAY: observation([slot(18), slot(19)], captured=current[0])})
        self.assertEqual(wire("F,1,-,2026-12-07 04:05:07", "U,0,-,-"), get())
        self.assertEqual([True], requests)

    def test_http_nearby_requires_auth_rejects_duplicate_or_malformed_selector_and_keeps_legacy(self):
        token = self.path.with_name("token")
        token.write_text("fixture-nearby-token")
        recovery = DisplayRecovery(Reader(), wall_clock=lambda: NOW)
        with SnapshotServer(("127.0.0.1", 0), SnapshotHandler, self.path, token, None,
                            recovery, self.path, nearby_registry_path=self.registry) as server:
            worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
            worker.start()
            try:
                def get(selector, *, authorized=True, duplicate=False):
                    with self.subTest(selector=selector):
                        connection = HTTPConnection(*server.server_address, timeout=3)
                        try:
                            connection.putrequest("GET", "/v1/snapshot")
                            connection.putheader("X-Tennis-Display", "1")
                            connection.putheader("X-Tennis-Calendar", selector)
                            if duplicate:
                                connection.putheader("X-Tennis-Calendar", selector)
                            if authorized:
                                connection.putheader("Authorization", "Bearer fixture-nearby-token")
                            connection.endheaders()
                            response = connection.getresponse()
                            return response.status, response.getheader("X-Tennis-Calendar"), response.read()
                        finally:
                            connection.close()

                self.assertEqual(401, get(QUERY, authorized=False)[0])
                self.assertEqual((200, QUERY, wire("U,0,-,-", "U,0,-,-")), get(QUERY))
                self.assertEqual(400, get(QUERY, duplicate=True)[0])
                for selector in ("5", "5,2026-02-30,18,20", "5,2026-12-07,8,20", "5,2026-12-07,18,25",
                                 "5,2026-12-07,20,18", "5,2026-12-07,18,20,extra", "6", "6,2026-02-30,18,20",
                                 "6,2026-12-07,8,20", "6,2026-12-07,18,25", "6,2026-12-07,18,20,extra"):
                    self.assertEqual(400, get(selector)[0], selector)
                self.assertEqual(401, get(THREE_VENUES_QUERY, authorized=False)[0])
                self.assertEqual(400, get(THREE_VENUES_QUERY, duplicate=True)[0])
                self.assertEqual(503, get(THREE_VENUES_QUERY)[0])
                self.enroll_third()
                self.assertEqual((200, THREE_VENUES_QUERY, wire("U,0,-,-", "U,0,-,-", third="U,0,-,-")),
                                 get(THREE_VENUES_QUERY))
                self.assertEqual((200, QUERY, wire("U,0,-,-", "U,0,-,-")), get(QUERY))
                for selector, prefix in (("1", b"TENNIS_CAL1"), ("2,18,20", b"TENNIS_CAL2"),
                                         (f"3,{DAY},18,20", b"TENNIS_DETAIL1"),
                                         (f"4,{DAY},18,20", b"TENNIS_DAY1")):
                    self.assertTrue(get(selector)[2].startswith(prefix))
                self.registry.unlink()
                self.assertEqual(503, get(QUERY)[0])
            finally:
                server.shutdown()
                worker.join()


if __name__ == "__main__":
    unittest.main()
