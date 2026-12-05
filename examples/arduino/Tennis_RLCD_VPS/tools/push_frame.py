#!/usr/bin/env python3
"""Send a bounded display frame to the RLCD terminal without logging its contents."""

import argparse
import os
import re
import select
import sys
import termios
import time
import tty


STATUS = {b"QUIET", b"WAIT_LOGIN", b"RECOVERED", b"NO_DATA"}


def read_frame(source):
    header = source.readline(96)
    if not header.endswith(b"\n"):
        raise ValueError("Missing display frame header")

    fields = header[:-1].split(b" ")
    length = 0
    if fields[0] == b"TENNIS_QR" and len(fields) == 3:
        if not all(re.fullmatch(rb"[0-9]{1,5}", field) for field in fields[1:]):
            raise ValueError("Invalid QR dimensions or lease")
        modules, ttl_ms = (int(field) for field in fields[1:])
        if not 21 <= modules <= 69 or (modules - 21) % 4 or not 1000 <= ttl_ms <= 60000:
            raise ValueError("Unsupported QR dimensions or lease")
        kind = b"QR"
        length = modules * ((modules + 7) // 8)
    elif fields[0] == b"TENNIS_DATA" and len(fields) == 2:
        if not re.fullmatch(rb"[0-9]{1,3}", fields[1]):
            raise ValueError("Invalid availability frame size")
        kind = b"DATA"
        length = int(fields[1])
        if not 1 <= length <= 900:
            raise ValueError("Invalid availability frame size")
    elif len(fields) == 2 and fields[0] == b"TENNIS_STATUS" and fields[1] in STATUS:
        kind = b"STATUS"
    elif fields == [b"TENNIS_CLEAR"]:
        kind = b"CLEAR"
    else:
        raise ValueError("Unrecognized display frame")

    payload = source.read(length + 1)
    if len(payload) != length:
        raise ValueError("Display frame length does not match its header")
    if kind == b"DATA":
        try:
            lines = payload.decode("utf-8").split("\n")
        except UnicodeDecodeError:
            raise ValueError("Availability frame is not UTF-8") from None
        if len(lines) != 6 or any(not line or any(ord(c) < 32 for c in line) for line in lines):
            raise ValueError("Availability frame must contain six nonempty text lines")
    return kind, header + payload


def send(port, kind, frame):
    fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    original = None
    try:
        original = termios.tcgetattr(fd)
        tty.setraw(fd)
        config = termios.tcgetattr(fd)
        config[4] = config[5] = termios.B115200
        config[2] |= termios.CLOCAL | termios.CREAD
        termios.tcsetattr(fd, termios.TCSANOW, config)
        termios.tcflush(fd, termios.TCIFLUSH)

        deadline = time.monotonic() + 6
        pending = memoryview(frame)
        while pending:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([], [fd], [], remaining)[1]:
                raise TimeoutError("USB send timed out")
            try:
                count = os.write(fd, pending)
            except BlockingIOError:
                continue
            if not count:
                raise OSError("USB port stopped accepting bytes")
            pending = pending[count:]

        pending_line = bytearray()
        expected = b"TENNIS_ACK " + kind
        while (remaining := deadline - time.monotonic()) > 0:
            if not select.select([fd], [], [], remaining)[0]:
                break
            try:
                data = os.read(fd, 512)
            except BlockingIOError:
                continue
            if not data:
                raise OSError("USB port closed before display confirmation")
            pending_line.extend(data)
            while b"\n" in pending_line:
                raw, _, rest = pending_line.partition(b"\n")
                pending_line = bytearray(rest)
                line = raw.rstrip(b"\r")
                if line == expected:
                    return
                if line.startswith(b"TENNIS_ERROR"):
                    raise ValueError("The display rejected the frame")
            if len(pending_line) > 2048:
                pending_line.clear()
        raise TimeoutError("The display did not acknowledge the frame")
    finally:
        if original is not None:
            termios.tcsetattr(fd, termios.TCSANOW, original)
        os.close(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", help="Mac device path for the ESP32 USB serial port")
    args = parser.parse_args()
    try:
        kind, frame = read_frame(sys.stdin.buffer)
        send(args.port, kind, frame)
    except (OSError, ValueError) as error:
        print(f"Display transfer failed: {error}", file=sys.stderr)
        return 1
    print(f"Display acknowledged {kind.decode('ascii')}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
