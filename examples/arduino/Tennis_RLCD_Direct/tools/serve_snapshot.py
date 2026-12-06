#!/usr/bin/env python3
"""Serve authenticated Tennis snapshots, WeChat login recovery and voice previews.

The collector publishes ``{"captured_at": "...", "lines": [six strings]}``
by atomically replacing --snapshot.  Login recovery reads the locally verified
official client window, with QR data held in memory only.
"""

import argparse
from datetime import datetime, timedelta, timezone
import ipaddress
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import secrets
import ssl
import subprocess
import sys
from threading import Lock
import time


MAX_SNAPSHOT_BYTES = 16 * 1024
MAX_RESPONSE_BYTES = 899  # The display protocol allows fewer than 900 bytes.
FRESH_FOR = timedelta(minutes=35)
SNAPSHOT_PATH = "/v1/snapshot"
DISPLAY_HEADER = "X-Tennis-Display"
CALENDAR_HEADER = "X-Tennis-Calendar"
TEXT = "text/plain; charset=utf-8"
QR_DISPLAY_LEASE_MS = 12000
RECOVERY_RETRY_SECONDS = 90
VOICE_HEADER = "X-Tennis-Voice"
VOICE_CONTENT_TYPE = "application/octet-stream"
VOICE_BODY_TIMEOUT = 3


class SnapshotUnavailable(ValueError):
    """Raised when there is no valid fresh display snapshot."""


def read_bounded(path, limit):
    """Read a small local file without accepting an unexpectedly large input."""
    with path.open("rb") as source:
        data = source.read(limit + 1)
    if len(data) > limit:
        raise SnapshotUnavailable("input exceeds its size limit")
    return data


def load_bearer_token(path):
    """Read one printable ASCII bearer token from a private local file."""
    raw = read_bounded(path, 4096)
    if raw.endswith(b"\n"):
        raw = raw[:-1]
        if raw.endswith(b"\r"):
            raw = raw[:-1]
    if not raw or any(byte < 33 or byte > 126 for byte in raw):
        raise SnapshotUnavailable("token file must contain one printable token")
    return raw


def parse_captured_at(value):
    if not isinstance(value, str):
        raise SnapshotUnavailable("captured_at is not an ISO-8601 string")
    try:
        captured_at = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise SnapshotUnavailable("captured_at is invalid") from error
    if captured_at.tzinfo is None or captured_at.utcoffset() is None:
        raise SnapshotUnavailable("captured_at must include a timezone")
    return captured_at.astimezone(timezone.utc)


def validate_lines(value):
    if not isinstance(value, list) or len(value) != 6:
        raise SnapshotUnavailable("snapshot must contain exactly six lines")
    if any(
        not isinstance(line, str)
        or not line
        or "\n" in line
        or "\r" in line
        or any(ord(character) < 32 or ord(character) == 127 for character in line)
        for line in value
    ):
        raise SnapshotUnavailable("snapshot lines are invalid")
    payload = "\n".join(value).encode("utf-8")
    if len(payload) > MAX_RESPONSE_BYTES:
        raise SnapshotUnavailable("snapshot exceeds the display capacity")
    return payload


