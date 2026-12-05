#!/usr/bin/env python3
"""Read an operator-owned official WeChat QR window without persisting it.

This module intentionally has no command-line entry point: the local HTTPS
handler owns authentication, leases, and display delivery.  It only inspects
the dedicated monitor's X11 session and returns a compact QR module matrix.
Neither a screenshot nor decoded QR content is written to a file or emitted.
"""

from __future__ import annotations

import csv
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time


_LOGIN_SIZE = (292, 396)
_LOGOUT_NOTICE_SIZE = (294, 173)
_MAIN_WIDTH_TOLERANCE = 4
_MAX_CONFIG_BYTES = 64 * 1024
_MAX_QR_PAYLOAD_BYTES = 4096
_MAX_XPM_BYTES = 128 * 1024
_MAX_CAPTURE_PNG_BYTES = 512 * 1024
_WINDOW_TIMEOUT_SECONDS = 3
_QR_TIMEOUT_SECONDS = 4
_OCR_TIMEOUT_SECONDS = 3
_READ_DEADLINE_SECONDS = 7
_SWITCH_ACCOUNT_REGION = (0, 315, 145, 395)
_SWITCH_ACCOUNT_COOLDOWN_SECONDS = 60
_DISPLAY_ENVIRONMENT_KEYS = (
    "DISPLAY", "XAUTHORITY", "PATH", "LD_LIBRARY_PATH", "LANG", "TESSDATA_PREFIX",
)


class _ReaderError(ValueError):
    """A private failure which is deliberately exposed as ``unavailable``."""


class _NoQRCode(_ReaderError):
    """The verified login window is visible, but has no QR code yet."""


def _valid_qr_matrix(matrix: list[list[bool]]) -> None:
    modules = len(matrix)
    if not 21 <= modules <= 69 or (modules - 21) % 4:
        raise _ReaderError("unsupported QR dimensions")
    if any(len(row) != modules for row in matrix):
        raise _ReaderError("QR matrix is not square")
    finder = ("1111111", "1000001", "1011101", "1011101", "1011101", "1000001", "1111111")
    for origin_x, origin_y in ((0, 0), (modules - 7, 0), (0, modules - 7)):
        for y, pattern in enumerate(finder):
            for x, bit in enumerate(pattern):
                if matrix[origin_y + y][origin_x + x] != (bit == "1"):
                    raise _ReaderError("QR finder verification failed")


def _pack_matrix(matrix: list[list[bool]]) -> bytes:
    _valid_qr_matrix(matrix)
    packed = bytearray()
    for row in matrix:
        for start in range(0, len(row), 8):
            value = 0
            for bit, dark in enumerate(row[start:start + 8]):
                if dark:
                    value |= 1 << (7 - bit)
            packed.append(value)
    return bytes(packed)


