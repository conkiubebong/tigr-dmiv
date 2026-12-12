# SPDX-License-Identifier: MIT OR Apache-2.0
"""Use FFmpeg as an external packet and timestamp oracle for DMIV fast-start."""
import struct
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def run(exe, *args):
    return subprocess.run(
        [exe, *args], check=True, capture_output=True
    ).stdout


def top_level(data):
    kinds = []
    at = 0
    while at < len(data):
        size, kind = struct.unpack_from(">I4s", data, at)
        if size == 1:
            size, = struct.unpack_from(">Q", data, at + 8)
        elif size == 0:
            size = len(data) - at
        assert 8 <= size <= len(data) - at
        kinds.append(kind)
        at += size
    return kinds


def packet_hashes(ffmpeg, path):
    result = run(
        ffmpeg, "-v", "error", "-i", path, "-map", "0", "-c", "copy",
        "-f", "framehash", "-hash", "sha256", "-",
    ).decode()
    # The CSV rows contain stream ID, DTS, PTS, duration, packet size and SHA-256.
    return [line for line in result.splitlines()
            if line.startswith(("#tb ", "#media_type ", "#codec_id "))
            or (line and not line.startswith("#"))]


def check(dmiv, ffmpeg):
    with TemporaryDirectory() as temp:
        root = Path(temp)
        source = root / "source.mp4"
        dmiv_output = root / "dmiv.mp4"
        ffmpeg_output = root / "ffmpeg.mp4"
        run(
            ffmpeg, "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=96x64:rate=12",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
            "-t", "2", "-c:v", "mpeg4", "-bf", "2", "-c:a", "aac", "-threads", "1", source,
        )
        run(dmiv, "faststart", source, dmiv_output)
        run(
            ffmpeg, "-v", "error", "-i", source, "-map", "0", "-c", "copy",
            "-movflags", "+faststart", ffmpeg_output,
        )
        kinds = top_level(source.read_bytes())
        assert kinds.index(b"mdat") < kinds.index(b"moov")
        for output in [dmiv_output, ffmpeg_output]:
            kinds = top_level(output.read_bytes())
            assert kinds.index(b"moov") < kinds.index(b"mdat")
        reference = packet_hashes(ffmpeg, source)
        packets = [row for row in reference if not row.startswith("#")]
        assert {row.split(",", maxsplit=1)[0].strip() for row in packets} == {"0", "1"}
        assert packet_hashes(ffmpeg, dmiv_output) == reference
        assert packet_hashes(ffmpeg, ffmpeg_output) == reference
        print(f"MP4 packet, timestamp and SHA-256 parity passed for {len(packets)} packets")


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
