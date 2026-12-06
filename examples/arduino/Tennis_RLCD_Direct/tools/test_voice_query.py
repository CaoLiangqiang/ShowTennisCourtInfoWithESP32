from contextlib import contextmanager
from datetime import datetime, timezone
from http.client import HTTPConnection
from pathlib import Path
from queue import Queue
from struct import pack
from subprocess import CompletedProcess, TimeoutExpired
from tempfile import TemporaryDirectory
from threading import Event, Thread
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock, patch
import json

from calendar_snapshot import SHANGHAI
from serve_snapshot import SnapshotHandler, SnapshotServer
from voice_asr import MODEL_FILES, recognize
from voice_query import ASR_TIMEOUT, MAX_PCM_BYTES, MIN_PCM_BYTES, VoiceRecognizer, error_wire, query_preview


TODAY = datetime(2026, 12, 6, 11, tzinfo=SHANGHAI)
PREVIEW = b"TENNIS_VOICE1\nGREEN,2026-12-07,18,20\n"
NEARBY_PREVIEW = b"TENNIS_VOICE1\nNEAR,2026-12-07,18,20\n"
PCM = bytes(MIN_PCM_BYTES)
SNAPSHOT = ["Green", "06:00", "07:00", "F", "1", "Now"]
HEADERS = {
    "Authorization": "Bearer test-token",
    "Content-Type": "application/octet-stream",
    "X-Tennis-Display": "1",
    "X-Tennis-Voice": "1",
}


