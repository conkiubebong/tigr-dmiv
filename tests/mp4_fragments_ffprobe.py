# SPDX-License-Identifier: MIT OR Apache-2.0
"""Compare fragmented MP4 packet hashes, clocks and Annex B decode with FFmpeg."""

import argparse
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


def run(*args):
    result = subprocess.run(args, capture_output=True, check=False, timeout=60)
    assert result.returncode == 0, (args, result.stderr)
    return result.stdout


CASES = (
    ("default-base.mp4", "+empty_moov+frag_keyframe+default_base_moof", False),
    ("absolute-base.mp4", "+empty_moov+frag_keyframe", False),
    ("implicit-base.mp4", "+empty_moov+frag_keyframe+omit_tfhd_offset", False),
    ("signed-offset.mp4", "+empty_moov+frag_keyframe+default_base_moof+negative_cts_offsets", True),
    ("hybrid.mp4", "+frag_keyframe+default_base_moof", False),
)


def fixture(ffmpeg, output, flags):
    run(ffmpeg, "-v", "error", "-nostdin", "-f", "lavfi", "-i", "testsrc2=size=96x64:rate=12",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "1.5", "-c:v", "libx264",
        "-x264-params", "bframes=2:b-adapt=0:keyint=6:scenecut=0", "-c:a", "aac", "-threads", "1",
        "-movflags", flags, "-use_editlist", "0", output)


def observe(ffprobe, source):
    return json.loads(run(ffprobe, "-v", "error", "-ignore_editlist", "1", "-show_streams", "-show_packets",
                          "-show_data_hash", "sha256", "-of", "json", source))


def compare(dmiv, ffprobe, source, signed):
    ref = observe(ffprobe, source)
    contents = source.read_bytes()
    packets = 0
    exact_durations = 0
    pts_shift = Fraction(0)
    for track, stream in enumerate(ref["streams"]):
        result = run(dmiv, "packets", source, str(track))
        header, *records = (json.loads(row) for row in result.splitlines())
        descriptions = [record for record in records if record["type"] == "description"]
        actual = [record for record in records if record["type"] == "packet"]
        expected = [row for row in ref["packets"] if row["stream_index"] == track]
        assert len(actual) == len(expected) == header["packet_count"]
        assert header["kind"] == stream["codec_type"] and header["index"] == track
        assert len(descriptions) == 1
        clock = Fraction(1, header["timescale"])
        ref_clock = Fraction(stream["time_base"])
        if signed and track == 0:
            # FFprobe can move all video PTS forward to keep them above DTS.
            pts_shift = expected[0]["pts"] * ref_clock - actual[0]["pts"] * clock
            assert pts_shift in (Fraction(0), Fraction(1, 12))
        shift = pts_shift if signed and track == 0 else 0
        for i, (packet, counterpart) in enumerate(zip(actual, expected)):
            at, size = packet["offset"], packet["size"]
            assert packet["index"] == i and size == int(counterpart["size"]) and packet["description"] == 1
            assert sha256(contents[at:at + size]).hexdigest() == counterpart["data_hash"].split(":")[1]
            assert packet["sync"] == ("K" in counterpart["flags"])
            assert packet["pts"] * clock + shift == counterpart["pts"] * ref_clock
            assert packet["dts"] * clock == counterpart["dts"] * ref_clock
            if "duration" in counterpart and packet["duration"] * clock == counterpart["duration"] * ref_clock:
                exact_durations += 1
            else:
                # FFprobe uses the codec frame duration at AAC boundaries.
                assert stream["codec_type"] == "audio" and i in (0, len(actual) - 1)
                if i == 0:
                    assert packet["duration"] == actual[1]["dts"] - packet["dts"]
                else:
                    assert 0 < packet["duration"] <= 1024
        packets += len(actual)
    return packets, exact_durations, pts_shift


def pictures(ffmpeg, source):
    return run(ffmpeg, "-v", "error", "-nostdin", "-threads", "1", "-i", source, "-map", "0:v:0",
               "-fps_mode", "passthrough", "-c:v", "rawvideo", "-pix_fmt", "yuv420p", "-f", "rawvideo", "-")


def check(dmiv, ffmpeg, ffprobe):
    with TemporaryDirectory(prefix="fmp4-ffprobe-") as directory:
        root = Path(directory)
        for name, flags, signed in CASES:
            source = root / name
            fixture(ffmpeg, source, flags)
            packets, durations, shift = compare(dmiv, ffprobe, source, signed)
            stream = root / (name + ".h264")
            run(dmiv, "avc-extract", source, "0", stream)
            decoded = pictures(ffmpeg, source)
            assert len(decoded) == 18 * 96 * 64 * 3 // 2 and pictures(ffmpeg, stream) == decoded
            print(f"{name}: {packets} packet hashes and clocks, {durations} exact durations, "
                  f"reference PTS shift {shift}s, 18 exact I420 frames")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("dmiv", "ffmpeg", "ffprobe"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    check(args.dmiv.resolve(), args.ffmpeg.resolve(), args.ffprobe.resolve())
