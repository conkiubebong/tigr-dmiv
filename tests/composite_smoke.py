# SPDX-License-Identifier: MIT OR Apache-2.0
"""Exercise positioned alpha compositing through the installed DMIV binary."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path
from random import Random
import subprocess
from tempfile import TemporaryDirectory

import gif_smoke
from png_smoke import ihdr, portable_map, scanlines, stream
import tiff_smoke


def rgba(pixels, channels, depth, sample_depth):
    step = depth // 8
    scale = 257 if depth != sample_depth else 1
    values = [int.from_bytes(pixels[i:i + step], "big") * scale for i in range(0, len(pixels), step)]
    peak = (1 << sample_depth) - 1
    result = []
    for at in range(0, len(values), channels):
        rgb = [values[at]] * 3 if channels <= 2 else values[at:at + 3]
        alpha = values[at + channels - 1] if channels in (2, 4) else peak
        result.append((*rgb, alpha))
    return result


def source_over(front, back, maximum):
    fa, ba = front[3], back[3]
    if not fa:
        return back
    exposure = maximum * (fa + ba) - fa * ba
    colors = []
    for s, d in zip(front[:3], back[:3]):
        numerator = maximum * d * ba + fa * (maximum * s - d * ba)
        colors.append((2 * numerator + exposure) // (2 * exposure))
    return (*colors, (2 * exposure + maximum) // (2 * maximum))


def pack(samples, depth):
    return b"".join(value.to_bytes(depth // 8, "big") for pixel in samples for value in pixel)


def reference(bg_pixels, fg_pixels, bg, fg, x, y):
    bw, bh, bc, bd = bg
    fw, fh, fc, fd = fg
    depth = max(bd, fd)
    bg_rgba = rgba(bg_pixels, bc, bd, depth)
    fg_rgba = rgba(fg_pixels, fc, fd, depth)
    peak = (1 << depth) - 1
    for dy, dx in product(range(bh), range(bw)):
        sy, sx = dy - y, dx - x
        if 0 <= sx < fw and 0 <= sy < fh:
            at = dy * bw + dx
            bg_rgba[at] = source_over(fg_rgba[sy * fw + sx], bg_rgba[at], peak)
    return pack(bg_rgba, depth)


def input_pixels(geom, seed):
    width, height, channels, depth = geom
    rng = Random(seed)
    step = depth // 8
    maximum = (1 << depth) - 1
    values = []
    for _ in range(width * height):
        pixel = [rng.randrange(maximum + 1) for c in range(channels)]
        if channels in (2, 4):
            pixel[-1] = rng.choice((0, 1, maximum, maximum - 1, pixel[-1]))
        values += pixel
    return b"".join(value.to_bytes(step, "big") for value in values)


def encode(geometry, pixels):
    width, height, channels, depth = geometry
    color = (0, 4, 2, 6)[channels - 1]
    filtered = b"".join(scanlines(pixels, width, height, channels * (depth // 8), True))
    return stream(ihdr(width, height, color, depth, 1), filtered, split=True)


def verify(exe, root, exclusive, ffmpeg, pillow):
    base = root / "ảnh nền.pam"
    layer = root / "lớp ảnh.pam"
    dest = root / "ảnh đã ghép.pam"
    count = 0

    def run(x, y, output=dest):
        return subprocess.run([exe, "image-over", base, layer, str(x), str(y), output], capture_output=True)

    def check(bg, fg, back, front, x, y, encoded_back=None, encoded_front=None):
        nonlocal count
        base.write_bytes(portable_map(*bg, back) if encoded_back is None else encoded_back)
        layer.write_bytes(portable_map(*fg, front) if encoded_front is None else encoded_front)
        dest.unlink(missing_ok=True)
        result = run(x, y)
        assert result.returncode == 0 and not result.stderr and not result.stdout, result
        data = reference(back, front, bg, fg, x, y)
        assert dest.read_bytes() == portable_map(bg[0], bg[1], 4, max(bg[3], fg[3]), data), (bg, fg, x, y)
        count += 1
        return data

    positions = ((0, 0), (-2, 1), (4, -2), (50, 50), (-2147483648, 0))
    options = list(product(range(1, 5), (8, 16)))
    for i, ((bc, bd), (fc, fd)) in enumerate(product(options, repeat=2)):
        bg, fg = (7, 6, bc, bd), (6, 7, fc, fd)
        back, front = input_pixels(bg, 100 + i), input_pixels(fg, 200 + i)
        check(bg, fg, back, front, *positions[i % len(positions)])

    bg = (7, 5, 4, 16)
    fg = (11, 9, 2, 8)
    bp, fp = input_pixels(bg, 621), input_pixels(fg, 761)
    check(bg, fg, bp, fp, -4, -2, encode(bg, bp), encode(fg, fp))
    check((3, 2, 3, 8), (4, 2, 4, 8), tiff_smoke.RGB, gif_smoke.RED * 8,
          -1, 0, tiff_smoke.fixture(True, ">"), gif_smoke.fixture())

    bg16, fg16 = (9, 7, 4, 16), (8, 8, 4, 16)
    high_back = input_pixels(bg16, 163)
    high_front = input_pixels(fg16, 200)
    check(bg16, fg16, high_back, high_front, -3, 2)
    long_header = portable_map(*bg16, high_back).replace(b"P7\n", b"P7\n#" + b"p" * 5000 + b"\n", 1)
    check(bg16, fg16, high_back, high_front, 1, -2, long_header)

    # Both alpha bytes must participate in the uniform RGBA16 test.
    fg16 = (3, 2, 4, 16)
    alpha_words = (65535, 65280, 255, 0, 0, 65535)
    sample16 = pack(((x * 319, 32000, 1700, value) for x, value in enumerate(alpha_words)), 16)
    check(bg16, fg16, high_back, sample16, 2, 3)
    sample8 = bytes((52, 39, 76, 0, 24, 27, 87, 0, 194, 3, 14, 255))
    bg8 = (9, 7, 4, 8)
    check(bg8, (3, 1, 4, 8), input_pixels(bg8, 64), sample8, 0, 0)

    bg, fg = (16, 14, 4, 8), (9, 8, 4, 8)
    back = bytearray(input_pixels(bg, 871))
    back[3::4] = b"\xff" * (bg[0] * bg[1])
    front = input_pixels(fg, 651)
    out = check(bg, fg, back, front, 3, 4)
    if pillow:
        from PIL import Image
        raster = Image.frombytes("RGBA", bg[:2], bytes(back))
        raster.alpha_composite(Image.frombytes("RGBA", fg[:2], front), dest=(3, 4))
        assert max(abs(a - b) for a, b in zip(out, raster.tobytes(), strict=True)) <= 1
    if ffmpeg:
        command = [ffmpeg, "-v", "error", "-nostdin", "-filter_complex_threads", "1",
                   "-i", base, "-i", layer, "-filter_complex", "overlay=3:4:format=rgb:alpha=straight",
                   "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgba", "-"]
        ffmpeg_result = subprocess.run(command, capture_output=True)
        assert ffmpeg_result.returncode == 0, ffmpeg_result.stderr.decode(errors="replace")
        decoded = ffmpeg_result.stdout
        assert max(abs(a - b) for a, b in zip(out, decoded, strict=True)) <= 1

    original = dest.read_bytes()
    failed = run(3, 4)
    assert failed.returncode == 1 and dest.read_bytes() == original
    assert run(3, 4, output=base).returncode == 1
    assert base.read_bytes() == portable_map(*bg, back)
    dest.unlink()
    for x, y in (("-", 0), ("2.7", 0), (2147483648, 3), (0, -2147483649)):
        result = run(x, y)
        assert result.returncode == 1 and result.stderr and not dest.exists(), result
    layer.write_bytes(b"P7\nWIDTH 20\n")
    result = run(0, 0)
    assert result.returncode == 1 and not dest.exists(), result
    layer.write_bytes(portable_map(*fg, front))
    if exclusive:
        with ThreadPoolExecutor(max_workers=2) as pool:
            concurrent = list(pool.map(lambda _: run(3, 4), range(2)))
        assert sorted(proc.returncode for proc in concurrent) == [0, 1], concurrent
        assert dest.read_bytes() == original
        assert set(root.iterdir()) == {base, layer, dest}
    print(f"PASS {count} compositing cases with signed positions and destination checks")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--exclusive", action="store_true")
    parser.add_argument("--ffmpeg", type=Path)
    parser.add_argument("--pillow", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="dmiv composite ") as directory:
        verify(args.executable.resolve(), Path(directory), args.exclusive, args.ffmpeg, args.pillow)