class VoiceAudioGateTest(TestCase):
    def test_signal_gate_rejects_weak_audio_without_loading_decoder(self):
        factory = Mock(side_effect=RuntimeError("decoder reached"))
        runtime = SimpleNamespace(OnlineRecognizer=SimpleNamespace(from_transducer=factory))
        pairs = MIN_PCM_BYTES // 4
        with TemporaryDirectory() as directory, patch.dict("sys.modules", {"sherpa_onnx": runtime}):
            model = Path(directory)
            for filename in MODEL_FILES.values():
                (model / filename).touch()

            for samples in ((0, 0), (600, 600), (600 - 63, 600 + 63)):
                with self.subTest(samples=samples):
                    self.assertEqual(recognize(pack("<hh", *samples) * pairs, model), "")
            factory.assert_not_called()

            with patch.dict("os.environ", {}), self.assertRaisesRegex(RuntimeError, "decoder reached"):
                recognize(pack("<hh", -65, 65) * pairs, model)
            factory.assert_called_once()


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

    def test_nearby_query_formats(self):
        for transcript, expected in (
            ("查附近，明天晚上六点到八点", NEARBY_PREVIEW),
            ("查附近场馆明天晚上六点到八点", NEARBY_PREVIEW),
            ("明晚附近球场六点到八点有场吗", NEARBY_PREVIEW),
            ("帮我查明天附近的网球场18:00到20:00", NEARBY_PREVIEW),
            ("查附近网球场周六早上六点到八点", b"TENNIS_VOICE1\nNEAR,2026-12-12,06,08\n"),
        ):
            with self.subTest(transcript=transcript):
                self.assertEqual(query_preview(transcript, now=TODAY), expected)

    def test_nearby_rejects_mixed_scopes_unknown_venues_and_uncertain_windows(self):
        for transcript, reason in (
            ("查附近和绿茵明天晚上六点到八点", "VENUE"),
            ("查附近场馆和附近网球场明天晚上六点到八点", "VENUE"),
            ("查附近的禹洲国际网球场明天晚上六点到八点", "VENUE"),
            ("查陆家嘴附近明天晚上六点到八点", "VENUE"),
            ("查附近晚上六点到八点", "DATE"),
            ("查附近明天和周六晚上六点到八点", "DATE"),
            ("查附近明天六点到八点", "TIME"),
            ("查附近明天晚上六点到八点半", "TIME"),
            ("查附近明天晚上六点到八点到九点", "TIME"),
        ):
            with self.subTest(transcript=transcript):
                self.assertEqual(query_preview(transcript, now=TODAY), error_wire(reason))

    def test_relative_days_and_matching_morning_or_evening_forms(self):
        for transcript, expected in (
            ("明天早晨七点到八点", b"GREEN,2026-12-07,07,08"),
            ("明早上午七点到八点", b"GREEN,2026-12-07,07,08"),
            ("查明早上绿茵07:00到08:00", b"GREEN,2026-12-07,07,08"),
            ("明天，上午，绿茵，七点到八点", b"GREEN,2026-12-07,07,08"),
            ("查周六早上七点到八点", b"GREEN,2026-12-12,07,08"),
            ("这星期六早七点到八点", b"ERROR,DATE"),
            ("明晚傍晚六点到八点", b"GREEN,2026-12-07,18,20"),
            ("查明晚上绿茵六点到八点", b"GREEN,2026-12-07,18,20"),
            ("查星期六晚六点到八点", b"GREEN,2026-12-12,18,20"),
            ("礼拜六夜间七点到八点", b"GREEN,2026-12-12,19,20"),
            ("明天早上七点到晚上八点", b"GREEN,2026-12-07,07,20"),
        ):
            with self.subTest(transcript=transcript):
                self.assertEqual(query_preview(transcript, now=TODAY), b"TENNIS_VOICE1\n" + expected + b"\n")

    def test_weekday_boundaries_and_shanghai_midnight(self):
        saturday = datetime(2026, 12, 5, 12, tzinfo=SHANGHAI)
        monday = datetime(2026, 12, 7, 12, tzinfo=SHANGHAI)
        shanghai_sunday_just_after_midnight = datetime(2026, 12, 5, 16, 1, tzinfo=timezone.utc)
        for now, transcript, expected in (
            (saturday, "周六晚上六点到八点", b"ERROR,DATE"),
            (saturday, "本周六晚上六点到八点", b"GREEN,2026-12-05,18,20"),
            (saturday, "下个星期六晚上六点到八点", b"GREEN,2026-12-12,18,20"),
            (saturday, "礼拜天早七点到八点", b"GREEN,2026-12-06,07,08"),
            (TODAY, "这个礼拜六晚上六点到八点", b"ERROR,DATE"),
            (TODAY, "周日晚上六点到八点", b"ERROR,DATE"),
            (TODAY, "本星期天晚上六点到八点", b"GREEN,2026-12-06,18,20"),
            (TODAY, "下周日晚间六点到八点", b"GREEN,2026-12-13,18,20"),
            (TODAY, "十二月十四日晚上六点到八点", b"ERROR,DATE"),
            (monday, "下周日早上七点到八点", b"GREEN,2026-12-20,07,08"),
            (shanghai_sunday_just_after_midnight, "明早七点到八点", b"GREEN,2026-12-07,07,08"),
        ):
            with self.subTest(now=now, transcript=transcript):
                self.assertEqual(query_preview(transcript, now=now), b"TENNIS_VOICE1\n" + expected + b"\n")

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
            ("明早晚上六点到八点", "TIME"),
            ("明晚上午七点到八点", "TIME"),
            ("明晚06:00到08:00", "TIME"),
            ("明早晚上，绿茵，七点到八点", "TIME"),
            ("明晚，傍晚，绿茵，下午两点到四点", "TIME"),
            ("查晚上七点到八点", "DATE"),
            ("查明天周六晚上七点到八点", "DATE"),
            ("明天晚上六点，半到八点", "TIME"),
            ("明天晚上六点到八点，三十分", "TIME"),
            ("明天早上七点到八点。30分", "TIME"),
            ("明天上午1 0点到11点", "TIME"),
            ("明天上午1，0点到11点", "TIME"),
            ("明天06:0，0到08:00", "TIME"),
        ):
            with self.subTest(transcript=transcript):
                self.assertEqual(query_preview(transcript, now=TODAY), error_wire(reason))

    def test_recognizer_accepts_pcm_on_stdin_and_routes_transcript_to_preview(self):
        recognizer = VoiceRecognizer("/venv/bin/python", "/models/mandarin")
        transcript = "查明天绿茵网球中心晚上六点到八点"
        result = CompletedProcess([], 0, stdout=transcript.encode("utf-8"))
        with patch("voice_query._memory_too_low_for_asr", return_value=False), \
                patch("voice_query.subprocess.run", return_value=result) as run, \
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
        with patch("voice_query._memory_too_low_for_asr", return_value=False):
            with patch("voice_query.subprocess.run", side_effect=TimeoutExpired([], ASR_TIMEOUT)):
                self.assertEqual(recognizer(PCM), error_wire("UNAVAILABLE"))
            with patch("voice_query.subprocess.run", return_value=CompletedProcess([], 0, stdout=b"\xff")):
                self.assertEqual(recognizer(PCM), error_wire("UNAVAILABLE"))

    def test_asr_does_not_spawn_when_linux_memory_available_is_below_threshold(self):
        recognizer = VoiceRecognizer("/venv/bin/python", "/models/mandarin")
        with TemporaryDirectory() as directory, patch("voice_query.subprocess.run") as run:
            meminfo = Path(directory) / "meminfo"
            meminfo.write_text("MemFree: 512000 kB\nMemAvailable:   262143 kB\n", encoding="ascii")
            with patch("voice_query.MEMINFO_PATH", meminfo):
                self.assertEqual(recognizer(PCM), error_wire("BUSY"))
        run.assert_not_called()

    def test_asr_still_runs_at_threshold_or_when_linux_memory_available_is_unknown(self):
        recognizer = VoiceRecognizer("/venv/bin/python", "/models/mandarin")
        result = CompletedProcess([], 0, stdout=b"")
        for data in (None, b"MemAvailable:     262144 kB\n", b"MemFree: 123 kB\n",
                     b"MemAvailable: 123\n", b"MemAvailable: \xff kB\n"):
            with self.subTest(data=data), TemporaryDirectory() as directory:
                meminfo = Path(directory) / "meminfo"
                if data is not None:
                    meminfo.write_bytes(data)
                with patch("voice_query.MEMINFO_PATH", meminfo), \
                        patch("voice_query.subprocess.run", return_value=result) as run:
                    self.assertEqual(recognizer(PCM), error_wire("NO_SPEECH"))
                run.assert_called_once()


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
        for transcript, expected in (
            ("查绿茵明天晚上六点到八点", PREVIEW),
            ("查附近，明天晚上六点到八点", NEARBY_PREVIEW),
        ):
            with self.subTest(transcript=transcript):
                recognize = Mock(return_value=query_preview(transcript, now=TODAY))
                recovery = Mock()
                records = Queue()
                clock = [0, 2_000_000, 3_000_000, 58_000_000, 59_000_000, 60_000_000]
                with patch("serve_snapshot.time.monotonic_ns", side_effect=clock), \
                        patch("serve_snapshot.print", create=True,
                              side_effect=lambda record, **options: records.put(record)):
                    with self.server(recognize, recovery=recovery) as port:
                        self.assertEqual(self.request(port), (200, expected))
                        self.assertEqual(records.get(timeout=1),
                                         f"TENNIS_VOICE_TIMING status=200 pcm_bytes={MIN_PCM_BYTES} "
                                         "upload_ms=2 asr_ms=55 response_ms=1 outcome=reply")
                recognize.assert_called_once_with(PCM)
                self.assertEqual(recovery.mock_calls, [])
                self.assertTrue(records.empty())

    def test_voice_upload_failures_log_only_timings_and_release_lock(self):
        recognize = Mock(return_value=PREVIEW)
        records = Queue()
        reads = [TimeoutError(), None, ConnectionResetError(), PCM]
        with patch.object(SnapshotHandler, "_read_pcm", side_effect=reads), \
                patch("serve_snapshot.print", create=True,
                      side_effect=lambda record, **options: records.put(record)):
            with self.server(recognize) as port:
                self.assertEqual(self.request(port), (408, b"Audio upload timeout\n"))
                self.assertRegex(records.get(timeout=1),
                                 rf"^TENNIS_VOICE_TIMING status=408 pcm_bytes={MIN_PCM_BYTES} "
                                 r"upload_ms=\d+ asr_ms=0 response_ms=\d+ outcome=upload_timeout$")
                self.assertEqual(self.request(port), (400, b"Incomplete audio\n"))
                self.assertRegex(records.get(timeout=1),
                                 rf"^TENNIS_VOICE_TIMING status=400 pcm_bytes={MIN_PCM_BYTES} "
                                 r"upload_ms=\d+ asr_ms=0 response_ms=\d+ outcome=incomplete$")
                with self.assertRaises(ConnectionResetError):
                    self.request(port)
                self.assertRegex(records.get(timeout=1),
                                 rf"^TENNIS_VOICE_TIMING status=0 pcm_bytes={MIN_PCM_BYTES} "
                                 r"upload_ms=\d+ asr_ms=0 response_ms=0 outcome=client_disconnect$")
                self.assertEqual(self.request(port), (200, PREVIEW))
                self.assertTrue(records.get(timeout=1).endswith(" outcome=reply"))
        recognize.assert_called_once_with(PCM)
        self.assertTrue(records.empty())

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
