# SPDX-License-Identifier: MIT OR Apache-2.0
"""Check PNG headers, native raster export and failure handling."""

import argparse
import json
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory
import zlib


SIGNATURE = b"\x89PNG\r\n\x1a\n"
CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
ADAM7 = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4),
         (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))


def chunk(kind, data=b""):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def ihdr(width, height, color, depth, interlaced=0):
    return SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, depth, color, 0, 0, interlaced))


def stream(header, filters, prefix=b"", split=False, trailer=b""):
    compressed = zlib.compress(filters)
    if split:
        size = len(compressed) // 2
        image_data = chunk(b"IDAT", compressed[:size]) + chunk(b"IDAT", compressed[size:])
    else:
        image_data = chunk(b"IDAT", compressed)
    return header + prefix + image_data + trailer + chunk(b"IEND")


def portable_map(width, height, channels, depth, pixels):
    maxval = (1 << depth) - 1
    if channels in (2, 4):
        kind = "GRAYSCALE_ALPHA" if channels == 2 else "RGB_ALPHA"
        header = (
            f"P7\nWIDTH {width}\nHEIGHT {height}\nDEPTH {channels}\nMAXVAL {maxval}\n"
            f"TUPLTYPE {kind}\nENDHDR\n"
        )
    else:
        magic = "P5" if channels == 1 else "P6"
        header = f"{magic}\n{width} {height}\n{maxval}\n"
    return header.encode("ascii") + pixels


def scanlines(pixels, width, height, stride, interlace=False):
    for start_x, start_y, step_x, step_y in ADAM7 if interlace else ((0, 0, 1, 1),):
        for y in range(start_y, height, step_y):
            if start_x < width:
                yield b"\x00" + b"".join(
                    pixels[(y * width + x) * stride:(y * width + x + 1) * stride]
                    for x in range(start_x, width, step_x)
                )


def fixtures():
    yield (
        5, 1, 0, 1, stream(ihdr(5, 1, 0, 1), b"\0\x68"),
        portable_map(5, 1, 1, 8, bytes((0, 255, 255, 0, 255))),
    )
    palette = chunk(b"PLTE", bytes((1, 2, 3, 40, 50, 60, 70, 80, 90)))
    indexed = stream(ihdr(3, 1, 3, 2), b"\0\x18", prefix=palette + chunk(b"tRNS", b"\x00\x80"))
    yield 3, 1, 3, 2, indexed, portable_map(3, 1, 4, 8, bytes((1, 2, 3, 0, 40, 50, 60, 128, 70, 80, 90, 255)))

    rgb = bytes((7, 8, 9, 9, 8, 7))
    transparent = chunk(b"tRNS", struct.pack(">HHH", 7, 8, 9))
    yield (
        2, 1, 2, 8, stream(ihdr(2, 1, 2, 8), b"\0" + rgb, prefix=transparent, split=True),
        portable_map(2, 1, 4, 8, bytes((7, 8, 9, 0, 9, 8, 7, 255))),
    )
    for color in (0, 2, 4, 6):
        width, height, depth = 9, 11, 16
        channels = CHANNELS[color]
        stride = channels * 2
        pixels = b"".join(struct.pack(">H", (notch * 2317 + 21) & 65535)
                          for notch in range(width * height * channels))
        adam7 = color % 4 == 2
        filters = b"".join(scanlines(pixels, width, height, stride, adam7))
        yield (
            width, height, color, depth, stream(ihdr(width, height, color, depth, adam7), filters, split=True),
            portable_map(width, height, channels, depth, pixels),
        )
    width, height = 721, 513
    row = bytes((32, 147, 228, 64)) * width
    encoded = stream(ihdr(width, height, 6, 8), (b"\0" + row) * height)
    yield width, height, 6, 8, encoded, portable_map(width, height, 4, 8, row * height)

    # A PNG decoder displays the IDAT default image of an APNG datastream.
    first = bytes((9, 8, 7, 6))
    second = bytes((255, 134, 12, 192))
    control = struct.pack(">IIIIII", 0, 1, 1, 0, 0, (1 << 16) | 100) + b"\0\0"
    prefix = chunk(b"acTL", struct.pack(">II", 2, 0)) + chunk(b"fcTL", control)
    trailer = chunk(b"fcTL", b"\0\0\0\x01" + control[4:])
    trailer += chunk(b"fdAT", b"\0\0\0\x02" + zlib.compress(b"\0" + second))
    yield (
        1, 1, 6, 8, stream(ihdr(1, 1, 6, 8), b"\0" + first, prefix, trailer=trailer),
        portable_map(1, 1, 4, 8, first),
    )


def check(executable):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        source = root / "ảnh nguồn.png"
        result = root / "ảnh kết quả.pam"

        def call(*args):
            return subprocess.run([executable, *args], cwd=root, check=False, capture_output=True)

        for width, height, color, depth, encoded, expected in fixtures():
            source.write_bytes(encoded)
            probe = call("probe", source.name)
            assert probe.returncode == 0 and not probe.stderr, probe
            assert json.loads(probe.stdout) == {
                "container": "png", "size_bytes": len(encoded), "tracks": [],
                "image": {"width": width, "height": height, "components": CHANNELS[color], "sample_depth": depth},
            }, probe
            decode = call("image-decode", source.name, result.name)
            assert decode.returncode == 0 and not decode.stdout and not decode.stderr, decode
            assert result.read_bytes() == expected
            existing = call("image-decode", source, result)
            assert existing.returncode == 1 and b"output path already exists" in existing.stderr, existing
            assert result.read_bytes() == expected
            result.unlink()
            assert source.read_bytes() == encoded

        header = ihdr(1, 1, 0, 8)
        source.write_bytes(header)
        assert call("probe", source).returncode == 0
        for invalid, probe_ok, error in (
            (header[:-1], False, b"invalid PNG header"),
            (header[:-1] + bytes((header[-1] ^ 1,)), False, b"invalid PNG header"),
            (ihdr(1, 1, 3, 16), False, b"invalid PNG header"),
            (ihdr(0, 1, 0, 8), False, b"invalid PNG header"),
            (ihdr(5000, 5000, 6, 16), True, b"pixel budget"),
            (header, True, b"invalid PNG raster"),
            (stream(header, b"\0\x20")[:-1], True, b"invalid PNG raster"),
            (header + chunk(b"IDAT", zlib.compress(b"\0\x20")[:-1] + b"\x00") + chunk(b"IEND"),
             True, b"invalid PNG raster"),
        ):
            source.write_bytes(invalid)
            assert call("probe", source).returncode == (0 if probe_ok else 1)
            failed = call("image-decode", source, result)
            assert failed.returncode == 1 and not failed.stdout and error in failed.stderr, failed
            assert not result.exists()
    print("PNG header and PGM, PPM and PAM export checks passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    check(parser.parse_args().executable.resolve())
