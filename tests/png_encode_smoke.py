# SPDX-License-Identifier: MIT OR Apache-2.0
"""Check PNG encode chunks, samples, CLI errors and exclusive publication."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path
from random import Random
import struct
import subprocess
from tempfile import TemporaryDirectory
import zlib

from png_smoke import ADAM7, SIGNATURE, portable_map

COLORS = (0, 4, 2, 6)
FORMATS = {8: ("gray", "ya8", "rgb24", "rgba"),
           16: ("gray16be", "ya16be", "rgb48be", "rgba64be")}


def paeth(left, above, corner):
    estimate = left + above - corner
    return min((left, above, corner), key=lambda sample: abs(estimate - sample))


def check_png(data, expected, width, height, channels, depth, interlaced, stored):
    assert data.startswith(SIGNATURE)
    cursor = len(SIGNATURE)
    idat = bytearray()
    chunks = 0
    while cursor < len(data):
        size, kind = struct.unpack_from(">I4s", data, cursor)
        end = cursor + 8 + size
        payload = data[cursor + 8:end]
        assert zlib.crc32(kind + payload) == struct.unpack_from(">I", data, end)[0]
        if cursor == len(SIGNATURE):
            assert kind == b"IHDR"
            assert struct.unpack(">IIBBBBB", payload) == (
                width, height, depth, COLORS[channels - 1], 0, 0, int(interlaced))
        elif kind == b"IDAT":
            chunks += 1
            idat.extend(payload)
        else:
            assert kind == b"IEND" and not payload and end + 4 == len(data) and chunks > 0
            break
        cursor = end + 4
    else:
        raise AssertionError("missing IEND")
    decoder = zlib.decompressobj()
    filtered = decoder.decompress(idat) + decoder.flush()
    assert decoder.eof and not decoder.unused_data
    pixel_size = channels * (depth // 8)
    output = bytearray(len(expected))
    position = 0
    for x0, y0, dx, dy in ADAM7 if interlaced else ((0, 0, 1, 1),):
        if x0 >= width or y0 >= height:
            continue
        columns = range(x0, width, dx)
        stride = len(columns) * pixel_size
        above = bytearray(stride)
        for y in range(y0, height, dy):
            kind = filtered[position]
            assert 0 <= kind <= 4 and (not stored or kind == 0)
            row = bytearray(filtered[position + 1:position + 1 + stride])
            assert len(row) == stride
            position += 1 + stride
            for i in range(stride):
                left = row[i - pixel_size] if i >= pixel_size else 0
                corner = above[i - pixel_size] if i >= pixel_size else 0
                if kind == 1:
                    predictor = left
                elif kind == 2:
                    predictor = above[i]
                elif kind == 3:
                    predictor = (left + above[i]) // 2
                elif kind == 4:
                    predictor = paeth(left, above[i], corner)
                else:
                    predictor = 0
                row[i] = (row[i] + predictor) & 255
            for column, x in enumerate(columns):
                start = (y * width + x) * pixel_size
                source = column * pixel_size
                output[start:start + pixel_size] = row[source:source + pixel_size]
            above = row
    assert position == len(filtered) and output == expected
    return chunks


def verify(exe, scratch, exclusive, ffmpeg, pillow):
    source = scratch / "ảnh gốc.pnm"
    target = scratch / "ảnh xuất.png"

    def encode(*flags, output=target):
        return subprocess.run([exe, "png-encode", source, output, *flags], capture_output=True)

    def fixture(width, height, channels, depth, pixels, flags, custom=None):
        target.unlink(missing_ok=True)
        source.write_bytes(custom if custom is not None else portable_map(width, height, channels, depth, pixels))
        result = encode(*flags)
        assert result.returncode == 0 and not result.stdout and not result.stderr, result
        data = target.read_bytes()
        count = check_png(data, pixels, width, height, channels, depth, "--adam7" in flags, "--stored" in flags)
        if ffmpeg:
            prediction = subprocess.run([ffmpeg, "-v", "error", "-i", target, "-frames:v", "1",
                                         "-pix_fmt", FORMATS[depth][channels - 1], "-f", "rawvideo", "-"],
                                        capture_output=True, check=True).stdout
            assert prediction == pixels, (width, height, channels, depth, flags)
        if pillow and depth == 8:
            from PIL import Image
            with Image.open(target) as decoded:
                assert decoded.size == (width, height)
                assert decoded.tobytes() == pixels, (width, height, channels, flags)
        return count

    tested = 0
    for channels, depth, stored, interlaced in product(range(1, 5), (8, 16), (False, True), (False, True)):
        pixel_size = depth // 8
        samples = ((i * 3919 + 32) % (1 << depth) for i in range(19 * 13 * channels))
        pixels = b"".join(v.to_bytes(pixel_size, "big") for v in samples)
        flags = (("--stored",) if stored else ()) + (("--adam7",) if interlaced else ())
        fixture(19, 13, channels, depth, pixels, flags)
        tested += 1

    fixture(1, 1, 1, 16, b"\x0a\x20", ("--adam7", "--stored"),
            b"P5\r\n# comment\r\n1 1\r\n65535\r\n\x0a\x20")
    large = Random(121).randbytes(163 * 121 * 4)
    for flags in ((), ("--stored",)):
        assert fixture(163, 121, 4, 8, large, flags) >= 2

    good = portable_map(1, 1, 1, 8, b"\x23")
    target.write_bytes(b"prior output")
    source.write_bytes(good)
    assert encode().returncode == 1 and target.read_bytes() == b"prior output"
    assert encode(output=source).returncode == 1 and source.read_bytes() == good
    target.unlink()
    malformed = (good[:-1], good + b"\x00", good.replace(b"255", b"100"),
                 b"P5\n65535 65535\n65535\n", b"P7\nWIDTH 1\nWIDTH 1\n",
                 portable_map(1, 1, 4, 8, bytes(4)).replace(b"RGB_ALPHA", b"GRAYSCALE_ALPHA"))
    for raw in malformed:
        source.write_bytes(raw)
        failed = encode()
        assert failed.returncode == 1 and failed.stderr and not target.exists(), failed
    source.write_bytes(good)
    for flags in (("--unknown",), ("--adam7", "--adam7"), ("--stored", "--stored")):
        failed = encode(*flags)
        assert failed.returncode == 1 and failed.stderr and not target.exists(), failed
    if exclusive:
        with ThreadPoolExecutor(max_workers=2) as workers:
            trials = list(workers.map(lambda _: encode(), range(2)))
        assert sorted(result.returncode for result in trials) == [0, 1], trials
        check_png(target.read_bytes(), b"\x23", 1, 1, 1, 8, False, False)
        assert set(scratch.iterdir()) == {source, target}
    print(f"PASS {tested + 3} PNG encodes, exact pixels, bounded input and destination checks")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--exclusive", action="store_true")
    parser.add_argument("--ffmpeg", type=Path)
    parser.add_argument("--pillow", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="dmiv png ") as directory:
        verify(args.executable.resolve(), Path(directory), args.exclusive, args.ffmpeg, args.pillow)