def _xpm_matrix(xpm: bytes) -> list[list[bool]]:
    """Parse qrencode's two-colour, one-character-per-pixel XPM in memory."""
    if not 1 <= len(xpm) <= _MAX_XPM_BYTES:
        raise _ReaderError("QR render size is invalid")
    try:
        text = xpm.decode("ascii")
    except UnicodeDecodeError as error:
        raise _ReaderError("QR render is not ASCII XPM") from error
    entries = re.findall(r'"([^"\\]*)"', text)
    if len(entries) < 4:
        raise _ReaderError("QR render is not XPM")
    header = entries[0].split()
    if len(header) != 4:
        raise _ReaderError("QR XPM header is invalid")
    try:
        width, height, colors, characters = (int(value) for value in header)
    except ValueError as error:
        raise _ReaderError("QR XPM header is invalid") from error
    if width != height or not 23 <= width <= 89 or colors != 2 or characters != 1:
        raise _ReaderError("QR XPM layout is unsupported")
    if len(entries) != 1 + colors + height:
        raise _ReaderError("QR XPM row count is invalid")

    palette: dict[str, bool] = {}
    for entry in entries[1:1 + colors]:
        symbol, separator, colour = entry.partition(" c ")
        colour = colour.strip().lower()
        if len(symbol) != 1 or not separator:
            raise _ReaderError("QR XPM palette is invalid")
        if colour in ("#000000", "black"):
            palette[symbol] = True
        elif colour in ("#ffffff", "white"):
            palette[symbol] = False
        else:
            raise _ReaderError("QR XPM palette is unsupported")
    if set(palette.values()) != {False, True}:
        raise _ReaderError("QR XPM palette is ambiguous")
    try:
        image = [[palette[pixel] for pixel in row] for row in entries[1 + colors:]]
    except KeyError as error:
        raise _ReaderError("QR XPM uses an unknown pixel") from error
    if any(len(row) != width for row in image):
        raise _ReaderError("QR XPM row width is invalid")

    quiet = 0
    while width > 2 * quiet and all(
        not pixel for pixel in image[quiet]
    ) and all(not pixel for pixel in image[-quiet - 1]) and all(
        not image[y][quiet] and not image[y][-quiet - 1] for y in range(quiet, height - quiet)
    ):
        quiet += 1
    if quiet < 1:
        raise _ReaderError("QR render has no quiet zone")
    matrix = [row[quiet:width - quiet] for row in image[quiet:height - quiet]]
    _valid_qr_matrix(matrix)
    return matrix


