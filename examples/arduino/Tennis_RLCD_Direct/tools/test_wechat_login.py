#!/usr/bin/env python3
"""Focused offline checks for tools.wechat_login; no X11 or QR tools required."""

import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest


MODULE = Path(__file__).with_name("wechat_login.py")
SPEC = importlib.util.spec_from_file_location("wechat_login", MODULE)
wechat_login = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(wechat_login)


def matrix_with_finders():
    matrix = [[False] * 21 for _ in range(21)]
    finder = ("1111111", "1000001", "1011101", "1011101", "1011101", "1000001", "1111111")
    for left, top in ((0, 0), (14, 0), (0, 14)):
        for y, row in enumerate(finder):
            for x, value in enumerate(row):
                matrix[top + y][left + x] = value == "1"
    return matrix


def xpm(matrix):
    bordered = [[False] * 29 for _ in range(29)]
    for y, row in enumerate(matrix):
        bordered[y + 4][4:25] = row
    rows = ["".join("." if cell else " " for cell in row) for row in bordered]
    return ('static char *q[] = {\n"29 29 2 1",\n"  c #FFFFFF",\n". c #000000",\n'
            + ",\n".join('"' + row + '"' for row in rows) + "\n};\n").encode("ascii")


def source_configs(directory):
    session = Path(directory) / "green-session.json"
    session.write_text('{"main":{"name":"main","class":"wechat","title":"Weixin","size":[917,667]}}')
    nearby = Path(directory) / "nearby.json"
    nearby.write_text('{"sources":[{"venue_id":"green-tennis-center","command":'
                      '["{python}","-m","tennis.wechat_session","--config","' + str(session) + '"]}]}')
    return nearby


def monitor_environment(config, *, tessdata=False):
    environment = {"TENNIS_SOURCE_CONFIG": str(config), "DISPLAY": ":99", "XAUTHORITY": "/tmp/xauth",
                   "PATH": "/usr/bin", "LD_LIBRARY_PATH": "/usr/lib", "LANG": "C.UTF-8"}
    if tessdata:
        environment["TESSDATA_PREFIX"] = "/private/tessdata"
    return environment


def login_tsv(*lines):
    header = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
    rows = []
    for block, line, word, left, top, width, height, text in lines:
        rows.append(f"5\t1\t{block}\t1\t{line}\t{word}\t{left}\t{top}\t{width}\t{height}\t96\t{text}")
    return (header + "\n" + "\n".join(rows) + "\n").encode()


