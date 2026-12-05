from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
import unittest

from serve_snapshot import DisplayRecovery, SnapshotHandler, SnapshotServer


class LoginReader:
    state = "ready"
    modules = 0
    bits = b""
    reads = 0

    def read(self):
        self.reads += 1
        return self.state, self.modules, self.bits


class DisplayRecoveryTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.snapshot = Path(temporary.name) / "snapshot.json"
        self.token = Path(temporary.name) / "token"
        self.token.write_text("fixture-device-token")
        self.reader = LoginReader()
        self.seconds = 100.0
        self.start = datetime(2026, 12, 5, tzinfo=timezone.utc)
        self.collections = []
        self.recovery = DisplayRecovery(
            self.reader, request_collection=lambda: self.collections.append(self.seconds),
            monotonic=lambda: self.seconds, wall_clock=self.current_time,
        )

    def current_time(self):
        return self.start + timedelta(seconds=self.seconds)

    def publish(self, captured_at):
        self.snapshot.write_text(json.dumps({"captured_at": captured_at.isoformat(), "lines": ["venue"] * 6}))

    def enable_fixture_qr(self):
        self.reader.state = "login"
        self.reader.modules = 21
        self.reader.bits = bytes([0x80]) * 63

    def test_qr_lease_renews_only_from_a_verified_current_matrix(self):
        self.enable_fixture_qr()
        self.assertEqual((b"TENNIS_QR 21 12000\n" + self.reader.bits, "application/octet-stream"),
                         self.recovery.response(self.snapshot))
        self.seconds += 60
        self.assertTrue(self.recovery.response(self.snapshot)[0].startswith(b"TENNIS_QR 21 12000\n"))
        self.reader.modules = 0
        self.reader.bits = b""
        self.assertEqual(b"TENNIS_WAIT_LOGIN\n", self.recovery.response(self.snapshot)[0])

    def test_unknown_window_clears_qr_without_claiming_login_succeeded(self):
        self.enable_fixture_qr()
        self.recovery.response(self.snapshot)
        self.reader.state = "unavailable"
        self.assertEqual(b"TENNIS_UNAVAILABLE\n", self.recovery.response(self.snapshot)[0])
        self.assertEqual([], self.collections)

    def test_recovery_schedules_collection_and_requires_post_login_snapshot(self):
        self.publish(self.current_time())
        self.assertEqual(b"\n".join([b"venue"] * 6), self.recovery.response(self.snapshot)[0])
        self.enable_fixture_qr()
        self.recovery.response(self.snapshot)
        self.reader.state = "ready"
        self.seconds += 5
        self.assertEqual(b"TENNIS_WAIT_STOCK\n", self.recovery.response(self.snapshot)[0])
        self.assertEqual([105.0], self.collections)
        self.seconds += 5
        self.assertEqual(b"TENNIS_WAIT_STOCK\n", self.recovery.response(self.snapshot)[0])
        self.assertEqual([105.0], self.collections)
        self.publish(self.current_time())
        self.assertEqual(b"\n".join([b"venue"] * 6), self.recovery.response(self.snapshot)[0])

    def test_http_requires_correct_bearer_and_explicit_device_protocol(self):
        self.enable_fixture_qr()
        self.publish(datetime.now(timezone.utc))
        with SnapshotServer(("127.0.0.1", 0), SnapshotHandler, self.snapshot,
                            self.token, None, self.recovery) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                def get(headers):
                    connection = HTTPConnection(*server.server_address, timeout=3)
                    try:
                        connection.request("GET", "/v1/snapshot", headers=headers)
                        response = connection.getresponse()
                        return (response.status, response.getheader("Cache-Control"),
                                response.getheader("X-Tennis-Display"), response.read())
                    finally:
                        connection.close()

                self.assertEqual((401, "no-store", None, b"Unauthorized\n"), get({"X-Tennis-Display": "1"}))
                self.assertEqual((401, "no-store", None, b"Unauthorized\n"),
                                 get({"X-Tennis-Display": "1", "Authorization": "Bearer wrong-token"}))
                authorized = {"Authorization": "Bearer fixture-device-token"}
                self.assertEqual((200, "no-store", None, b"\n".join([b"venue"] * 6)), get(authorized))
                self.assertEqual(0, self.reader.reads)
                authorized["X-Tennis-Display"] = "1"
                self.assertEqual((200, "no-store", "1", b"TENNIS_QR 21 12000\n" + self.reader.bits),
                                 get(authorized))
            finally:
                server.shutdown()
                worker.join()


if __name__ == "__main__":
    unittest.main()
