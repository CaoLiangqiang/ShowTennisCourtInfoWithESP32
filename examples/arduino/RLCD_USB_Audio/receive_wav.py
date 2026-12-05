#!/usr/bin/env python3
"""Receive one RLCD USB audio recording and save it as a PCM WAV file.

The board protocol is intentionally small and line-oriented:

    R
    ... RLCD_RECORDING\n
    RLCD_PCM 16000 2 16 192000\n
    <192000 bytes of signed little-endian PCM>

The serial device is opened in raw mode.  The input queue is flushed before
the request is sent so that a previous board prompt cannot be mistaken for a
response to this request.
"""

from __future__ import annotations

import argparse
import os
import select
import subprocess
import sys
import termios
import tempfile
import time
import wave
from pathlib import Path


BAUD = termios.B115200
READ_TIMEOUT_SECONDS = 30.0
EXPECTED_SAMPLE_RATE = 16000
EXPECTED_CHANNELS = 2
EXPECTED_SAMPLE_WIDTH = 2
EXPECTED_PCM_BYTES = 192000
MAX_LINE_BYTES = 4096


class ReceiverError(RuntimeError):
    """A protocol or transport error that can be shown without a traceback."""


class SerialReader:
    """Read complete lines and exact byte counts from a non-blocking fd."""

    def __init__(self, fd: int):
        self.fd = fd
        self.buffer = bytearray()

    def _fill(self, deadline: float) -> None:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ReceiverError("timed out waiting for serial data")
            readable, _, _ = select.select([self.fd], [], [], remaining)
            if not readable:
                raise ReceiverError("timed out waiting for serial data")
            try:
                data = os.read(self.fd, 4096)
            except BlockingIOError:
                continue
            if not data:
                raise ReceiverError("serial device closed before the recording completed")
            self.buffer.extend(data)
            return

    def read_line(self, deadline: float) -> str:
        while True:
            newline = self.buffer.find(b"\n")
            if newline >= 0:
                raw = bytes(self.buffer[:newline])
                del self.buffer[: newline + 1]
                return raw.decode("ascii", errors="replace").rstrip("\r").strip()
            if len(self.buffer) > MAX_LINE_BYTES:
                raise ReceiverError("protocol line is too long")
            self._fill(deadline)

    def read_exact(self, count: int, deadline: float) -> bytes:
        while len(self.buffer) < count:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ReceiverError(
                    f"timed out while receiving PCM ({len(self.buffer)}/{count} bytes)"
                )
            self._fill(deadline)
        data = bytes(self.buffer[:count])
        del self.buffer[:count]
        return data


def configure_serial(fd: int) -> None:
    """Configure 8-N-1 raw serial I/O and discard stale input."""

    attrs = termios.tcgetattr(fd)
    attrs[0] &= ~(
        termios.IGNBRK
        | termios.BRKINT
        | termios.PARMRK
        | termios.ISTRIP
        | termios.INLCR
        | termios.IGNCR
        | termios.ICRNL
        | termios.IXON
    )
    attrs[1] &= ~termios.OPOST
    attrs[2] &= ~(termios.CSIZE | termios.PARENB)
    attrs[2] |= termios.CS8
    attrs[2] &= ~termios.CSTOPB
    attrs[3] &= ~(termios.ECHO | termios.ECHONL | termios.ICANON | termios.ISIG | termios.IEXTEN)
    attrs[4] = BAUD
    attrs[5] = BAUD
    attrs[6][termios.VMIN] = 0
    attrs[6][termios.VTIME] = 0
    termios.tcsetattr(fd, termios.TCSANOW, attrs)
    termios.tcflush(fd, termios.TCIFLUSH)


def send_request(fd: int) -> None:
    """Send the one-byte recording request after the port is ready."""

    request = b"R"
    offset = 0
    deadline = time.monotonic() + READ_TIMEOUT_SECONDS
    while offset < len(request):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ReceiverError("timed out sending recording request")
        _, writable, _ = select.select([], [fd], [], remaining)
        if not writable:
            raise ReceiverError("timed out sending recording request")
        try:
            offset += os.write(fd, request[offset:])
        except BlockingIOError:
            continue


def error_from_line(line: str) -> str | None:
    """Return a board error if *line* contains an RLCD_ERROR response."""

    marker = line.find("RLCD_ERROR")
    if marker < 0 or (marker and not line[marker - 1].isspace()):
        return None
    reason = line[marker + len("RLCD_ERROR") :].strip(" :\t")
    return reason or "board reported an unspecified error"


def recording_started(reader: SerialReader, deadline: float) -> None:
    """Consume board output until the recording marker is observed."""

    while True:
        line = reader.read_line(deadline)
        error = error_from_line(line)
        if error:
            raise ReceiverError(f"board error: {error}")
        if "RLCD_RECORDING" in line:
            return


