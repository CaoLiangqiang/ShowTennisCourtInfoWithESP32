from contextlib import contextmanager
from datetime import datetime
from http.client import HTTPConnection
from pathlib import Path
from subprocess import CompletedProcess, TimeoutExpired
from tempfile import TemporaryDirectory
from threading import Event, Thread
from unittest import TestCase, main
from unittest.mock import Mock, patch
import json

from calendar_snapshot import SHANGHAI
from serve_snapshot import SnapshotHandler, SnapshotServer
from voice_query import ASR_TIMEOUT, MAX_PCM_BYTES, MIN_PCM_BYTES, VoiceRecognizer, error_wire, query_preview


TODAY = datetime(2026, 12, 6, 11, tzinfo=SHANGHAI)
PREVIEW = b"TENNIS_VOICE1\nGREEN,2026-12-07,18,20\n"
PCM = bytes(MIN_PCM_BYTES)
SNAPSHOT = ["Green", "06:00", "07:00", "F", "1", "Now"]
HEADERS = {
    "Authorization": "Bearer test-token",
    "Content-Type": "application/octet-stream",
    "X-Tennis-Display": "1",
    "X-Tennis-Voice": "1",
}


class VoiceQueryTest(TestCase):
    def test_query_formats(self):
        for transcript, expected in (
            ("查明天绿茵网球中心晚上六点到八点", PREVIEW),
            ("明天晚上六点到八点", PREVIEW),
            ("查律因网球中心明天晚上六点到八点", PREVIEW),
            ("查明晚绿荫六点到八点", PREVIEW),
            ("查绿茵明天十八点到二十点", PREVIEW),
            ("绿茵网球中心明天晚上六点到八点有场吗", PREVIEW),
            ("查绿茵2026-12-07晚上六点到八点", PREVIEW),
            ("查绿茵明天１８：００到２０：００", PREVIEW),
            ("查绿茵十二月七日早上六点到八点", b"TENNIS_VOICE1\nGREEN,2026-12-07,06,08\n"),
            ("查绿茵下星期六晚上六点到八点", b"TENNIS_VOICE1\nGREEN,2026-12-12,18,20\n"),
        ):
            with self.subTest(transcript=transcript):
                self.assertEqual(query_preview(transcript, now=TODAY), expected)

    def test_uncertain_command_leaves_calendar_unchanged(self):
        for transcript, reason in (
            ("", "NO_SPEECH"),
            ("帮我查明天金桥晚上六点到八点", "VENUE"),
            ("查鲁班网球中心明天晚上六点到八点", "VENUE"),
            ("查律因明天晚上六点到八点", "VENUE"),
            ("查绿茵今晚和明晚六点到八点", "DATE"),
            ("查绿茵下下周六六点到八点", "TIME"),
            ("查绿茵2026-12-14晚上六点到八点", "DATE"),
            ("查绿茵2026-11-31晚上六点到八点", "DATE"),
            ("查绿茵晚上六点到八点", "DATE"),
            ("查明天绿茵六点到八点", "TIME"),
            ("查明天绿茵六点到晚上八点", "TIME"),
            ("查明天绿茵晚上六点到早上八点", "TIME"),
            ("查明天绿茵六点半到八点", "TIME"),
            ("查明天绿茵晚上六点到八点半", "TIME"),
            ("查明天绿茵18:30到20:00", "TIME"),
            ("查明天绿茵十八点到二十点到二十二点", "TIME"),
            ("给我取消明天绿茵十八点到二十点的监控", "TIME"),
        ):
            with self.subTest(transcript=transcript):
                self.assertEqual(query_preview(transcript, now=TODAY), error_wire(reason))

    def test_recognizer_accepts_pcm_on_stdin_and_routes_transcript_to_preview(self):
        recognizer = VoiceRecognizer("/venv/bin/python", "/models/mandarin")
        transcript = "查明天绿茵网球中心晚上六点到八点"
        result = CompletedProcess([], 0, stdout=transcript.encode("utf-8"))
        with patch("voice_query.subprocess.run", return_value=result) as run, \
                patch("voice_query.query_preview", return_value=PREVIEW) as preview:
            self.assertEqual(recognizer(PCM), PREVIEW)
        run.assert_called_once()
        command = run.call_args.args[0]
        self.assertEqual(command[0], "/venv/bin/python")
        self.assertEqual(Path(command[1]).name, "voice_asr.py")
        self.assertEqual(command[2:], ("--model", "/models/mandarin"))
        self.assertEqual(run.call_args.kwargs["input"], PCM)
        self.assertEqual(run.call_args.kwargs["timeout"], ASR_TIMEOUT)
        preview.assert_called_once_with(transcript)

    def test_asr_timeout_and_invalid_transcript_fail_closed(self):
        recognizer = VoiceRecognizer("/venv/bin/python", "/models/mandarin")
        with patch("voice_query.subprocess.run", side_effect=TimeoutExpired([], ASR_TIMEOUT)):
            self.assertEqual(recognizer(PCM), error_wire("UNAVAILABLE"))
        with patch("voice_query.subprocess.run", return_value=CompletedProcess([], 0, stdout=b"\xff")):
            self.assertEqual(recognizer(PCM), error_wire("UNAVAILABLE"))