class WeChatLoginReader:
    """Fail-closed reader for the current user's dedicated WeChat X11 session."""

    def __init__(self, monitor_unit: str = "tennis-monitor.service", *, runner=subprocess.run,
                 environment_reader=None, capturer=None) -> None:
        if not re.fullmatch(r"[A-Za-z0-9@_.-]{1,160}", monitor_unit):
            raise ValueError("monitor_unit is invalid")
        self.monitor_unit = monitor_unit
        self._runner = runner
        self._environment_reader = environment_reader or self._read_process_environment
        self._capturer = capturer or self._capture_png
        self._deadline: float | None = None
        self._switch_account_cooldown: dict[str, float] = {}
        self._logout_notice_cooldown: dict[str, float] = {}

    @staticmethod
    def _read_process_environment(pid: int) -> dict[str, str]:
        raw = Path(f"/proc/{pid}/environ").read_bytes()
        return dict(
            item.split("=", 1) for item in raw.decode(errors="strict").split("\0") if "=" in item
        )

    def _command(self, args: list[str], *, input_data: bytes | None = None,
                 timeout: int = _WINDOW_TIMEOUT_SECONDS, environment: dict[str, str] | None = None
                 ) -> subprocess.CompletedProcess:
        if self._deadline is not None:
            timeout = min(timeout, self._deadline - time.monotonic())
            if timeout <= 0:
                raise _ReaderError("reader deadline elapsed")
        try:
            result = self._runner(
                args, input=input_data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                timeout=timeout, check=False, env=environment,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise _ReaderError("required local display command is unavailable") from error
        if not isinstance(result.stdout, bytes):
            raise _ReaderError("display command returned an invalid response")
        return result

    def _monitor_config(self) -> tuple[dict[str, object], dict[str, str]]:
        result = self._command(
            ["systemctl", "--user", "show", self.monitor_unit, "-p", "MainPID", "--value"]
        )
        if result.returncode:
            raise _ReaderError("monitor service is unavailable")
        try:
            pid = int(result.stdout.decode("ascii").strip())
        except (UnicodeDecodeError, ValueError) as error:
            raise _ReaderError("monitor PID is invalid") from error
        if pid < 2:
            raise _ReaderError("monitor service is inactive")
        environment = self._environment_reader(pid)
        location = environment.get("TENNIS_SOURCE_CONFIG")
        if not location or not os.path.isabs(location):
            raise _ReaderError("monitor source configuration is unavailable")
        try:
            raw = Path(location).read_bytes()
            if len(raw) > _MAX_CONFIG_BYTES:
                raise _ReaderError("monitor source configuration is too large")
            source_config = json.loads(raw.decode("utf-8"))
            sources = source_config["sources"]
            sources = [source for source in sources if source.get("venue_id") == "green-tennis-center"]
            if len(sources) != 1:
                raise _ReaderError("configured Green source is ambiguous")
            command = sources[0]["command"]
            if (not isinstance(command, list) or len(command) < 5 or command[1:3] != ["-m", "tennis.wechat_session"]
                    or command.count("--config") != 1):
                raise _ReaderError("configured Green source is not a WeChat session")
            config_index = command.index("--config") + 1
            if config_index >= len(command) or not isinstance(command[config_index], str):
                raise _ReaderError("WeChat session configuration is unavailable")
            configured_session = command[config_index]
            if configured_session == "~" or configured_session.startswith("~/"):
                monitor_home = environment.get("HOME")
                if not monitor_home or not os.path.isabs(monitor_home):
                    raise _ReaderError("monitor home is unavailable")
                session_location = os.path.join(monitor_home, configured_session[2:])
            else:
                session_location = configured_session
            if not os.path.isabs(session_location):
                raise _ReaderError("WeChat session configuration is unavailable")
            session_raw = Path(session_location).read_bytes()
            if len(session_raw) > _MAX_CONFIG_BYTES:
                raise _ReaderError("WeChat session configuration is too large")
            config = json.loads(session_raw.decode("utf-8"))
            main = config["main"]
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError) as error:
            raise _ReaderError("monitor source configuration is invalid") from error
        if not isinstance(main, dict):
            raise _ReaderError("main window configuration is invalid")
        name, title, window_class, size = (main.get(key) for key in ("name", "title", "class", "size"))
        if (not isinstance(name, str) or not isinstance(title, str) or not isinstance(window_class, str)
                or not isinstance(size, list) or len(size) != 2
                or not all(isinstance(value, int) and 100 <= value <= 3000 for value in size)
                or len(name) > 80 or len(title) > 160 or len(window_class) > 160):
            raise _ReaderError("main window configuration is invalid")
        try:
            re.compile(title, re.I)
            re.compile(window_class, re.I)
        except re.error as error:
            raise _ReaderError("main window configuration is invalid") from error
        display_environment = {key: environment[key] for key in _DISPLAY_ENVIRONMENT_KEYS if key in environment}
        if not display_environment.get("DISPLAY") or not display_environment.get("XAUTHORITY"):
            raise _ReaderError("monitor display environment is unavailable")
        return ({"name": name, "title": title, "class": window_class, "size": tuple(size)},
                display_environment)

    def _window_ids(self, window_class: str, environment: dict[str, str]) -> list[str]:
        # xdotool provides a bounded candidate set; xprop below is the actual
        # identity check, rather than trusting xdotool's class matching alone.
        result = self._command(["xdotool", "search", "--onlyvisible", "--class", window_class],
                               environment=environment)
        if result.returncode == 1 and not result.stdout:
            return []
        if result.returncode:
            raise _ReaderError("could not list display windows")
        try:
            ids = result.stdout.decode("ascii").splitlines()
        except UnicodeDecodeError as error:
            raise _ReaderError("display window IDs are invalid") from error
        if len(ids) > 16 or any(not re.fullmatch(r"[1-9][0-9]{0,18}", item) for item in ids):
            raise _ReaderError("display window list is invalid")
        return ids

    def _window_info(self, window_id: str, environment: dict[str, str]) -> dict[str, object] | None:
        prop = self._command(["xprop", "-id", window_id, "WM_CLASS"], environment=environment)
        title = self._command(["xdotool", "getwindowname", window_id], environment=environment)
        info = self._command(["xwininfo", "-id", window_id], environment=environment)
        if prop.returncode or title.returncode or info.returncode:
            return None
        try:
            prop_text = prop.stdout.decode("utf-8")
            title_text = title.stdout.decode("utf-8").rstrip("\r\n")
            info_text = info.stdout.decode("utf-8")
        except UnicodeDecodeError:
            return None
        classes = re.findall(r'"([^"\\]*)"', prop_text)
        width = re.search(r"(?m)^\s*Width:\s+(\d+)\s*$", info_text)
        height = re.search(r"(?m)^\s*Height:\s+(\d+)\s*$", info_text)
        if (not classes or not width or not height or "Map State: IsViewable" not in info_text
                or len(title_text) > 300):
            return None
        return {"id": window_id, "title": title_text, "classes": classes,
                "width": int(width.group(1)), "height": int(height.group(1))}

    @staticmethod
    def _matches_class(window: dict[str, object], pattern: str) -> bool:
        return any(re.fullmatch(pattern, value, re.I) for value in window["classes"])

    @staticmethod
    def _is_main(window: dict[str, object], spec: dict[str, object]) -> bool:
        width, height = spec["size"]
        return (WeChatLoginReader._matches_class(window, spec["class"])
                and re.fullmatch(spec["title"], window["title"], re.I) is not None
                and abs(window["width"] - width) <= _MAIN_WIDTH_TOLERANCE
                and window["height"] == height)

    @staticmethod
    def _is_login(window: dict[str, object], spec: dict[str, object]) -> bool:
        # Login's WM_CLASS may expose either product spelling, while its class
        # still has to agree with the active monitor's configured main client.
        product_class = any(value.lower() in {"wechat", "weixin"} for value in window["classes"])
        product_title = window["title"].casefold() in {"wechat", "weixin"}
        configured_title = re.fullmatch(spec["title"], window["title"], re.I) is not None
        return (WeChatLoginReader._matches_class(window, spec["class"])
                and product_class and (product_title or configured_title)
                and (window["width"], window["height"]) == _LOGIN_SIZE)

    def _current_windows(self, spec: dict[str, object], environment: dict[str, str]
                         ) -> tuple[list[dict[str, object]], list[dict[str, object]], list[dict[str, object]]]:
        windows = [self._window_info(window_id, environment)
                   for window_id in self._window_ids(spec["class"], environment)]
        verified = [window for window in windows if window is not None]
        return ([window for window in verified if self._is_main(window, spec)],
                [window for window in verified if self._is_login(window, spec)],
                [window for window in verified if self._is_logout_notice(window, spec)])

    def _capture_png(self, window_id: str, width: int, height: int,
                     environment: dict[str, str]) -> bytes:
        """Run the existing guarded XGetImage helper with output held in RAM."""
        if (width, height) not in {_LOGIN_SIZE, _LOGOUT_NOTICE_SIZE} or not re.fullmatch(r"[1-9][0-9]{0,18}", window_id):
            raise _ReaderError("login capture request is invalid")
        adjacent = Path(__file__).with_name("capture_login_window.py")
        fallback = Path(__file__).resolve().parents[2] / "Tennis_RLCD_VPS/tools/capture_login_window.py"
        helper = adjacent if adjacent.is_file() else fallback
        if not helper.is_file():
            raise _ReaderError("login capture helper is unavailable")
        arguments = [sys.executable, str(helper)]
        if (width, height) == _LOGOUT_NOTICE_SIZE:
            arguments.append("--logout-notice")
        arguments.append(hex(int(window_id)))
        result = self._command(arguments, environment=environment)
        if result.returncode or not 8 <= len(result.stdout) <= _MAX_CAPTURE_PNG_BYTES:
            raise _ReaderError("login capture failed")
        if not result.stdout.startswith(b"\x89PNG\r\n\x1a\n"):
            raise _ReaderError("login capture is not PNG")
        return result.stdout

    def _decode_matrix(self, png: bytes, environment: dict[str, str]) -> list[list[bool]]:
        decoded = self._command(
            ["zbarimg", "-q", "--raw", "-Sdisable", "-Sqrcode.enable", "-"],
            input_data=png, timeout=_QR_TIMEOUT_SECONDS, environment=environment,
        )
        if not decoded.stdout and decoded.returncode in (0, 4):
            raise _NoQRCode("no QR code is visible")
        if decoded.returncode or not decoded.stdout or len(decoded.stdout) > _MAX_QR_PAYLOAD_BYTES + 1:
            raise _ReaderError("QR decoding failed")
        # zbar --raw emits one newline-delimited record per symbol.  Refuse a
        # payload containing a newline too: it cannot prove one symbol safely.
        if not decoded.stdout.endswith(b"\n") or decoded.stdout.count(b"\n") != 1:
            raise _ReaderError("expected exactly one QR code")
        payload = decoded.stdout[:-1]
        if not payload:
            raise _ReaderError("QR payload is empty")
        rendered = self._command(
            ["qrencode", "-t", "XPM", "-s", "1", "-m", "4", "-l", "M", "-o", "-"],
            input_data=payload, timeout=_QR_TIMEOUT_SECONDS,
            environment=environment,
        )
        if rendered.returncode or not rendered.stdout:
            raise _ReaderError("QR rendering failed")
        return _xpm_matrix(rendered.stdout)

    def _switch_account_point(self, png: bytes, environment: dict[str, str]) -> tuple[int, int] | None:
        """Return one verified recovery-control centre; never expose OCR output."""
        if not environment.get("TESSDATA_PREFIX"):
            return None
        ocr_environment = dict(environment)
        ocr_environment.update({"OMP_THREAD_LIMIT": "1", "OMP_NUM_THREADS": "1"})
        result = self._command(
            ["tesseract", "stdin", "stdout", "-l", "eng", "--psm", "11", "tsv"],
            input_data=png, timeout=_OCR_TIMEOUT_SECONDS, environment=ocr_environment,
        )
        if result.returncode or not result.stdout or len(result.stdout) > 64 * 1024:
            return None
        try:
            rows = csv.DictReader(result.stdout.decode("utf-8").splitlines(), delimiter="\t")
            lines: dict[tuple[str, str, str, str], list[tuple[int, int, int, int, int, str]]] = {}
            for row in rows:
                if row.get("level") != "5" or not row.get("text"):
                    continue
                key = tuple(row[field] for field in ("page_num", "block_num", "par_num", "line_num"))
                word, left, top, width, height = (
                    int(row["word_num"]), int(row["left"]), int(row["top"]),
                    int(row["width"]), int(row["height"]),
                )
                if left < 0 or top < 0 or width < 1 or height < 1:
                    return None
                lines.setdefault(key, []).append((word, left, top, width, height, row["text"]))
        except (KeyError, TypeError, ValueError, UnicodeDecodeError, csv.Error):
            return None
        matches = []
        for words in lines.values():
            words.sort()
            if " ".join(word[5] for word in words).casefold() != "switch account":
                continue
            left, top = min(word[1] for word in words), min(word[2] for word in words)
            right, bottom = max(word[1] + word[3] for word in words), max(word[2] + word[4] for word in words)
            matches.append((left, top, right, bottom))
        if len(matches) != 1:
            return None
        left, top, right, bottom = matches[0]
        region_left, region_top, region_right, region_bottom = _SWITCH_ACCOUNT_REGION
        if not (region_left <= left < right <= region_right and region_top <= top < bottom <= region_bottom):
            return None
        return ((left + right) // 2, (top + bottom) // 2)

    @staticmethod
    def _is_logout_notice(window: dict[str, object], spec: dict[str, object]) -> bool:
        product_class = any(value.lower() in {"wechat", "weixin"} for value in window["classes"])
        product_title = window["title"].casefold() in {"wechat", "weixin"}
        configured_title = re.fullmatch(spec["title"], window["title"], re.I) is not None
        return (WeChatLoginReader._matches_class(window, spec["class"])
                and product_class and (product_title or configured_title)
                and (window["width"], window["height"]) == _LOGOUT_NOTICE_SIZE)

    def _logout_notice_point(self, png: bytes, environment: dict[str, str]) -> tuple[int, int] | None:
        """Recognize only this run's known forced-logout notice and its sole OK control."""
        if not environment.get("TESSDATA_PREFIX"):
            return None
        ocr_environment = dict(environment)
        ocr_environment.update({"OMP_THREAD_LIMIT": "1", "OMP_NUM_THREADS": "1"})
        result = self._command(
            ["tesseract", "stdin", "stdout", "-l", "eng", "--psm", "11", "tsv"],
            input_data=png, timeout=_OCR_TIMEOUT_SECONDS, environment=ocr_environment,
        )
        if result.returncode or not result.stdout or len(result.stdout) > 64 * 1024:
            return None
        try:
            rows = csv.DictReader(result.stdout.decode("utf-8").splitlines(), delimiter="\t")
            lines: dict[tuple[str, str, str, str], list[tuple[int, int, int, int, int, str]]] = {}
            for row in rows:
                if row.get("level") != "5" or not row.get("text"):
                    continue
                key = tuple(row[field] for field in ("page_num", "block_num", "par_num", "line_num"))
                word, left, top, width, height = (
                    int(row["word_num"]), int(row["left"]), int(row["top"]),
                    int(row["width"]), int(row["height"]),
                )
                if left < 0 or top < 0 or width < 1 or height < 1:
                    return None
                lines.setdefault(key, []).append((word, left, top, width, height, row["text"]))
        except (KeyError, TypeError, ValueError, UnicodeDecodeError, csv.Error):
            return None
        rendered = []
        for words in lines.values():
            words.sort()
            left, top = min(word[1] for word in words), min(word[2] for word in words)
            right, bottom = max(word[1] + word[3] for word in words), max(word[2] + word[4] for word in words)
            rendered.append((" ".join(word[5] for word in words), left, top, right, bottom))
        signed_out = [line for line in rendered
                      if re.fullmatch(r"you have signed out of weixin[.!?]?", line[0].strip().casefold())]
        ok = [line for line in rendered if line[0].casefold() == "ok"]
        if len(signed_out) != 1 or len(ok) != 1:
            return None
        _, left, top, right, bottom = ok[0]
        if not (135 <= left <= 139 and 114 <= top <= 118 and 18 <= right - left <= 22
                and 9 <= bottom - top <= 13):
            return None
        return ((left + right) // 2, (top + bottom) // 2)

    def _pointer_is_login_or_parent(self, window_id: str, point: tuple[int, int],
                                    environment: dict[str, str]) -> bool:
        """Accept the login client or its exact non-root X11 parent at the target point."""
        tree = self._command(["xwininfo", "-id", window_id, "-tree"], environment=environment)
        geometry = self._command(["xwininfo", "-id", window_id], environment=environment)
        location = self._command(["xdotool", "getmouselocation", "--shell"], environment=environment)
        if tree.returncode or geometry.returncode or location.returncode:
            return False
        try:
            tree_text = tree.stdout.decode("utf-8")
            geometry_text = geometry.stdout.decode("utf-8")
            location_items = dict(line.split("=", 1) for line in location.stdout.decode("ascii").splitlines()
                                  if "=" in line)
            parent_match = re.search(r"(?mi)^\s*Parent window id:\s*0x([0-9a-f]+)\b", tree_text)
            root_match = re.search(r"(?mi)^\s*Root window id:\s*0x([0-9a-f]+)\b", tree_text)
            origin_x = int(re.search(r"(?mi)^\s*Absolute upper-left X:\s*(-?\d+)\s*$", geometry_text).group(1))
            origin_y = int(re.search(r"(?mi)^\s*Absolute upper-left Y:\s*(-?\d+)\s*$", geometry_text).group(1))
            parent, root = int(parent_match.group(1), 16), int(root_match.group(1), 16)
            pointer_window, pointer_x, pointer_y = (int(location_items[key]) for key in ("WINDOW", "X", "Y"))
        except (AttributeError, KeyError, UnicodeDecodeError, ValueError):
            return False
        expected_x, expected_y = origin_x + point[0], origin_y + point[1]
        on_client_or_parent = (pointer_window == int(window_id)
                               or (parent != root and pointer_window == parent))
        return on_client_or_parent and abs(pointer_x - expected_x) <= 1 and abs(pointer_y - expected_y) <= 1

    def _recover_switch_account(self, window: dict[str, object], png: bytes, spec: dict[str, object],
                                environment: dict[str, str]) -> None:
        """Click only the freshly OCR-verified owner-authorized recovery control."""
        now = time.monotonic()
        previous = self._switch_account_cooldown.get(window["id"])
        if previous is not None and now - previous < _SWITCH_ACCOUNT_COOLDOWN_SECONDS:
            return
        point = self._switch_account_point(png, environment)
        if point is None:
            return
        main, login, modal = self._current_windows(spec, environment)
        if main or modal or len(login) != 1 or login[0]["id"] != window["id"]:
            return
        move = self._command(["xdotool", "mousemove", "--window", window["id"], str(point[0]), str(point[1])],
                             environment=environment)
        if move.returncode or not self._pointer_is_login_or_parent(window["id"], point, environment):
            return
        # Set this before the click: a timeout can occur after XTest accepted
        # the event, so retrying immediately could click the control twice.
        self._switch_account_cooldown[window["id"]] = now
        self._command(["xdotool", "click", "1"], environment=environment)

    def _recover_logout_notice(self, notice: dict[str, object], png: bytes, spec: dict[str, object],
                               environment: dict[str, str]) -> None:
        now = time.monotonic()
        previous = self._logout_notice_cooldown.get(notice["id"])
        if previous is not None and now - previous < _SWITCH_ACCOUNT_COOLDOWN_SECONDS:
            return
        point = self._logout_notice_point(png, environment)
        if point is None:
            return
        main, login, modal = self._current_windows(spec, environment)
        if main or len(login) != 1 or len(modal) != 1 or modal[0]["id"] != notice["id"]:
            return
        move = self._command(["xdotool", "mousemove", "--window", notice["id"], str(point[0]), str(point[1])],
                             environment=environment)
        if move.returncode or not self._pointer_is_login_or_parent(notice["id"], point, environment):
            return
        self._logout_notice_cooldown[notice["id"]] = now
        self._command(["xdotool", "click", "1"], environment=environment)

    def read(self) -> tuple[str, int, bytes]:
        """Return ``ready``, ``login``, or ``unavailable`` without diagnostics."""
        try:
            self._deadline = time.monotonic() + _READ_DEADLINE_SECONDS
            spec, environment = self._monitor_config()
            main, login, modal = self._current_windows(spec, environment)
            if len(main) == 1 and not login and not modal:
                return "ready", 0, b""
            if len(login) != 1 or main or len(modal) > 1:
                return "unavailable", 0, b""
            if modal:
                notice = modal[0]
                png = self._capturer(notice["id"], _LOGOUT_NOTICE_SIZE[0], _LOGOUT_NOTICE_SIZE[1], environment)
                try:
                    self._recover_logout_notice(notice, png, spec, environment)
                except _ReaderError:
                    pass
                return "login", 0, b""
            window = login[0]
            png = self._capturer(window["id"], _LOGIN_SIZE[0], _LOGIN_SIZE[1], environment)
            no_qr_code = False
            try:
                matrix = self._decode_matrix(png, environment)
            except _NoQRCode:
                no_qr_code = True
                matrix = None
            except _ReaderError:
                # The login window itself remains useful status information
                # when zbar/qrencode is absent, busy, or cannot prove a usable
                # code.  Never substitute an unverified matrix.
                matrix = None
            # A window can be replaced during capture; classify it again before
            # returning a matrix or a no-code login state.
            current_main, current_login, current_modal = self._current_windows(spec, environment)
            if (current_main or current_modal or len(current_login) != 1
                    or current_login[0]["id"] != window["id"]):
                return "unavailable", 0, b""
            if matrix is None:
                if no_qr_code:
                    try:
                        self._recover_switch_account(window, png, spec, environment)
                    except _ReaderError:
                        pass
                return "login", 0, b""
            return "login", len(matrix), _pack_matrix(matrix)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, _ReaderError):
            return "unavailable", 0, b""
        finally:
            self._deadline = None