def load_fresh_snapshot(path, now=None, not_before=None):
    """Return a response body only when the atomically published snapshot is fresh."""
    try:
        document = json.loads(read_bounded(path, MAX_SNAPSHOT_BYTES).decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise SnapshotUnavailable("snapshot cannot be read") from error
    if not isinstance(document, dict):
        raise SnapshotUnavailable("snapshot must be an object")
    captured_at = parse_captured_at(document.get("captured_at"))
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None or current_time.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    age = current_time.astimezone(timezone.utc) - captured_at
    if age < timedelta(0) or age > FRESH_FOR or (not_before is not None and captured_at < not_before):
        raise SnapshotUnavailable("snapshot is stale")
    return validate_lines(document.get("lines"))


def is_loopback_host(host):
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def request_green_collection():
    try:
        subprocess.run(["systemctl", "--user", "start", "--no-block",
                        "tennis-display-green-collect.service"],
                       check=True, timeout=2, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        print("Could not schedule post-login Green collection", file=sys.stderr)


class DisplayRecovery:
    def __init__(self, login_reader, *, request_collection=request_green_collection,
                 monotonic=time.monotonic, wall_clock=lambda: datetime.now(timezone.utc)):
        self.login_reader = login_reader
        self.request_collection = request_collection
        self.monotonic = monotonic
        self.wall_clock = wall_clock
        self.saw_login = False
        self.snapshot_not_before = None
        # This remains set after a login.  A single new calendar period must
        # never make older pre-login periods visible again.
        self.calendar_not_before = None
        self.next_collection_at = 0.0

    @staticmethod
    def qr_response(modules, bits):
        if not 21 <= modules <= 69 or modules % 4 != 1 or len(bits) != modules * ((modules + 7) // 8):
            return b"TENNIS_WAIT_LOGIN\n", TEXT
        return (f"TENNIS_QR {modules} {QR_DISPLAY_LEASE_MS}\n".encode("ascii") + bits,
                "application/octet-stream")

    def _state_response(self):
        state, modules, bits = self.login_reader.read()
        now = self.monotonic()
        if state == "login":
            self.saw_login = True
            return self.qr_response(modules, bits), None, now
        if state != "ready":
            return (b"TENNIS_UNAVAILABLE\n", TEXT), None, now

        current_time = self.wall_clock()
        if self.saw_login:
            self.saw_login = False
            self.snapshot_not_before = current_time
            self.calendar_not_before = current_time
            self.next_collection_at = now
        return None, current_time, now

    def _schedule_collection_if_needed(self, now, not_before):
        if not_before is not None and now >= self.next_collection_at:
            self.next_collection_at = now + RECOVERY_RETRY_SECONDS
            self.request_collection()

    def response(self, snapshot_path):
        immediate, current_time, now = self._state_response()
        if immediate is not None:
            return immediate
        try:
            snapshot = load_fresh_snapshot(snapshot_path, now=current_time, not_before=self.snapshot_not_before)
        except SnapshotUnavailable:
            self._schedule_collection_if_needed(now, self.snapshot_not_before)
            return b"TENNIS_WAIT_STOCK\n", TEXT
        self.snapshot_not_before = None
        return snapshot, TEXT

    def calendar_response(self, calendar_path, *, window=None):
        """Return login state or the optional calendar without rereading WeChat."""
        immediate, current_time, now = self._state_response()
        if immediate is not None:
            return immediate
        from calendar_snapshot import (
            CalendarUnavailable,
            calendar_header,
            load_calendar_wire,
            load_window_calendar_wire,
        )

        try:
            if window is None:
                calendar = load_calendar_wire(calendar_path, now=current_time, not_before=self.calendar_not_before)
                fresh_grid = calendar.count(b"\n") > 2
            else:
                calendar, fresh_grid = load_window_calendar_wire(
                    calendar_path, window, now=current_time, not_before=self.calendar_not_before,
                )
        except CalendarUnavailable:
            calendar = calendar_header(current_time, window)[0]
            fresh_grid = False
        if self.calendar_not_before is not None and not fresh_grid:
            self._schedule_collection_if_needed(now, self.calendar_not_before)
            return b"TENNIS_WAIT_STOCK\n", TEXT
        return calendar, TEXT

    def detail_response(self, calendar_path, detail, *, timetable=False):
        """Use the calendar recovery cutoff for the selected court detail."""
        immediate, current_time, now = self._state_response()
        if immediate is not None:
            return immediate
        from calendar_snapshot import CalendarUnavailable
        from court_detail import detail_header, load_detail_wire

        try:
            body, fresh_grid = load_detail_wire(
                calendar_path, detail, now=current_time, not_before=self.calendar_not_before, timetable=timetable,
            )
        except CalendarUnavailable:
            body, fresh_grid = detail_header(detail, timetable=timetable), False
        if self.calendar_not_before is not None and not fresh_grid:
            self._schedule_collection_if_needed(now, self.calendar_not_before)
            return b"TENNIS_WAIT_STOCK\n", TEXT
        return body, TEXT

    def nearby_response(self, calendar_path, query, *, registry_path=None, version=5):
        immediate, current_time, now = self._state_response()
        if immediate is not None:
            return immediate
        from nearby_snapshot import load_nearby_wire

        body, fresh_grid = load_nearby_wire(
            calendar_path, query, now=current_time, not_before=self.calendar_not_before, registry_path=registry_path,
            version=version,
        )
        if self.calendar_not_before is not None and not fresh_grid:
            self._schedule_collection_if_needed(now, self.calendar_not_before)
            return b"TENNIS_WAIT_STOCK\n", TEXT
        return body, TEXT


class SnapshotServer(ThreadingHTTPServer):
    request_queue_size = 4

    def __init__(self, address, handler_class, snapshot_path, token_path, tls_context, recovery=None,
                 calendar_path=None, voice_recognizer=None, nearby_registry_path=None):
        super().__init__(address, handler_class)
        self.snapshot_path = snapshot_path
        self.token_path = token_path
        self.tls_context = tls_context
        self.recovery = recovery
        self.calendar_path = calendar_path
        self.nearby_registry_path = nearby_registry_path
        self.recovery_lock = Lock()
        self.voice_recognizer = voice_recognizer
        self.voice_lock = Lock()

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(5)
        if self.tls_context is not None:
            try:
                connection = self.tls_context.wrap_socket(connection, server_side=True)
            except OSError:
                connection.close()
                raise
        return connection, address


class SnapshotHandler(BaseHTTPRequestHandler):
    server_version = "TennisSnapshot/1"
    sys_version = ""

    def log_message(self, format, *args):
        """Avoid writing credentials or snapshot contents to access logs."""

    def send_plain(self, status, body, headers=None, *, content_type=TEXT):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        if headers:
            for name, value in headers.items():
                self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self):
        try:
            expected_token = load_bearer_token(self.server.token_path)
        except (OSError, SnapshotUnavailable):
            self.send_plain(503, b"Service unavailable\n")
            return False
        authorization = self.headers.get("Authorization")
        if not authorization or not authorization.startswith("Bearer "):
            self.send_plain(
                401,
                b"Unauthorized\n",
                {"WWW-Authenticate": "Bearer"},
            )
            return False
        try:
            supplied_token = authorization[7:].encode("latin-1")
        except UnicodeEncodeError:
            supplied_token = b""
        if not secrets.compare_digest(supplied_token, expected_token):
            self.send_plain(
                401,
                b"Unauthorized\n",
                {"WWW-Authenticate": "Bearer"},
            )
            return False
        return True

    def do_GET(self):
        if self.path != SNAPSHOT_PATH:
            self.send_plain(404, b"Not found\n")
            return
        if not self._authorized():
            return
        display_request = self.headers.get_all(DISPLAY_HEADER) == ["1"]
        calendar_values = self.headers.get_all(CALENDAR_HEADER) if display_request else None
        window = None
        detail = None
        nearby = None
        nearby_version = 5
        timetable = False
        if calendar_values and calendar_values != ["1"]:
            from calendar_snapshot import parse_window_header
            from court_detail import parse_detail_header

            if len(calendar_values) == 1:
                selector = calendar_values[0]
                if selector.startswith(("5,", "6,")):
                    from nearby_snapshot import parse_nearby_header

                    nearby = parse_nearby_header(selector)
                    nearby_version = int(selector[0])
                else:
                    window = parse_window_header(selector)
                    if window is None:
                        timetable = selector.startswith("4,")
                        detail = parse_detail_header(selector, timetable=timetable)
            if window is None and detail is None and nearby is None:
                self.send_plain(400, b"Invalid calendar window\n")
                return
            if self.server.recovery is None or self.server.calendar_path is None:
                self.send_plain(503, b"Calendar unavailable\n")
                return
        if (self.server.recovery is not None and self.server.calendar_path is not None
                and calendar_values):
            status = 200
            with self.server.recovery_lock:
                if nearby is not None:
                    from calendar_snapshot import CalendarUnavailable

                    try:
                        body, content_type = self.server.recovery.nearby_response(
                            self.server.calendar_path, nearby, registry_path=self.server.nearby_registry_path,
                            version=nearby_version,
                        )
                    except CalendarUnavailable:
                        status, body, content_type = 503, b"Nearby unavailable\n", TEXT
                elif detail is not None:
                    body, content_type = self.server.recovery.detail_response(
                        self.server.calendar_path, detail, timetable=timetable,
                    )
                else:
                    body, content_type = self.server.recovery.calendar_response(self.server.calendar_path, window=window)
            self.send_plain(status, body, {DISPLAY_HEADER: "1", CALENDAR_HEADER: calendar_values[0]},
                            content_type=content_type)
            return
        if self.server.recovery is not None and display_request:
            with self.server.recovery_lock:
                body, content_type = self.server.recovery.response(self.server.snapshot_path)
            self.send_plain(200, body, {DISPLAY_HEADER: "1"}, content_type=content_type)
            return
        try:
            body = load_fresh_snapshot(self.server.snapshot_path)
        except (OSError, SnapshotUnavailable):
            self.send_plain(503, b"Fresh snapshot unavailable\n")
            return
        self.send_plain(200, body)

    def do_HEAD(self):
        methods = "GET, POST" if self.path == SNAPSHOT_PATH and self.server.voice_recognizer else "GET"
        self.send_plain(405, b"Method not allowed\n", {"Allow": methods})

    def _read_pcm(self, length):
        deadline = time.monotonic() + VOICE_BODY_TIMEOUT
        previous_timeout = self.connection.gettimeout()
        pcm = bytearray()
        try:
            while len(pcm) < length:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError
                self.connection.settimeout(remaining)
                block = self.rfile.read1(min(length - len(pcm), 16_384))
                if not block:
                    return None
                pcm.extend(block)
        finally:
            self.connection.settimeout(previous_timeout)
        return pcm

    def do_POST(self):
        if self.server.voice_recognizer is None:
            self.send_plain(405, b"Method not allowed\n", {"Allow": "GET"})
            return
        self.close_connection = True
        if self.path != SNAPSHOT_PATH:
            self.send_plain(404, b"Not found\n")
            return
        if not self._authorized():
            return
        if self.headers.get_all(VOICE_HEADER) != ["1"] or self.headers.get_all(DISPLAY_HEADER) != ["1"]:
            self.send_plain(400, b"Invalid voice request\n")
            return
        if self.headers.get_all("Content-Type") != [VOICE_CONTENT_TYPE]:
            self.send_plain(415, b"Unsupported audio type\n")
            return
        lengths = self.headers.get_all("Content-Length")
        if lengths is None:
            self.send_plain(411, b"Content-Length required\n")
            return
        if (len(lengths) != 1 or self.headers.get_all("Transfer-Encoding") is not None
                or not lengths[0].isascii() or not lengths[0].isdigit()):
            self.send_plain(400, b"Invalid Content-Length\n")
            return

        from voice_query import MAX_PCM_BYTES, MIN_PCM_BYTES, error_wire

        if len(lengths[0]) > 6:
            self.send_plain(413, b"Audio too large\n")
            return
        length = int(lengths[0])
        if length > MAX_PCM_BYTES:
            self.send_plain(413, b"Audio too large\n")
            return
        if length < MIN_PCM_BYTES or length % 2:
            self.send_plain(400, b"Invalid PCM length\n")
            return
        voice_acquired = self.server.voice_lock.acquire(blocking=False)
        upload_ms = asr_ms = response_ms = 0
        status, outcome = 0, "error"
        try:
            if voice_acquired:
                started = time.monotonic_ns()
                try:
                    pcm = self._read_pcm(length)
                except TimeoutError:
                    status, body, outcome = 408, b"Audio upload timeout\n", "upload_timeout"
                else:
                    if pcm is None:
                        status, body, outcome = 400, b"Incomplete audio\n", "incomplete"
                finally:
                    upload_ms = (time.monotonic_ns() - started) // 1_000_000
                if status == 0:
                    started = time.monotonic_ns()
                    try:
                        body = self.server.voice_recognizer(pcm)
                    finally:
                        asr_ms = (time.monotonic_ns() - started) // 1_000_000
                    status, outcome = 200, "reply"
            else:
                status, body, outcome = 200, error_wire("BUSY"), "busy"
            started = time.monotonic_ns()
            try:
                self.send_plain(status, body)
            except TimeoutError:
                outcome = "response_timeout"
            finally:
                response_ms = (time.monotonic_ns() - started) // 1_000_000
        except ConnectionError:
            outcome = "client_disconnect"
        finally:
            if voice_acquired:
                self.server.voice_lock.release()
            # Report after the response and release. No request or recognition content belongs here.
            try:
                print(f"TENNIS_VOICE_TIMING status={status} pcm_bytes={length} upload_ms={upload_ms} "
                      f"asr_ms={asr_ms} response_ms={response_ms} outcome={outcome}", file=sys.stderr, flush=True)
            except OSError:
                pass


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", required=True, type=Path,
                        help="atomically published local JSON snapshot")
    parser.add_argument("--token-file", required=True, type=Path,
                        help="private file containing one bearer token")
    parser.add_argument("--host", required=True,
                        help="specific address to bind, such as 0.0.0.0 or 127.0.0.1")
    parser.add_argument("--port", required=True, type=int,
                        help="TCP port to bind (1-65535)")
    parser.add_argument("--cert-file", type=Path,
                        help="PEM certificate chain for direct TLS")
    parser.add_argument("--key-file", type=Path,
                        help="PEM private key for direct TLS")
    parser.add_argument("--allow-http-localhost", action="store_true",
                        help="allow plaintext HTTP only on a loopback address behind a reverse proxy")
    parser.add_argument("--wechat-recovery", action="store_true",
                        help="enable authenticated recovery from the dedicated local WeChat session")
    parser.add_argument("--calendar", type=Path,
                        help="optional atomically published local calendar JSON for display clients")
    parser.add_argument("--voice-python", type=Path, help="Python interpreter for the local ASR environment")
    parser.add_argument("--voice-model", type=Path, help="directory of the local Mandarin ASR model")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    if not 1 <= args.port <= 65535:
        raise SystemExit("--port must be between 1 and 65535")
    has_certificate = args.cert_file is not None
    has_key = args.key_file is not None
    if has_certificate != has_key:
        raise SystemExit("--cert-file and --key-file must be supplied together")
    if not has_certificate:
        if not args.allow_http_localhost:
            raise SystemExit("direct TLS requires --cert-file and --key-file")
        if not is_loopback_host(args.host):
            raise SystemExit("--allow-http-localhost requires a loopback --host")
    context = None
    if has_certificate:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(args.cert_file, args.key_file)
    recovery = None
    if args.wechat_recovery:
        from wechat_login import WeChatLoginReader

        recovery = DisplayRecovery(WeChatLoginReader())
    voice = None
    if (args.voice_python is None) != (args.voice_model is None):
        raise SystemExit("--voice-python and --voice-model must be supplied together")
    if args.voice_python is not None:
        from voice_query import VoiceRecognizer

        python_path = args.voice_python.expanduser().absolute()
        model_dir = args.voice_model.expanduser().absolute()
        if not python_path.is_file() or not model_dir.is_dir():
            raise SystemExit("Voice interpreter or model directory does not exist")
        voice = VoiceRecognizer(python_path, model_dir)
    server = SnapshotServer((args.host, args.port), SnapshotHandler,
                            args.snapshot, args.token_file, context, recovery, args.calendar, voice)
    protocol = "https" if has_certificate else "http"
    print(f"Serving Tennis snapshot on {protocol}://{args.host}:{args.port}{SNAPSHOT_PATH}",
          file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
