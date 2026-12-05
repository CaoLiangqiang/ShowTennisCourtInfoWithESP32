#!/usr/bin/env python3
"""Configure the RLCD's own Wi-Fi and HTTPS connection once over USB."""

import argparse
import getpass
import os
from pathlib import Path
import re
import select
import sys
import termios
import time
import tty
from urllib.parse import urlsplit


def push_config(port, payload):
    fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    saved = None
    try:
        saved = termios.tcgetattr(fd)
        tty.setraw(fd)
        config = termios.tcgetattr(fd)
        config[4] = config[5] = termios.B115200
        config[2] |= termios.CLOCAL | termios.CREAD
        termios.tcsetattr(fd, termios.TCSANOW, config)
        termios.tcflush(fd, termios.TCIFLUSH)

        frame = memoryview(f"TENNIS_CONFIG {len(payload)}\n".encode() + payload)
        deadline = time.monotonic() + 8
        while frame:
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([], [fd], [], left)[1]:
                raise TimeoutError("USB configuration send timed out")
            try:
                written = os.write(fd, frame[:64])
            except BlockingIOError:
                continue
            if not written:
                raise OSError("USB port stopped accepting bytes")
            frame = frame[written:]
            if frame:
                time.sleep(0.01)

        buffer = bytearray()
        while (left := deadline - time.monotonic()) > 0:
            if not select.select([fd], [], [], left)[0]:
                break
            try:
                chunk = os.read(fd, 512)
            except BlockingIOError:
                continue
            if not chunk:
                break
            buffer.extend(chunk)
            while b"\n" in buffer:
                line, _, buffer = buffer.partition(b"\n")
                line = line.rstrip(b"\r")
                if line == b"TENNIS_ACK CONFIG":
                    return
                if re.fullmatch(rb"TENNIS_ERROR [A-Z_]{1,32}", line):
                    raise ValueError(f"开发板拒绝配网（{line.split()[-1].decode('ascii')}）")
            if len(buffer) > 2048:
                buffer.clear()
        raise TimeoutError("No configuration acknowledgement from the board")
    finally:
        if saved is not None:
            termios.tcsetattr(fd, termios.TCSANOW, saved)
        os.close(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port")
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--token-file", type=Path, required=True)
    parser.add_argument("--ca-file", type=Path, required=True)
    args = parser.parse_args()

    try:
        url = urlsplit(args.endpoint)
        if url.scheme != "https" or not url.hostname or url.username or url.fragment:
            raise ValueError("Expected a verified HTTPS endpoint")
        token = args.token_file.read_text().strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", token):
            raise ValueError("Invalid device token")
        ca = args.ca_file.read_text().strip()
        if not ca.startswith("-----BEGIN CERTIFICATE-----\n") or not ca.endswith("-----END CERTIFICATE-----"):
            raise ValueError("Invalid CA certificate")
        ssid = input("2.4 GHz Wi-Fi 名称 (SSID): ")
        password = getpass.getpass("Wi-Fi 密码（输入不回显）: ")
        if not 1 <= len(ssid.encode()) <= 32 or not 8 <= len(password) <= 63:
            raise ValueError("请检查 Wi-Fi 名称和 WPA 密码长度")
        if not password.isascii() or any(not char.isprintable() for char in password):
            raise ValueError("WPA 密码须为可打印的 ASCII 字符")
        if any(c in "\r\n\0" for c in ssid + password + args.endpoint):
            raise ValueError("Configuration contains an unsupported control character")

        payload = "\n".join((ssid, password, args.endpoint, token, ca)).encode()
        if len(payload) > 3000:
            raise ValueError("Configuration exceeds the board's frame limit")
        push_config(args.port, payload)
    except (EOFError, OSError, ValueError) as error:
        print(f"配网未完成：{error}", file=sys.stderr)
        return 1
    print("配网信息已存到开发板。此程序可以退出，开发板会自行访问 VPS。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