class VoiceHttpTest(TestCase):
    @contextmanager
    def server(self, recognize=None, *, recovery=None):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            token, snapshot = root / "device.token", root / "snapshot.json"
            token.write_text("test-token\n", encoding="ascii")
            snapshot.write_text(json.dumps({"captured_at": datetime.now(SHANGHAI).isoformat(),
                                            "lines": SNAPSHOT}), encoding="ascii")
            with SnapshotServer(("127.0.0.1", 0), SnapshotHandler, snapshot, token, None,
                                recovery, root / "calendar.json", recognize) as server:
                thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
                thread.start()
                try:
                    yield server.server_address[1]
                finally:
                    server.shutdown()
                    thread.join()

    def request(self, port, method="POST", *, headers=HEADERS, body=PCM):
        connection = HTTPConnection("127.0.0.1", port, timeout=2)
        try:
            connection.request(method, "/v1/snapshot", body=body, headers=headers)
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def test_preview_does_not_read_or_write_calendar(self):
        recognize = Mock(return_value=PREVIEW)
        recovery = Mock(spec=["calendar_response", "response"])
        with self.server(recognize, recovery=recovery) as port:
            self.assertEqual(self.request(port), (200, PREVIEW))
        recognize.assert_called_once_with(PCM)
        self.assertEqual(recovery.mock_calls, [])

    def test_authentication_and_request_validation_precede_recognition(self):
        recognize = Mock(return_value=PREVIEW)
        with self.server(recognize) as port:
            self.assertEqual(self.request(port, headers={})[0], 401)
            self.assertEqual(self.request(port, headers={**HEADERS, "Authorization": "Bearer wrong"})[0], 401)
            self.assertEqual(self.request(port, headers={**HEADERS, "Content-Type": "audio/mpeg"})[0], 415)
            self.assertEqual(self.request(port, headers={**HEADERS, "X-Tennis-Voice": "0"})[0], 400)
            self.assertEqual(self.request(port, headers={**HEADERS, "X-Tennis-Display": "0"})[0], 400)
            self.assertEqual(self.request(port, body=bytes(MIN_PCM_BYTES - 2))[0], 400)
            self.assertEqual(self.request(port, body=bytes(MIN_PCM_BYTES + 1))[0], 400)
            self.assertEqual(self.request(port, body=bytes(MAX_PCM_BYTES + 2))[0], 413)
        recognize.assert_not_called()

    def test_voice_disabled_preserves_read_only_endpoint(self):
        with self.server() as port:
            self.assertEqual(self.request(port)[0], 405)
            self.assertEqual(self.request(port, "GET", body=None), (200, "\n".join(SNAPSHOT).encode("ascii")))

    def test_recognition_does_not_block_get_and_only_one_job_is_allowed(self):
        entered, release = Event(), Event()

        def recognize(pcm):
            entered.set()
            return PREVIEW if release.wait(3) else error_wire("UNAVAILABLE")

        recovery = Mock()
        recovery.calendar_response.return_value = (b"TENNIS_CAL2\n", "text/plain")
        with self.server(recognize, recovery=recovery) as port:
            results = []
            worker = Thread(target=lambda: results.append(self.request(port)))
            worker.start()
            try:
                self.assertTrue(entered.wait(1))
                self.assertEqual(self.request(port), (200, error_wire("BUSY")))
                headers = {**HEADERS, "X-Tennis-Calendar": "2,18,20"}
                self.assertEqual(self.request(port, "GET", headers=headers, body=None), (200, b"TENNIS_CAL2\n"))
                self.assertEqual(recovery.calendar_response.call_args.kwargs, {"window": (18, 20)})
            finally:
                release.set()
                worker.join(3)
            self.assertEqual(results, [(200, PREVIEW)])

    def test_upload_has_absolute_deadline_and_restores_socket_timeout(self):
        request = object.__new__(SnapshotHandler)
        request.connection = Mock()
        request.connection.gettimeout.return_value = 5
        request.rfile = Mock()
        request.rfile.read1.return_value = b"a"
        with patch("serve_snapshot.time.monotonic", side_effect=[0, 0.5, 1.5, 3]):
            with self.assertRaises(TimeoutError):
                request._read_pcm(5)
        self.assertEqual(request.rfile.read1.call_count, 2)
        request.connection.settimeout.assert_called_with(5)


if __name__ == "__main__":
    main()
