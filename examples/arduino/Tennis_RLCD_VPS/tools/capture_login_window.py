#!/usr/bin/env python3
"""Capture one verified small WeChat X11 window as a PNG on stdout."""

import ctypes as c
import re
import struct
import subprocess
import sys
import zlib


class XImage(c.Structure):
    _fields_ = [
        ("width", c.c_int), ("height", c.c_int), ("xoffset", c.c_int), ("format", c.c_int),
        ("data", c.c_void_p), ("byte_order", c.c_int), ("bitmap_unit", c.c_int),
        ("bitmap_bit_order", c.c_int), ("bitmap_pad", c.c_int), ("depth", c.c_int),
        ("bytes_per_line", c.c_int), ("bits_per_pixel", c.c_int),
        ("red_mask", c.c_ulong), ("green_mask", c.c_ulong), ("blue_mask", c.c_ulong),
    ]


def window_size(handle, expected):
    props = subprocess.check_output(
        ["xprop", "-id", handle, "WM_CLASS"], text=True, timeout=5
    ).lower()
    if not re.search(r'"(?:wechat|weixin)"', props):
        raise ValueError("Selected window does not have the expected WeChat class")
    info = subprocess.check_output(["xwininfo", "-id", handle], text=True, timeout=5)
    width = int(re.search(r"(?m)^\s*Width: (\d+)$", info).group(1))
    height = int(re.search(r"(?m)^\s*Height: (\d+)$", info).group(1))
    if (width, height) != expected or "Map State: IsViewable" not in info:
        raise ValueError("Selected window is not the calibrated visible WeChat window")
    return width, height


def capture(window, width, height):
    x11 = c.CDLL("libX11.so.6")
    x11.XOpenDisplay.argtypes = [c.c_char_p]
    x11.XOpenDisplay.restype = c.c_void_p
    x11.XCloseDisplay.argtypes = [c.c_void_p]
    x11.XGetImage.argtypes = [
        c.c_void_p, c.c_ulong, c.c_int, c.c_int, c.c_uint, c.c_uint, c.c_ulong, c.c_int,
    ]
    x11.XGetImage.restype = c.POINTER(XImage)
    x11.XDestroyImage.argtypes = [c.POINTER(XImage)]
    display = x11.XOpenDisplay(None)
    if not display:
        raise ValueError("Cannot access the dedicated WeChat X11 session")
    image = None
    try:
        image = x11.XGetImage(display, window, 0, 0, width, height, c.c_ulong(-1).value, 2)
        if not image:
            raise ValueError("X11 capture failed")
        layout = image.contents
        if layout.bits_per_pixel not in (24, 32) or layout.byte_order not in (0, 1):
            raise ValueError("Unsupported X11 pixel layout")
        masks = (layout.red_mask, layout.green_mask, layout.blue_mask)
        if not all(masks):
            raise ValueError("Unsupported X11 color masks")
        shifts = [(mask & -mask).bit_length() - 1 for mask in masks]
        if any((mask >> shift) != 255 for mask, shift in zip(masks, shifts)):
            raise ValueError("Unsupported X11 color component widths")
        pixels = c.string_at(layout.data, layout.bytes_per_line * height)
        step = layout.bits_per_pixel // 8
        byte_order = "little" if layout.byte_order == 0 else "big"
        rows = bytearray()
        for y in range(height):
            rows.append(0)
            for x in range(width):
                offset = y * layout.bytes_per_line + x * step
                pixel = int.from_bytes(pixels[offset:offset + step], byte_order)
                red, green, blue = ((pixel & mask) >> shift for mask, shift in zip(masks, shifts))
                rows.append((77 * red + 150 * green + 29 * blue) >> 8)
        return rows
    finally:
        if image:
            x11.XDestroyImage(image)
        x11.XCloseDisplay(display)


def png_chunk(tag, data):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))


if __name__ == "__main__":
    try:
        arguments = sys.argv[1:]
        if len(arguments) == 1:
            handle, expected = arguments[0], (292, 396)
        elif len(arguments) == 2 and arguments[0] == "--logout-notice":
            handle, expected = arguments[1], (294, 173)
        else:
            raise ValueError("Expected an X11 window ID and optional logout-notice mode")
        if not re.fullmatch(r"0x[0-9a-f]+", handle):
            raise ValueError("Expected an X11 window ID")
        width, height = window_size(handle, expected)
        rows = capture(int(handle, 16), width, height)
        header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
        output = sys.stdout.buffer
        output.write(b"\x89PNG\r\n\x1a\n")
        output.write(png_chunk(b"IHDR", header))
        output.write(png_chunk(b"IDAT", zlib.compress(rows, 4)))
        output.write(png_chunk(b"IEND", b""))
    except (AttributeError, IndexError, OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"WeChat window capture failed: {error}", file=sys.stderr)
        sys.exit(1)
