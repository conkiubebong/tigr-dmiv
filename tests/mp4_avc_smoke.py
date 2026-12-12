# SPDX-License-Identifier: MIT OR Apache-2.0
"""Exercise AVC configuration, NAL framing and safe export through the CLI."""

import argparse
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from mp4_packets_smoke import box, movie, u32s


START = b"\x00\x00\x00\x01"
SPS = b"\x67\x42\x00\x1e"
PPS = b"\x68\xce\x3c\x80"
EXT = b"\x6d\x70"


def lengths(units, width):
    return b"".join(len(unit).to_bytes(width, "big") + unit for unit in units)


def avc_entry(width, *, kind=b"avc1", extension=False, config=None):
    if config is None:
        config = bytes((1, 100 if extension else 66, 0, 30, 252 + width - 1, 225))
        config += lengths([SPS], 2) + b"\x01" + lengths([PPS], 2)
        if extension:
            config += b"\xfd\xf8\xf8\x01" + lengths([EXT], 2)
    return box(kind, b"\x00" * 7 + b"\x01" + b"\x00" * 70 + box(b"avcC", config))


def fixture(entries, payloads):
    """Build one chunk and one successive description per sample."""
    sizes = [len(p) for p in payloads]
    offsets = []
    offset = 8
    mapping = []
    for i, size in enumerate(sizes, 1):
        offsets.append(offset)
        offset += size
        mapping.extend([i, 1, i])
    return box(b"mdat", b"".join(payloads)) + movie({
        b"stsd": u32s(0, len(entries)) + b"".join(entries),
        b"stsc": u32s(0, len(payloads), *mapping),
        b"stsz": u32s(0, 0, len(payloads), *sizes),
        b"stts": u32s(0, 1, len(payloads), 100),
        b"stco": u32s(0, len(offsets), *offsets),
    })


def check(executable):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        path = root / "nguồn video.mp4"
        target = root / "luồng trích.h264"

        def extract(data):
            path.write_bytes(data)
            return subprocess.run([executable, "avc-extract", path, "0", target], capture_output=True)

        widths = (1, 2, 4)
        units = (
            [b"\x06\x11", b"\x65\x02\x03"],
            [b"\x41\x10\x20\x30\x40"],
            [b"\x65" + b"a" * (1048576 + 31)],
        )
        data = fixture(
            [avc_entry(width, extension=(width == 4)) for width in widths],
            [lengths(group, width) for group, width in zip(units, widths)],
        )
        result = extract(data)
        assert result.returncode == 0 and not result.stdout and not result.stderr, result
        expected = b"".join(
            b"".join(START + unit for unit in (([SPS, PPS, EXT] if width == 4 else [SPS, PPS]) + group))
            for group, width in zip(units, widths)
        )
        assert target.read_bytes() == expected
        assert path.read_bytes() == data
        existing = extract(data)
        assert existing.returncode == 1 and not existing.stdout and b"already exists" in existing.stderr, existing
        assert target.read_bytes() == expected
        target.unlink()

        # avc3 can carry all parameter sets within the sample itself.
        in_band = [SPS, PPS, b"\x65\x10"]
        config = b"\x01\x42\x00\x1e\xff\xe0\x00"
        result = extract(fixture([avc_entry(4, kind=b"avc3", config=config)], [lengths(in_band, 4)]))
        assert result.returncode == 0 and target.read_bytes() == b"".join(START + unit for unit in in_band), result
        target.unlink()

        for bad, reason in [
            (fixture([avc_entry(3)], [b"\x00\x00\x01\x65"]), b"reserved AVC"),
            (fixture([avc_entry(4, config=config)], [b"\x00"]), b"out-of-band"),
            (fixture([avc_entry(4, kind=b"hev1")], [b"\x00"]), b"avc1 or avc3"),
            (fixture([avc_entry(4, config=b"\x01\x42\x00\x1e\xff\xe1\x00\x06")], [b"\x00"]), b"parameter set"),
            (fixture([avc_entry(4)], [b"\x00\x00"]), b"truncated AVC NAL length"),
            (fixture([avc_entry(4)], [b"\x00\x00\x00\x00"]), b"NAL length"),
            (fixture([avc_entry(1), avc_entry(1)], [b"\x01\x65", b"\x02\x65"]), b"NAL length"),
        ]:
            result = extract(bad)
            assert result.returncode == 1 and not result.stdout and reason in result.stderr, (reason, result)
            assert not target.exists() and not list(root.glob("*.dmiv-tmp-*"))
    print("MP4 AVC Annex B export, block boundaries and malformed inputs passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    check(parser.parse_args().executable.resolve())
