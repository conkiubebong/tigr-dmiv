# SPDX-License-Identifier: MIT OR Apache-2.0
"""Validate relocation with independently assembled MP4 boxes."""
import struct
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def box(kind, body):
    return struct.pack(">I4s", 8 + len(body), kind) + body


def track(
    offset, *, wide=False, refs=1, self_contained=True, count=1, extra=b""
):
    url = box(b"url ", struct.pack(">I", int(self_contained)))
    dinf = box(b"dinf", box(b"dref", struct.pack(">II", 0, 1) + url))
    entry = box(b"mp4a", b"\0" * 6 + struct.pack(">H", refs))
    stsd = box(b"stsd", struct.pack(">II", 0, 1) + entry)
    offsets = struct.pack(">II", 0, count) + struct.pack(">Q" if wide else ">I", offset)
    table = box(b"co64" if wide else b"stco", offsets)
    mdhd = box(b"mdhd", struct.pack(">6I", 0, 0, 0, 90000, 180000, 0))
    hdlr = box(b"hdlr", b"\0" * 8 + b"soun" + b"\0" * 12)
    minf = box(b"minf", dinf + box(b"stbl", stsd + table + extra))
    return box(b"trak", box(b"mdia", mdhd + hdlr + minf))


def check(executable, streaming=False):
    def faststart(source, target):
        return subprocess.run(
            [executable, "faststart", source, target],
            capture_output=True,
            text=True,
            check=False,
        )

    ftyp = box(b"ftyp", b"isom\0\0\0\0")
    prefix = ftyp + box(b"free", b"abc")
    mdat1 = box(b"mdat", bytes(range(13)))
    between = box(b"skip", b"padding inside relocation")
    trailer = box(b"free", b"outside relocation")
    second_payload = b"abc123"
    mdat2 = struct.pack(">I4sQ", 1, b"mdat", 16 + len(second_payload)) + second_payload
    first_offset = len(prefix) + 8
    placeholder = box(b"moov", track(0) + track(0, wide=True))
    later_offset = len(prefix + mdat1 + between + placeholder + trailer) + 16
    old_movie = box(b"moov", track(first_offset) + track(later_offset, wide=True))
    new_movie = box(b"moov", track(first_offset + len(old_movie)) + track(later_offset, wide=True))
    original = prefix + mdat1 + between + old_movie + trailer + mdat2
    expected = prefix + new_movie + mdat1 + between + trailer + mdat2

    with TemporaryDirectory() as folder:
        root = Path(folder)
        source, output = root / "nguồn.mp4", root / "đích.mp4"
        source.write_bytes(original)
        result = faststart(source, output)
        assert result.returncode == 0 and not result.stdout and not result.stderr, result
        assert output.read_bytes() == expected
        assert source.read_bytes() == original

        again = root / "again.mp4"
        result = faststart(output, again)
        assert result.returncode == 0, result
        assert again.read_bytes() == expected

        result = faststart(source, output)
        assert result.returncode == 1 and "exists" in result.stderr, result
        assert output.read_bytes() == expected

        # A last moov of implicit size must get an explicit size when moved.
        late = box(b"moov", track(first_offset))
        source.write_bytes(prefix + mdat1 + b"\0\0\0\0" + late[4:])
        implicit = root / "implicit.mp4"
        result = faststart(source, implicit)
        assert result.returncode == 0, result
        assert implicit.read_bytes() == (
            prefix + box(b"moov", track(first_offset + len(late))) + mdat1
        )

        invalid = [
            (ftyp, "requires"),
            (original[:-1], "box size"),
            (original + box(b"moof", b""), "top-level box"),
            (original + box(b"sidx", b""), "top-level box"),
            (prefix + mdat1 + box(b"moov", track(first_offset, self_contained=False)), "data reference"),
            (prefix + mdat1 + box(b"moov", track(first_offset, refs=2)), "sample data reference"),
            (prefix + mdat1 + box(b"moov", track(first_offset, count=2)), "chunk-offset count"),
            (prefix + mdat1 + box(b"moov", track(first_offset - 1)), "local mdat"),
            (prefix + mdat1 + box(b"moov", track(2**63, wide=True)), "supported range"),
            (prefix + mdat1 + box(b"moov", track(first_offset, extra=box(b"saio", b""))), "metadata box"),
            (prefix + mdat1 + box(b"moov", track(first_offset) + box(b"mvex", b"")), "metadata box"),
        ]
        rejected = root / "rejected.mp4"
        for malformed, diagnostic in invalid:
            source.write_bytes(malformed)
            result = faststart(source, rejected)
            assert result.returncode == 1 and diagnostic in result.stderr, result
            assert not rejected.exists()
            assert source.read_bytes() == malformed

        if streaming:
            # Exercise several full I/O blocks and a final short block.
            payload = bytes(range(256)) * 12001
            large_media = box(b"mdat", payload)
            large_movie = box(b"moov", track(first_offset))
            large_source = prefix + large_media + large_movie
            large_expected = prefix + box(b"moov", track(first_offset + len(large_movie))) + large_media
            source.write_bytes(large_source)
            shared = root / "published.mp4"
            command = [executable, "faststart", source, shared]
            first = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            second = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            first_output, first_error = first.communicate(timeout=30)
            second_output, second_error = second.communicate(timeout=30)
            assert sorted([first.returncode, second.returncode]) == [0, 1]
            assert "exists" in (first_error + second_error).decode()
            assert not first_output and not second_output
            assert shared.read_bytes() == large_expected
            assert source.read_bytes() == large_source
            result = faststart(source, source)
            assert result.returncode == 1 and "exists" in result.stderr, result
            assert source.read_bytes() == large_source
            assert not list(root.glob("*.dmiv-tmp-*"))


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve(), streaming="--streaming" in sys.argv[2:])
    print("MP4 fast-start smoke passed")
