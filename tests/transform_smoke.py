# SPDX-License-Identifier: MIT OR Apache-2.0
"""Check native crop and exact area resize across inputs and sample depths."""

import argparse
from array import array
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path
import subprocess
from sys import byteorder
from tempfile import TemporaryDirectory

import gif_smoke
import jpeg_smoke
from png_smoke import ihdr, portable_map, scanlines, stream
import tiff_smoke


PIXEL_FORMATS = {8: ("gray", "ya8", "rgb24", "rgba"),
                 16: ("gray16be", "ya16be", "rgb48be", "rgba64be")}


def pack(values, step):
    return b"".join(value.to_bytes(step, "big") for value in values)


def crop(raster, width, pixel_bytes, x, y, w, h):
    start = y * width + x
    return b"".join(raster[(start + row * width) * pixel_bytes:
                           (start + row * width + w) * pixel_bytes] for row in range(h))


def area(raster, width, height, depth, channels, dw, dh):
    step = depth // 8
    spots = [int.from_bytes(raster[i:i + step], "big") for i in range(0, len(raster), step)]
    alpha = channels in (2, 4)
    colors = channels - alpha
    converted = []
    for dy, dx in product(range(dh), range(dw)):
        coverage = 0
        result = [0] * colors
        for y, x in product(range(height), range(width)):
            wy = max(0, min((dy + 1) * height, (y + 1) * dh) - max(dy * height, y * dh))
            wx = max(0, min((dx + 1) * width, (x + 1) * dw) - max(dx * width, x * dw))
            at = (y * width + x) * channels
            weight = wx * wy * (spots[at + colors] if alpha else 1)
            coverage += weight
            for color in range(colors):
                result[color] += spots[at + color] * weight
        converted.extend((n + coverage // 2) // coverage if coverage else 0 for n in result)
        if alpha:
            converted.append((coverage + width * height // 2) // (width * height))
    return pack(converted, step)


def half_gray(raster, width, height, depth):
    samples = raster
    if depth == 16:
        samples = array("H")
        samples.frombytes(raster)
        if byteorder == "little":
            samples.byteswap()
    means = ((samples[top+x] + samples[top+x+1] + samples[top+width+x] + samples[top+width+x+1] + 2) // 4
             for top in range(0, width * height, 2 * width) for x in range(0, width, 2))
    if depth == 8:
        return bytes(means)
    output = array("H", means)
    if byteorder == "little":
        output.byteswap()
    return output.tobytes()


def check_gray_half(source, output, run, exclusive):
    cases = [(width, 6, 8) for width in (2, 4, 6, 8, 10, 12, 14, 18)]
    cases.extend(((10, 6, 16), (1022, 1032, 8), (65534, 10, 16)))
    for width, height, depth in cases:
        pixels = bytes(((i * 53) ^ (i >> 4) ^ (i >> 12)) & 255
                       for i in range(width * height * (depth // 8)))
        encoded = portable_map(width, height, 1, depth, pixels)
        if width == 2:
            encoded = b"P5\n#" + b"x" * 5000 + b"\n2 6\n255\r\n" + pixels
        elif width == 10:
            maximum = (1 << depth) - 1
            encoded = (f"P7\r\nWIDTH {width}\r\nHEIGHT {height}\r\nDEPTH 1\r\n"
                       f"MAXVAL {maximum}\r\nTUPLTYPE GRAYSCALE\r\nENDHDR\r\n").encode() + pixels
        source.write_bytes(encoded)
        expected = portable_map(width // 2, height // 2, 1, depth, half_gray(pixels, width, height, depth))
        result = run("image-resize", width // 2, height // 2)
        assert result.returncode == 0 and not result.stderr and not result.stdout, result
        assert output.read_bytes() == expected, (width, height, depth)
        assert source.read_bytes() == encoded
        output.unlink()

    source.write_bytes(b"P5\r\n2 2\r\n255\r\n\x00\x00\xff\xff")
    original = source.read_bytes()
    expected = portable_map(1, 1, 1, 8, b"\x80")
    assert run("image-resize", 1, 1, output=source).returncode == 1
    assert source.read_bytes() == original
    if exclusive:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: run("image-resize", 1, 1), range(2)))
        assert sorted(result.returncode for result in results) == [0, 1], results
        assert output.read_bytes() == expected
        assert set(output.parent.iterdir()) == {source, output}
        output.unlink()
    single_separator = b"P5\n2 2\n255\n\x00\x00\xff\xff"
    for malformed in (single_separator[:-1], single_separator + b"\x00"):
        source.write_bytes(malformed)
        failed = run("image-resize", 1, 1)
        assert failed.returncode == 1 and failed.stderr and not output.exists(), failed
    return len(cases)


def check(exe, folder, exclusive, ffmpeg, pillow):
    source = folder / "ảnh nguồn"
    out = folder / "ảnh xuất.pnm"

    def run(which, *args, output=out):
        return subprocess.run([exe, which, source, *map(str, args), output], capture_output=True)

    def verify(encoded, pixels, width, height, depth, channels, decoded_ffmpeg=False):
        source.write_bytes(encoded)
        x, y = min(1, width - 1), min(1, height - 1)
        w, h = width - x, height - y
        expected = crop(pixels, width, channels * depth // 8, x, y, w, h)
        result = run("image-crop", x, y, w, h)
        assert result.returncode == 0 and not result.stderr and not result.stdout, result
        assert out.read_bytes() == portable_map(w, h, channels, depth, expected)
        out.unlink()
        dw, dh = max(1, width // 2), max(1, height - 2)
        result = run("image-resize", dw, dh)
        assert result.returncode == 0 and not result.stderr and not result.stdout, result
        assert out.read_bytes() == portable_map(dw, dh, channels, depth,
                                                area(pixels, width, height, depth, channels, dw, dh))
        out.unlink()
        if ffmpeg and decoded_ffmpeg:
            fmt = PIXEL_FORMATS[depth][channels - 1]
            command = [ffmpeg, "-v", "error", "-i", source, "-vf", f"crop={w}:{h}:{x}:{y}:exact=1",
                       "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", fmt, "-"]
            comparison = subprocess.run(command, check=True, capture_output=True).stdout
            assert comparison == expected, (depth, channels)
        if pillow and depth == 8 and decoded_ffmpeg:
            from PIL import Image
            with Image.open(source) as image:
                assert image.crop((x, y, x + w, y + h)).tobytes() == expected

    tested = check_gray_half(source, out, run, exclusive)
    for depth, channels in product((8, 16), range(1, 5)):
        width, height = 7, 5
        vals = ((i * 727 + 5461 + (i // 11) * 3) % (1 << depth) for i in range(width * height * channels))
        pixels = pack(vals, depth // 8)
        verify(portable_map(width, height, channels, depth, pixels), pixels, width, height, depth, channels)
        color = (0, 4, 2, 6)[channels - 1]
        filters = b"".join(scanlines(pixels, width, height, channels * depth // 8, True))
        encoded = stream(ihdr(width, height, color, depth, 1), filters, split=True)
        verify(encoded, pixels, width, height, depth, channels, True)
        tested += 4

    jpeg, samples = jpeg_smoke.jpeg(9, 7, rgb=True)
    verify(jpeg, bytes(samples) * 63, 9, 7, 8, 3)
    verify(gif_smoke.fixture(), gif_smoke.RED * 8, 4, 2, 8, 4)
    verify(tiff_smoke.fixture(True, ">"), tiff_smoke.RGB, 3, 2, 8, 3)
    tested += 6

    # A long comment and a CRLF separator crossing the prefix boundary
    # route to the full Netpbm parser without changing the selected pixels.
    sample = bytes((255, 33, 18, 4, 87, 68))
    for note_length in (8192, 4083):
        header = b"P6\n#" + b"c" * note_length + b"\n2 1\n255\r\n"
        source.write_bytes(header + sample)
        result = run("image-crop", 1, 0, 1, 1)
        assert result.returncode == 0 and out.read_bytes() == portable_map(1, 1, 3, 8, sample[3:]), result
        out.unlink()
        tested += 1
    pixels = b"\x12\x23\x45" * (1024 * 410)
    source.write_bytes(portable_map(1024, 410, 3, 8, pixels))
    result = run("image-crop", 0, 9, 1024, 400)
    assert result.returncode == 0, result
    assert out.read_bytes() == portable_map(1024, 400, 3, 8, pixels[:1024 * 400 * 3])
    out.unlink()
    tested += 1
    # Transparent green contributes no color beside opaque red.
    rgba = pack((65535, 0, 0, 65535, 0, 65535, 0, 0, 0, 0, 65535, 0, 65535, 65535, 65535, 0), 2)
    source.write_bytes(portable_map(2, 2, 4, 16, rgba))
    result = run("image-resize", 1, 1)
    assert result.returncode == 0, result
    assert out.read_bytes() == portable_map(1, 1, 4, 16, pack((65535, 0, 0, 16384), 2))
    out.unlink()
    tested += 1

    for cmd in (("image-crop", 0, 0, 0, 1), ("image-crop", 2, 2, 1, 1),
                ("image-crop", -1, 0, 1, 1), ("image-crop", 2147483648, 0, 1, 1),
                ("image-resize", 0, 1), ("image-resize", 1, 3)):
        failed = run(*cmd)
        assert failed.returncode == 1 and failed.stderr and not failed.stdout and not out.exists(), failed
    assert run("image-crop", 0, 0, 2, 2, output=source).returncode == 1
    assert source.read_bytes() == portable_map(2, 2, 4, 16, rgba)
    if exclusive:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: run("image-crop", 0, 0, 2, 2), range(2)))
        assert sorted(result.returncode for result in results) == [0, 1], results
        assert out.read_bytes() == source.read_bytes()
        assert set(folder.iterdir()) == {source, out}
    print(f"PASS {tested} transforms, exact alpha weighting and destination checks")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--exclusive", action="store_true")
    parser.add_argument("--ffmpeg", type=Path)
    parser.add_argument("--pillow", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="dmiv transforms ") as temp:
        check(args.executable.resolve(), Path(temp), args.exclusive, args.ffmpeg, args.pillow)
