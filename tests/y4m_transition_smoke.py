# SPDX-License-Identifier: MIT OR Apache-2.0
"""Check frame placement, transition samples and exclusive Y4M publication."""

import argparse
import concurrent.futures
import struct
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

from y4m_edit_smoke import execute

EFFECTS = ("fade", "wipe-left", "wipe-right", "wipe-up", "wipe-down")
FRAME = b"FRAME\n"


def make_clip(path, width, height, color, grid, count, seed, *, sample_depth=8, tagged=True):
    header = f"YUV4MPEG2 W{width} H{height} F24:1 Ip A1:1 C{color} XCOLORRANGE=LIMITED\n".encode()
    shapes = [((width + x - 1) // x, (height + y - 1) // y) for x, y in grid]
    rng = Random(seed)
    records = []
    with path.open("wb") as file:
        file.write(header)
        for n in range(count):
            title = f"FRAME Xseed={seed} Xframe={n}\n".encode() if tagged else FRAME
            planes = []
            for cols, rows in shapes:
                values = [rng.getrandbits(sample_depth) for _ in range(cols * rows)]
                planes.append(values)
            if len(grid) == 4:
                planes[3][:4] = [0, 255, 1, 0] if seed % 2 == 0 else [255, 0, 0, 0]
            records.append((title, planes))
            file.write(title + pack_planes(planes, sample_depth))
    return header, shapes, records


def pack_planes(planes, depth):
    if depth <= 8:
        return b"".join(map(bytes, planes))
    return b"".join(struct.pack(f"<{len(plane)}H", *plane) for plane in planes)


def fade(first, second, step, total, depth):
    base = 256 if depth == 8 else 65536
    b = (step * base + total // 2) // total
    a = base - b
    if len(first) == 4:
        alpha = [(l * a, r * b) for l, r in zip(first[3], second[3], strict=True)]
        return [
            [(l * p + r * q) // (p + q) if p + q else (16 if i == 0 else 128)
             for l, r, (p, q) in zip(first[i], second[i], alpha, strict=True)]
            for i in range(3)
        ] + [[(p + q) // 256 for p, q in alpha]]
    return [[(l * a + r * b) // base for l, r in zip(p, q, strict=True)]
            for p, q in zip(first, second, strict=True)]


def wipe(first, second, shapes, step, total, effect):
    planes = []
    for (width, height), a, b in zip(shapes, first, second, strict=True):
        count_x = width * step // total
        count_y = height * step // total
        output = []
        for y in range(height):
            for x in range(width):
                reveal = {
                    "wipe-right": x < count_x, "wipe-left": x >= width - count_x,
                    "wipe-down": y < count_y, "wipe-up": y >= height - count_y,
                }
                pos = y * width + x
                output.append(b[pos] if reveal[effect] else a[pos])
        planes.append(output)
    return planes


def oracle(header, shapes, first, second, depth, start, frames, effect):
    records = first[:start]
    for step in range(frames):
        if step == 0:
            records.append(first[start])
            continue
        a, b = first[start + step][1], second[step][1]
        planes = fade(a, b, step, frames, depth) if effect == "fade" else wipe(a, b, shapes, step, frames, effect)
        records.append((FRAME, planes))
    records.extend(second[frames:])
    return header + b"".join(marker + pack_planes(planes, depth) for marker, planes in records)


def with_transition(binary, first, second, output, frames, start=None, effect=None, ok=True):
    args = [binary, "y4m-transition", first, second, output, "--frames", str(frames)]
    if start is not None:
        args.extend(["--start", str(start)])
    if effect:
        args.extend(["--type", effect])
    return execute(*args, ok=ok)


def exact_cases(binary, root):
    full = [(1, 1)] * 3
    cases = (
        ("420mpeg2", [(1, 1), (2, 2), (2, 2)], 8),
        ("420paldv", [(1, 1), (2, 2), (2, 2)], 8),
        ("422p10", [(1, 1), (2, 1), (2, 1)], 10),
        ("411", [(1, 1), (4, 1), (4, 1)], 8),
        ("444p16", full, 16),
        ("444alpha", [*full, (1, 1)], 8),
        ("mono9", [(1, 1)], 9),
    )
    first, second, output = (root / name for name in ("đầu.y4m", "cuối.y4m", "chuyển.y4m"))
    for color, grid, depth in cases:
        header, shapes, left = make_clip(first, 19, 13, color, grid, 7, 2, sample_depth=depth)
        _, _, right = make_clip(second, 19, 13, color, grid, 6, 3, sample_depth=depth)
        for effect in EFFECTS:
            with_transition(binary, first, second, output, 4, effect=effect)
            assert output.read_bytes() == oracle(header, shapes, left, right, depth, 3, 4, effect), (color, effect)
            output.unlink()
        for start, frames in ((0, 0), (2, 0), (1, 1), (1, 5)):
            with_transition(binary, first, second, output, frames, start=start)
            assert output.read_bytes() == oracle(header, shapes, left, right, depth, start, frames, "fade")
            output.unlink()


def failures(binary, root, exclusive):
    first, second, output = (root / name for name in ("test-a.y4m", "test-b.y4m", "out.y4m"))
    shape = (24, 16)
    grid = [(1, 1), (2, 2), (2, 2)]
    make_clip(first, *shape, "420p10", grid, 5, 6, sample_depth=10)
    make_clip(second, *shape, "420p10", grid, 5, 7, sample_depth=10)
    original = second.read_bytes()
    parts = original.split(b"\n", 1)
    for before, after, message in (
        (b"W24", b"W23", b"dimensions"),
        (b"p10", b"p16", b"bit depth"),
        (b"F24:1", b"F25:1", b"frame rate"),
        (b"A1:1", b"A3:2", b"aspect"),
        (b"Ip", b"I?", b"progressive"),
        (b"LIMITED", b"FULL", b"color range"),
        (b"LIMITED", b"OTHER", b"color range"),
    ):
        second.write_bytes(parts[0].replace(before, after) + b"\n" + parts[1])
        status = with_transition(binary, first, second, output, 3, ok=False)
        assert status.returncode != 0 and message in status.stderr and not output.exists(), status.stderr
    second.write_bytes(original)
    for count, start, effect in ((6, None, None), (6, 0, None), (0, 6, None), (4, 4, None), (3, 1, "broken")):
        status = with_transition(binary, first, second, output, count, start=start, effect=effect, ok=False)
        assert status.returncode != 0 and not output.exists()
    for flags in ([], ["--frames", "2", "--frames", "4"], ["--frames", "2", "--start"],
                  ["--frames", "2147483648"], ["--frames", "x"]):
        status = execute(binary, "y4m-transition", first, second, output, *flags, ok=False)
        assert status.returncode != 0 and not output.exists()
    with_transition(binary, first, second, output, 3)
    expected = output.read_bytes()
    status = with_transition(binary, first, second, output, 4, ok=False)
    assert status.returncode != 0 and output.read_bytes() == expected
    output.unlink()
    if exclusive:
        with concurrent.futures.ThreadPoolExecutor(2) as workers:
            results = list(workers.map(lambda _: with_transition(binary, first, second, output, 3, ok=False), range(2)))
        assert sorted(result.returncode for result in results) == [0, 1]
        assert output.read_bytes() == expected
        output.unlink()

    large = b"YUV4MPEG2 W1280 H720 F24:1 Ip A1:1 C420 XCOLORRANGE=LIMITED\n"
    payload = bytes(1280 * 720 * 3 // 2)
    first.write_bytes(large + (FRAME + payload) * 3)
    second.write_bytes(large + (FRAME + payload) * 2 + FRAME + b"short late frame")
    status = with_transition(binary, first, second, output, 2, ok=False)
    assert status.returncode != 0 and b"truncated Y4M frame" in status.stderr and not output.exists()
    assert not list(root.glob("*.dmiv-tmp-*"))


def compare_ffmpeg(binary, ffmpeg, root):
    first, second, output = (root / name for name in ("ref-a.y4m", "ref-b.y4m", "ref-out.y4m"))
    grid = [(1, 1)] * 3
    for depth, color, pix in ((8, "444", "yuv444p"), (10, "444p10", "yuv444p10le")):
        make_clip(first, 33, 17, color, grid, 24, 10, sample_depth=depth, tagged=False)
        make_clip(second, 33, 17, color, grid, 24, 11, sample_depth=depth, tagged=False)
        with_transition(binary, first, second, output, 12)
        reference = execute(ffmpeg, "-nostdin", "-v", "error", "-threads", "1", "-i", first,
                            "-threads", "1", "-i", second, "-filter_complex_threads", "1", "-filter_complex",
                            "xfade=transition=fade:duration=0.5:offset=0.5", "-threads:v", "1",
                            "-pix_fmt", pix, "-f", "rawvideo", "-").stdout
        actual = execute(ffmpeg, "-nostdin", "-v", "error", "-i", output, "-pix_fmt", pix,
                         "-threads:v", "1", "-f", "rawvideo", "-").stdout
        factor = 1 if depth == 8 else 2
        assert len(actual) == len(reference) == 36 * 33 * 17 * 3 * factor
        first_samples = actual if depth == 8 else struct.unpack(f"<{len(actual) // 2}H", actual)
        second_samples = reference if depth == 8 else struct.unpack(f"<{len(reference) // 2}H", reference)
        assert max(abs(a - b) for a, b in zip(first_samples, second_samples, strict=True)) <= 1
        output.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--exclusive", action="store_true")
    parser.add_argument("--ffmpeg", type=Path)
    args = parser.parse_args()
    binary = args.binary.resolve()
    with TemporaryDirectory() as folder:
        root = Path(folder)
        exact_cases(binary, root)
        failures(binary, root, args.exclusive)
        if args.ffmpeg:
            compare_ffmpeg(binary, args.ffmpeg.resolve(), root)
    print("PASS Y4M dissolve, wipe, alpha, timing, formats and publication")


if __name__ == "__main__":
    main()
