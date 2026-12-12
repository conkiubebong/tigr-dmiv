#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
"""Check lossless H.264 encoding against independent decoded samples."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from random import Random
import re
import subprocess
from tempfile import TemporaryDirectory


def y4m(width, height, frames, color="420jpeg", extra=""):
    header = f"YUV4MPEG2 W{width} H{height} F30000:1001 Ip A4:3 C{color}{extra}\n"
    return header.encode("ascii") + b"".join(b"FRAME Xdmiv=1\n" + frame for frame in frames)


def fixtures(width, height):
    random = Random(15709)
    luma = width * height
    first = bytearray(random.randbytes(luma * 3 // 2))
    first[2:14] = b"p\0\0\1q\0\0\2r\0\0\3"
    patch = bytearray(first)
    patch[width + width - 1] ^= 17
    patch[luma + luma // 4] ^= 137
    return (bytes(first), bytes(first), bytes(patch), bytes(patch), bytes(first),
            random.randbytes(len(first)))


def call(executable, *arguments, code=0):
    result = subprocess.run([str(executable), *map(str, arguments)], capture_output=True, timeout=90)
    assert result.returncode == code, (arguments, result.returncode, result.stdout, result.stderr)
    return result


def decode(ffmpeg, input_file):
    return call(ffmpeg, "-nostdin", "-v", "error", "-threads", "1",
                "-i", input_file, "-f", "rawvideo", "-").stdout


def inspect_annexb(data):
    units = re.split(rb"\x00\x00(?:\x00)?\x01", data)
    assert not units[0] and all(units[1:])
    return [unit[0] & 31 for unit in units[1:]]


def verify_clip(dmiv, ffmpeg, root):
    width, height = 18, 34
    frames = fixtures(width, height)
    source, output = root / "ảnh nguồn.y4m", root / "video.h264"
    all_intra, decoded = root / "all-intra.h264", root / "decoded.y4m"
    source.write_bytes(y4m(width, height, frames))
    call(dmiv, "h264-encode", source, output, "--keyint", 4)
    data = output.read_bytes()
    types = inspect_annexb(data)
    assert types == [7, 8, 5, 5, 5] + [1] * 9 + [7, 8, 5, 5, 5] + [1] * 3, types
    assert b"\0\0\3\1" in data
    call(dmiv, "h264-encode", source, all_intra, "--keyint", 1)
    assert len(data) < 0.7 * all_intra.stat().st_size
    assert inspect_annexb(all_intra.read_bytes()) == [7, 8, 5, 5, 5] * len(frames)
    call(dmiv, "h264-decode", output, decoded, "30000", "1001")
    _, payload = decoded.read_bytes().split(b"\n", 1)
    assert payload == b"".join(b"FRAME\n" + frame for frame in frames)
    if ffmpeg:
        expected = b"".join(frames)
        assert decode(ffmpeg, output) == expected
        assert decode(ffmpeg, all_intra) == expected
        info = call(ffmpeg, "-nostdin", "-i", output, "-frames:v", "1", "-f", "null", "-").stderr
        assert b"29.97" in info and b"SAR 4:3" in info and b"18x34" in info, info

    full_source, full_avc = root / "full.y4m", root / "full.h264"
    full_source.write_bytes(y4m(width, height, frames[:2], "420mpeg2", " XCOLORRANGE=FULL"))
    call(dmiv, "h264-encode", full_source, full_avc)
    if ffmpeg:
        assert decode(ffmpeg, full_avc) == b"".join(frames[:2])
        info = call(ffmpeg, "-nostdin", "-i", full_avc, "-frames:v", "1", "-f", "null", "-").stderr
        assert b"pc" in info or b"yuvj420p" in info, info

    repeated, long_avc = root / "repeat.y4m", root / "repeat.h264"
    frame = bytes([15, 32, 235]) * 32
    repeated.write_bytes(y4m(8, 8, (frame,) * 258))
    call(dmiv, "h264-encode", repeated, long_avc, "--keyint", 256)
    assert inspect_annexb(long_avc.read_bytes()) == [7, 8, 5] + [1] * 255 + [7, 8, 5, 1]
    if ffmpeg:
        assert decode(ffmpeg, long_avc) == frame * 258

    call(dmiv, "h264-encode", source, output, code=1)
    assert output.read_bytes() == data
    return source, data


def verify_rejections(dmiv, directory, source):
    target = directory / "rejected.h264"
    for options in (("--keyint", "0"), ("--keyint", "257"), ("--keyint", "many"), ("--invalid", "5")):
        call(dmiv, "h264-encode", source, target, *options, code=1)
        assert not target.exists()
    valid = source.read_bytes()
    values = (
        b"YUV4MPEG2 W18 H34 F30:1 Ip A0:0 C420\n",
        valid[:-1],
        valid.replace(b"F30000:1001", b"F0:1", 1),
        valid.replace(b"F30000:1001", b"F2147483647:1", 1),
        valid.replace(b" W18 ", b" W17 ", 1),
        valid.replace(b" Ip ", b" It ", 1),
        valid.replace(b"C420jpeg", b"C420paldv", 1),
        valid.replace(b"C420jpeg", b"C420p10", 1),
        valid.replace(b"C420jpeg", b"C420jpeg XCOLORRANGE=invalid", 1),
        valid + b"FRAME broken\n",
    )
    malformed = directory / "bad.y4m"
    for data in values:
        malformed.write_bytes(data)
        call(dmiv, "h264-encode", malformed, target, code=1)
        assert not target.exists()
    assert not list(directory.glob("*.dmiv-tmp-*"))


def verify_pages(dmiv, ffmpeg, directory, source, expected):
    w, h = 1026, 722
    frames = fixtures(w, h)[:4]
    pages, output = directory / "pages.y4m", directory / "pages.h264"
    pages.write_bytes(y4m(w, h, frames))
    call(dmiv, "h264-encode", pages, output)
    if ffmpeg:
        assert decode(ffmpeg, output) == b"".join(frames)
    raced = directory / "race.h264"
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [
            pool.submit(subprocess.run,
                        [dmiv, "h264-encode", source, raced, "--keyint", "4"],
                        capture_output=True, timeout=30)
            for _ in range(2)
        ]
        assert sorted(job.result().returncode for job in jobs) == [0, 1]
    assert raced.read_bytes() == expected


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dmiv", type=lambda x: Path(x).resolve())
    parser.add_argument("--ffmpeg", type=lambda x: Path(x).resolve())
    parser.add_argument("--streaming", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="dmiv-encode-") as tmp:
        directory = Path(tmp)
        source, encoded = verify_clip(args.dmiv, args.ffmpeg, directory)
        verify_rejections(args.dmiv, directory, source)
        if args.streaming:
            verify_pages(args.dmiv, args.ffmpeg, directory, source, encoded)
    print("PASS lossless AVC samples, keyframes, timing, cropping, ranges, escaping and publication")