def read_pcm(reader: SerialReader, deadline: float) -> tuple[int, int, int, bytes]:
    """Read and validate the PCM header and its exact payload."""

    while True:
        line = reader.read_line(deadline)
        error = error_from_line(line)
        if error:
            raise ReceiverError(f"board error: {error}")
        fields = line.split()
        if not fields or fields[0] != "RLCD_PCM":
            # Board prompts/debug output may occur between the marker and header.
            continue
        if len(fields) != 5:
            raise ReceiverError(f"invalid RLCD_PCM header: {line!r}")
        try:
            sample_rate, channels, bits, byte_count = (int(value) for value in fields[1:])
        except ValueError as exc:
            raise ReceiverError(f"invalid RLCD_PCM header: {line!r}") from exc
        break

    if sample_rate != EXPECTED_SAMPLE_RATE or channels != EXPECTED_CHANNELS or bits != 16:
        raise ReceiverError(
            "unsupported PCM format: "
            f"{sample_rate} Hz, {channels} channel(s), {bits} bits"
        )
    if byte_count != EXPECTED_PCM_BYTES:
        raise ReceiverError(
            f"unexpected PCM byte count: {byte_count} (expected {EXPECTED_PCM_BYTES})"
        )
    if byte_count % (channels * EXPECTED_SAMPLE_WIDTH):
        raise ReceiverError("PCM byte count is not aligned to a stereo sample frame")

    payload = reader.read_exact(byte_count, deadline)
    return sample_rate, channels, EXPECTED_SAMPLE_WIDTH, payload


def write_wav(path: Path, sample_rate: int, channels: int, sample_width: int, payload: bytes) -> None:
    with wave.open(str(path), "wb") as output:
        output.setnchannels(channels)
        output.setsampwidth(sample_width)
        output.setframerate(sample_rate)
        output.writeframes(payload)


def write_wav_atomic(
    path: Path, sample_rate: int, channels: int, sample_width: int, payload: bytes
) -> None:
    """Write a complete WAV and publish it without replacing an existing path."""

    path.parent.mkdir(parents=False, exist_ok=True)
    temp_fd, temp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    os.close(temp_fd)
    temp_path = Path(temp_name)
    try:
        write_wav(temp_path, sample_rate, channels, sample_width, payload)
        # link(2) is atomic and fails if the requested output appeared meanwhile.
        os.link(temp_path, path)
    except FileExistsError as exc:
        raise ReceiverError(f"refusing to overwrite existing output: {path}") from exc
    finally:
        try:
            temp_path.unlink()
        except FileNotFoundError:
            pass


def start_reference(path: Path) -> subprocess.Popen[bytes]:
    """Start the reference playback once the board enters recording mode."""

    try:
        return subprocess.Popen(["/usr/bin/afplay", str(path)])
    except OSError as exc:
        raise ReceiverError(f"could not start /usr/bin/afplay: {exc}") from exc


def receive(port: str, output: Path, reference: Path | None = None) -> None:
    if output.exists():
        raise ReceiverError(f"refusing to overwrite existing output: {output}")
    print(f"Opening {port}", file=sys.stderr)
    fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    playback: subprocess.Popen[bytes] | None = None
    try:
        configure_serial(fd)
        print("Serial configured; stale input cleared", file=sys.stderr)
        send_request(fd)
        print("Sent recording request (R)", file=sys.stderr)

        reader = SerialReader(fd)
        protocol_deadline = time.monotonic() + READ_TIMEOUT_SECONDS
        recording_started(reader, protocol_deadline)
        print("Board is recording", file=sys.stderr)
        if reference is not None:
            playback = start_reference(reference)
            print(f"Playing reference with /usr/bin/afplay: {reference}", file=sys.stderr)

        sample_rate, channels, sample_width, payload = read_pcm(reader, protocol_deadline)
        print(f"Receiving {len(payload)} PCM bytes", file=sys.stderr)
        write_wav_atomic(output, sample_rate, channels, sample_width, payload)
        print(f"Wrote PCM WAV: {output}", file=sys.stderr)
    finally:
        os.close(fd)
        if playback is not None:
            return_code = playback.wait()
            if return_code:
                print(f"warning: afplay exited with status {return_code}", file=sys.stderr)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Receive one RLCD USB audio recording as a stereo PCM WAV file."
    )
    parser.add_argument("port", help="serial device, e.g. /dev/cu.usbmodem1101")
    parser.add_argument("output", type=Path, help="output WAV path")
    parser.add_argument(
        "--reference",
        type=Path,
        help="audio file to play with /usr/bin/afplay after RLCD_RECORDING",
    )
    args = parser.parse_args(argv)
    if args.reference is not None and not args.reference.is_file():
        parser.error(f"reference file does not exist: {args.reference}")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        receive(args.port, args.output, args.reference)
    except (OSError, ReceiverError, wave.Error) as exc:
        print(f"receiver error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
