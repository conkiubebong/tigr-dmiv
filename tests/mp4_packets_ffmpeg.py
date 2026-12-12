# SPDX-License-Identifier: MIT OR Apache-2.0
"""Compare MP4 packet clocks, payload hashes and decoded AVC with FFmpeg."""

import argparse
import hashlib
import json
import subprocess
from collections import defaultdict
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory


def run(executable, *args):
    return subprocess.run([executable, *args], capture_output=True, check=True).stdout


def reference(ffmpeg, source):
    text = run(ffmpeg, "-v", "error", "-nostdin", "-copyts", "-ignore_editlist", "1", "-i", source,
               "-map", "0", "-c", "copy", "-f", "framehash", "-hash", "sha256", "-").decode()
    clocks = {}
    packets = defaultdict(list)
    for line in text.splitlines():
        if line.startswith("#tb "):
            stream, clock = line.removeprefix("#tb ").split(":")
            clocks[int(stream)] = Fraction(clock.strip())
        if line and not line.startswith("#"):
            stream, dts, pts, duration, size, digest, *_ = (field.strip() for field in line.split(","))
            packets[int(stream)].append((int(dts), int(pts), int(duration), int(size), digest))
    return clocks, packets


def compare_packets(dmiv, ffmpeg, source):
    clocks, expected = reference(ffmpeg, source)
    assert set(clocks) == set(expected) == {0, 1}
    binary = source.read_bytes()
    total = 0
    for stream, packets in sorted(expected.items()):
        lines = run(dmiv, "packets", source, str(stream)).splitlines()
        records = [json.loads(line) for line in lines]
        header = records[0]
        assert header["index"] == stream and header["packet_count"] == len(packets)
        assert header["kind"] == ("video" if stream == 0 else "audio")
        scale = Fraction(1, header["timescale"])
        actual = [packet for packet in records if packet["type"] == "packet"]
        assert len(actual) == len(packets)
        for number, (packet, expected_packet) in enumerate(zip(actual, packets)):
            dts, pts, duration, size, digest = expected_packet
            found = tuple(packet[key] * scale for key in ("dts", "pts", "duration"))
            expected_times = tuple(tick * clocks[stream] for tick in (dts, pts, duration))
            assert found == expected_times, (source.name, stream, number, found, expected_times)
            assert packet["index"] == number and packet["size"] == size and packet["description"] == 1
            at = packet["offset"]
            assert hashlib.sha256(binary[at:at + size]).hexdigest() == digest
        total += len(packets)
    return total


def compare_frames(dmiv, ffmpeg, source, root, h264_checker):
    output = root / "output.h264"
    run(dmiv, "avc-extract", source, "0", output)
    format_flags = (
        "-v", "error", "-nostdin", "-threads", "1", "-map", "0:v:0",
        "-c:v", "rawvideo", "-pix_fmt", "yuv420p", "-fps_mode", "passthrough", "-f", "rawvideo", "-",
    )
    # Input options precede the input. The video options keep native samples.
    reference_pixels = run(ffmpeg, *format_flags[:5], "-i", source, *format_flags[5:])
    extracted_pixels = run(ffmpeg, *format_flags[:5], "-i", output, *format_flags[5:])
    assert reference_pixels and extracted_pixels == reference_pixels
    if h264_checker:
        pixels = root / "tigr-decoded.yuv"
        run(h264_checker, output, pixels)
        assert pixels.read_bytes() == reference_pixels
        pixels.unlink()
    output.unlink()
    return len(reference_pixels) // (96 * 64 * 3 // 2)


def check(dmiv, ffmpeg, h264_checker):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        inputs = (
            ("baseline.mp4", "baseline", "cabac=0:bframes=0:ref=1:keyint=6:scenecut=0", "0", []),
            ("reordered.mov", "main", "bframes=2:b-adapt=0:ref=2:keyint=12:scenecut=0", "0", ["-movflags", "+faststart"]),
        )
        for name, profile, params, edits, mux_options in inputs:
            source = root / name
            run(
                ffmpeg, "-v", "error", "-nostdin", "-f", "lavfi", "-i", "testsrc2=size=96x64:rate=12",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
                "-t", "1.5", "-c:v", "libx264", "-profile:v", profile, "-pix_fmt", "yuv420p",
                "-x264-params", params, "-c:a", "aac", "-use_editlist", edits, "-threads", "1",
                *mux_options, source,
            )
            packets = compare_packets(dmiv, ffmpeg, source)
            frames = compare_frames(dmiv, ffmpeg, source, root, h264_checker if profile == "baseline" else None)
            assert frames == 18
            print(f"{name}: {packets} packet clocks and hashes, {frames} exact I420 frames")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("ffmpeg", type=Path)
    parser.add_argument("--h264-checker", type=Path, help="optional Tigr H.264 I420 reference executable")
    args = parser.parse_args()
    check(args.executable.resolve(), args.ffmpeg.resolve(), args.h264_checker.resolve() if args.h264_checker else None)