class ReaderTests(unittest.TestCase):
    def test_verified_main_window_is_ready(self):
        with tempfile.TemporaryDirectory() as temporary:
            config = source_configs(temporary)

            def runner(args, **kwargs):
                if args[0] == "systemctl":
                    return subprocess.CompletedProcess(args, 0, b"42\n", b"")
                if args[:2] == ["xdotool", "search"]:
                    return subprocess.CompletedProcess(args, 0, b"101\n", b"")
                if args[:2] == ["xdotool", "getwindowname"]:
                    return subprocess.CompletedProcess(args, 0, b"Weixin\n", b"")
                if args[0] == "xprop":
                    return subprocess.CompletedProcess(args, 0, b'WM_CLASS(STRING) = "wechat", "wechat"\n', b"")
                if args[0] == "xwininfo":
                    return subprocess.CompletedProcess(args, 0, b"  Width: 920\n  Height: 667\n  Map State: IsViewable\n", b"")
                raise AssertionError(args)

            reader = wechat_login.WeChatLoginReader(
                runner=runner, environment_reader=lambda pid: monitor_environment(config),
            )
            self.assertEqual(reader.read(), ("ready", 0, b""))

    def test_synthetic_safe_qr_matrix_is_packed_msb_first(self):
        # This fixture stands in for a QR generated from https://example.com/;
        # the test never exposes a real login code or screenshot.
        matrix = wechat_login._xpm_matrix(xpm(matrix_with_finders()))
        self.assertEqual(len(matrix), 21)
        packed = wechat_login._pack_matrix(matrix)
        self.assertEqual(len(packed), 21 * 3)
        self.assertEqual(packed[:1], b"\xfe")  # finder starts 11111110, MSB first

    def test_invalid_window_lists_fail_closed(self):
        with tempfile.TemporaryDirectory() as temporary:
            config = source_configs(temporary)

            def runner(args, **kwargs):
                if args[0] == "systemctl":
                    return subprocess.CompletedProcess(args, 0, b"42\n", b"")
                if args[:2] == ["xdotool", "search"]:
                    # A non-numeric ID is never allowed to reach xprop/xwininfo.
                    return subprocess.CompletedProcess(args, 0, b"not-a-window\n", b"")
                raise AssertionError(args)

            reader = wechat_login.WeChatLoginReader(
                runner=runner,
                environment_reader=lambda pid: monitor_environment(config),
            )
            self.assertEqual(reader.read(), ("unavailable", 0, b""))

    def test_login_matrix_uses_only_in_memory_synthetic_qr(self):
        with tempfile.TemporaryDirectory() as temporary:
            config = source_configs(temporary)
            rendered = xpm(matrix_with_finders())

            def runner(args, **kwargs):
                if args[0] == "systemctl":
                    return subprocess.CompletedProcess(args, 0, b"42\n", b"")
                if args[:2] == ["xdotool", "search"]:
                    return subprocess.CompletedProcess(args, 0, b"101\n", b"")
                if args[:2] == ["xdotool", "getwindowname"]:
                    return subprocess.CompletedProcess(args, 0, b"WeChat\n", b"")
                if args[0] == "xprop":
                    return subprocess.CompletedProcess(args, 0, b'WM_CLASS(STRING) = "wechat", "wechat"\n', b"")
                if args[0] == "xwininfo":
                    return subprocess.CompletedProcess(args, 0, b"  Width: 292\n  Height: 396\n  Map State: IsViewable\n", b"")
                if args[0] == "zbarimg":
                    self.assertEqual(kwargs["input"], b"in-memory PNG")
                    return subprocess.CompletedProcess(args, 0, b"https://example.com/\n", b"")
                if args[0] == "qrencode":
                    self.assertEqual(kwargs["input"], b"https://example.com/")
                    return subprocess.CompletedProcess(args, 0, rendered, b"")
                raise AssertionError(args)

            reader = wechat_login.WeChatLoginReader(
                runner=runner, environment_reader=lambda pid: monitor_environment(config),
                capturer=lambda window, width, height, environment: b"in-memory PNG",
            )
            state, modules, bits = reader.read()
            self.assertEqual((state, modules), ("login", 21))
            self.assertEqual(bits, wechat_login._pack_matrix(matrix_with_finders()))

    def test_verified_login_without_decoder_has_no_matrix(self):
        with tempfile.TemporaryDirectory() as temporary:
            config = source_configs(temporary)

            def runner(args, **kwargs):
                if args[0] == "systemctl":
                    return subprocess.CompletedProcess(args, 0, b"42\n", b"")
                if args[:2] == ["xdotool", "search"]:
                    return subprocess.CompletedProcess(args, 0, b"101\n", b"")
                if args[:2] == ["xdotool", "getwindowname"]:
                    return subprocess.CompletedProcess(args, 0, b"WeChat\n", b"")
                if args[0] == "xprop":
                    return subprocess.CompletedProcess(args, 0, b'WM_CLASS(STRING) = "wechat", "wechat"\n', b"")
                if args[0] == "xwininfo":
                    return subprocess.CompletedProcess(args, 0, b"  Width: 292\n  Height: 396\n  Map State: IsViewable\n", b"")
                if args[0] == "zbarimg":
                    raise FileNotFoundError("synthetic missing dependency")
                if args[0] == "tesseract":
                    raise AssertionError("generic QR failures must not trigger OCR or clicks")
                raise AssertionError(args)

            reader = wechat_login.WeChatLoginReader(
                runner=runner, environment_reader=lambda pid: monitor_environment(config, tessdata=True),
                capturer=lambda window, width, height, environment: b"in-memory PNG",
            )
            self.assertEqual(reader.read(), ("login", 0, b""))

    def test_exact_switch_account_control_clicks_once_after_pointer_guard(self):
        with tempfile.TemporaryDirectory() as temporary:
            config = source_configs(temporary)
            calls = []
            tsv = login_tsv((1, 1, 1, 9, 346, 45, 28, "Switch"),
                            (1, 1, 2, 60, 346, 60, 28, "Account"))

            def runner(args, **kwargs):
                calls.append(args)
                if args[0] == "systemctl":
                    return subprocess.CompletedProcess(args, 0, b"42\n", b"")
                if args[:2] == ["xdotool", "search"]:
                    return subprocess.CompletedProcess(args, 0, b"4194444\n", b"")
                if args[:2] == ["xdotool", "getwindowname"]:
                    return subprocess.CompletedProcess(args, 0, b"WeChat\n", b"")
                if args[:2] == ["xdotool", "getmouselocation"]:
                    return subprocess.CompletedProcess(args, 0, b"X=557\nY=611\nSCREEN=0\nWINDOW=2100681\n", b"")
                if args[0] == "xdotool" and args[1] in {"mousemove", "click"}:
                    return subprocess.CompletedProcess(args, 0, b"", b"")
                if args[0] == "xprop":
                    return subprocess.CompletedProcess(args, 0, b'WM_CLASS(STRING) = "wechat", "wechat"\n', b"")
                if args[0] == "xwininfo" and "-tree" in args:
                    return subprocess.CompletedProcess(
                        args, 0, (f"  Parent window id: {hex(2100681)} \"Openbox\"\n"
                                  f"  Root window id: 0x50d \"root\"\n").encode(), b"",
                    )
                if args[0] == "xwininfo":
                    return subprocess.CompletedProcess(args, 0, b"  Width: 292\n  Height: 396\n  Map State: IsViewable\n"
                                                     b"  Absolute upper-left X: 493\n  Absolute upper-left Y: 251\n", b"")
                if args[0] == "zbarimg":
                    return subprocess.CompletedProcess(args, 4, b"", b"")
                if args[0] == "tesseract":
                    self.assertEqual(kwargs["env"]["OMP_THREAD_LIMIT"], "1")
                    self.assertEqual(kwargs["env"]["TESSDATA_PREFIX"], "/private/tessdata")
                    return subprocess.CompletedProcess(args, 0, tsv, b"")
                raise AssertionError(args)

            reader = wechat_login.WeChatLoginReader(
                runner=runner, environment_reader=lambda pid: monitor_environment(config, tessdata=True),
                capturer=lambda window, width, height, environment: b"in-memory PNG",
            )
            self.assertEqual(reader.read(), ("login", 0, b""))
            self.assertEqual(sum(command == ["xdotool", "click", "1"] for command in calls), 1)
            self.assertNotIn(["xdotool", "windowactivate", "--sync", "4194444"], calls)
            self.assertEqual(reader.read(), ("login", 0, b""))
            self.assertEqual(sum(command == ["xdotool", "click", "1"] for command in calls), 1)

    def test_switch_account_ocr_rejects_wrong_or_ambiguous_location(self):
        wrong = login_tsv((1, 1, 1, 150, 346, 45, 28, "switch"),
                          (1, 1, 2, 200, 346, 60, 28, "account"))
        ambiguous = login_tsv((1, 1, 1, 9, 346, 45, 28, "switch"),
                              (1, 1, 2, 60, 346, 60, 28, "account"),
                              (2, 2, 1, 9, 346, 45, 28, "switch"),
                              (2, 2, 2, 60, 346, 60, 28, "account"))
        for tsv in (wrong, ambiguous):
            reader = wechat_login.WeChatLoginReader(
                runner=lambda args, **kwargs: subprocess.CompletedProcess(args, 0, tsv, b""),
            )
            self.assertIsNone(reader._switch_account_point(
                b"in-memory PNG", {"TESSDATA_PREFIX": "/private/tessdata"},
            ))

    def test_only_exact_forced_logout_notice_dismisses_its_observed_ok(self):
        with tempfile.TemporaryDirectory() as temporary:
            config = source_configs(temporary)
            calls = []
            tsv = login_tsv((1, 1, 1, 20, 60, 20, 11, "You"),
                            (1, 1, 2, 43, 60, 22, 11, "have"),
                            (1, 1, 3, 68, 60, 33, 11, "signed"),
                            (1, 1, 4, 104, 60, 18, 11, "out"),
                            (1, 1, 5, 125, 60, 12, 11, "of"),
                            (1, 1, 6, 140, 60, 35, 11, "Weixin"),
                            (2, 1, 1, 137, 116, 20, 11, "OK"))

            def runner(args, **kwargs):
                calls.append(args)
                if args[0] == "systemctl":
                    return subprocess.CompletedProcess(args, 0, b"42\n", b"")
                if args[:2] == ["xdotool", "search"]:
                    return subprocess.CompletedProcess(args, 0, b"4194444\n500\n", b"")
                if args[:2] == ["xdotool", "getwindowname"]:
                    return subprocess.CompletedProcess(args, 0, b"WeChat\n", b"")
                if args[:2] == ["xdotool", "getmouselocation"]:
                    return subprocess.CompletedProcess(args, 0, b"X=447\nY=321\nSCREEN=0\nWINDOW=2000\n", b"")
                if args[0] == "xdotool" and args[1] in {"mousemove", "click"}:
                    return subprocess.CompletedProcess(args, 0, b"", b"")
                if args[0] == "xprop":
                    return subprocess.CompletedProcess(args, 0, b'WM_CLASS(STRING) = "wechat", "wechat"\n', b"")
                if args[0] == "xwininfo" and "-tree" in args:
                    return subprocess.CompletedProcess(
                        args, 0, b"  Parent window id: 0x7d0 \"Openbox\"\n"
                                     b"  Root window id: 0x50d \"root\"\n", b"",
                    )
                if args[0] == "xwininfo":
                    size = b"294\n  Height: 173" if args[args.index("-id") + 1] == "500" else b"292\n  Height: 396"
                    origin = b"300\n  Absolute upper-left Y: 200" if args[args.index("-id") + 1] == "500" else b"493\n  Absolute upper-left Y: 251"
                    return subprocess.CompletedProcess(args, 0, b"  Width: " + size + b"\n  Map State: IsViewable\n"
                                                     b"  Absolute upper-left X: " + origin + b"\n", b"")
                if args[0] == "tesseract":
                    self.assertEqual(kwargs["input"], b"modal PNG")
                    return subprocess.CompletedProcess(args, 0, tsv, b"")
                if args[0] == "zbarimg":
                    raise AssertionError("modal handling must not enter QR recovery")
                raise AssertionError(args)

            reader = wechat_login.WeChatLoginReader(
                runner=runner, environment_reader=lambda pid: monitor_environment(config, tessdata=True),
                capturer=lambda window, width, height, environment: b"modal PNG" if window == "500" else b"login PNG",
            )
            self.assertEqual(reader.read(), ("login", 0, b""))
            self.assertIn(["xdotool", "click", "1"], calls)

    def test_other_logout_wording_does_not_match(self):
        tsv = login_tsv((1, 1, 1, 20, 60, 20, 11, "you"),
                        (1, 1, 2, 43, 60, 20, 11, "were"),
                        (1, 1, 3, 68, 60, 33, 11, "signed"),
                        (1, 1, 4, 104, 60, 18, 11, "out"),
                        (1, 1, 5, 125, 60, 12, 11, "of"),
                        (1, 1, 6, 140, 60, 35, 11, "weixin"),
                        (2, 1, 1, 137, 116, 20, 11, "OK"))
        reader = wechat_login.WeChatLoginReader(
            runner=lambda args, **kwargs: subprocess.CompletedProcess(args, 0, tsv, b""),
        )
        self.assertIsNone(reader._logout_notice_point(b"modal PNG", {"TESSDATA_PREFIX": "/private/tessdata"}))

    def test_pointer_guard_rejects_a_root_window_parent(self):
        def runner(args, **kwargs):
            if args[0] == "xwininfo" and "-tree" in args:
                return subprocess.CompletedProcess(args, 0, b"  Parent window id: 0x50d \"root\"\n"
                                                     b"  Root window id: 0x50d \"root\"\n", b"")
            if args[0] == "xwininfo":
                return subprocess.CompletedProcess(args, 0, b"  Absolute upper-left X: 300\n"
                                                     b"  Absolute upper-left Y: 200\n", b"")
            if args[:2] == ["xdotool", "getmouselocation"]:
                return subprocess.CompletedProcess(args, 0, b"X=447\nY=321\nWINDOW=1293\n", b"")
            raise AssertionError(args)

        reader = wechat_login.WeChatLoginReader(runner=runner)
        self.assertFalse(reader._pointer_is_login_or_parent("500", (147, 121), {}))


if __name__ == "__main__":
    unittest.main()
