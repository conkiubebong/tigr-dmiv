# SPDX-License-Identifier: MIT OR Apache-2.0
"""Check MP4 packet ranges and clocks in the native DMIV CLI."""

import argparse
import json
import struct
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory


def box(kind, data=b""):
    return struct.pack(">I4s", 8 + len(data), kind) + data


def u32s(*values):
    return struct.pack(f">{len(values)}I", *values)


def tables(offsets, mode, wide):
    if mode == "fixed":
        sizes = {b"stsz": u32s(0, 3, 3)}
    elif mode == "variable":
        sizes = {b"stsz": u32s(0, 0, 3, 3, 2, 4)}
    else:
        bits = int(mode)
        values = {4: b"\x32\x40", 8: b"\x03\x02\x04", 16: struct.pack(">HHH", 3, 2, 4)}
        sizes = {b"stz2": u32s(0, bits, 3) + values[bits]}
    return {
        b"stsd": u32s(0, 2) + box(b"avc1", b"\0" * 7 + b"\1") + box(b"avc3", b"\0" * 7 + b"\1"),
        b"stsc": u32s(0, 2, 1, 2, 1, 2, 1, 2),
        b"stts": u32s(0, 2, 2, 100, 1, 150),
        b"ctts": u32s(0x01000000, 2, 1, 15, 2, 0xfffffffb),
        b"stss": u32s(0, 2, 1, 3),
        (b"co64" if wide else b"stco"): u32s(0, 2) + struct.pack(">2Q" if wide else ">2I", *offsets),
        **sizes,
    }


def movie(sample_tables, *, external=False, fragmented=False, timescale=1200, duration=350, handler=b"vide"):
    mdhd = box(b"mdhd", u32s(0, 0, 0, timescale, duration, 0))
    hdlr = box(b"hdlr", u32s(0, 0, int.from_bytes(handler, "big"), 0, 0, 0))
    reference = box(b"url ", u32s(0) + b"reference\0" if external else u32s(1))
    dinf = box(b"dinf", box(b"dref", u32s(0, 1) + reference))
    stbl = box(b"stbl", b"".join(box(key, data) for key, data in sample_tables.items()))
    track = box(b"trak", box(b"mdia", mdhd + hdlr + box(b"minf", dinf + stbl)))
    extra = box(b"mvex") if fragmented else b""
    return box(b"moov", track + extra)


def fixture(mode="variable", *, wide=False, ftyp=True):
    prefix = box(b"ftyp", b"isom" + u32s(0)) if ftyp else b""
    head, foot = (b"anmp4!", b"END") if mode == "fixed" else (b"mp4ok", b"LAST")
    first = len(prefix) + 8
    second = first + len(head) + 8 + 8
    media = prefix + box(b"mdat", head) + box(b"free") + box(b"mdat", foot)
    return media, tables((first, second), mode, wide), (first, second)


def rows(result):
    assert result.returncode == 0 and not result.stderr, result
    return [json.loads(line) for line in result.stdout.splitlines()]


def command(executable, path, track="0"):
    return subprocess.run([executable, "packets", path, track], capture_output=True)


def check(executable, sparse):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        path = root / "gói tin.mov"
        for mode, wide, ftyp in [
            ("variable", False, True), ("fixed", True, True), ("4", True, False),
            ("8", False, True), ("16", False, False),
        ]:
            media, entries, (first, second) = fixture(mode, wide=wide, ftyp=ftyp)
            data = media + movie(entries)
            path.write_bytes(data)
            index = rows(command(executable, path))
            assert index[0] == {"type": "track", "index": 0, "kind": "video", "timescale": 1200, "packet_count": 3}
            for number, kind in enumerate((b"avc1", b"avc3"), 1):
                desc = index[number]
                assert desc["index"] == number and desc["type"] == "description"
                assert desc["format"] == int.from_bytes(kind, "big")
                assert data[desc["offset"]:desc["offset"] + desc["size"]] == box(kind, b"\0" * 7 + b"\1")
            second_size, third_size = (3, 3) if mode == "fixed" else (2, 4)
            assert index[3:] == [
                {"type": "packet", "index": 0, "offset": first, "size": 3, "dts": 0, "pts": 15,
                 "duration": 100, "description": 1, "sync": True},
                {"type": "packet", "index": 1, "offset": first + 3, "size": second_size, "dts": 100, "pts": 95,
                 "duration": 100, "description": 1, "sync": False},
                {"type": "packet", "index": 2, "offset": second, "size": third_size, "dts": 200, "pts": 195,
                 "duration": 150, "description": 2, "sync": True},
            ]

        media, entries, (first, second) = fixture()
        without_optional = {key: val for key, val in entries.items() if key not in (b"ctts", b"stss")}
        path.write_bytes(media + movie(without_optional))
        for row in rows(command(executable, path))[3:]:
            assert row["dts"] == row["pts"] and row["sync"]
        for track in ("1", "-1", "", "18446744073709551616", "0x1"):
            result = command(executable, path, track)
            assert result.returncode == 1 and not result.stdout and result.stderr, result

        bad_tables = [
            ({b"stsc": u32s(0, 1, 2, 3, 1)}, b"sample-to-chunk"),
            ({b"stsc": u32s(0, 2, 1, 4, 1, 2, 1, 2)}, b"more samples"),
            ({b"stsc": u32s(0, 1, 1, 1, 1)}, b"fewer samples"),
            ({b"stsc": u32s(0, 1, 1, 1, 3)}, b"sample-to-chunk"),
            ({b"stts": u32s(0, 1, 2, 3)}, b"timing and sample counts"),
            ({b"ctts": u32s(0, 1, 4, 3)}, b"timing run"),
            ({b"ctts": u32s(0x02000000, 1, 3, 0)}, b"version or flags"),
            ({b"stss": u32s(0, 2, 2, 1)}, b"sync sample"),
            ({b"stco": u32s(0, 2, first - 1, second)}, b"offset does not point"),
            ({b"stsz": u32s(0, 0, 3, 3, 3, 4)}, b"outside its local mdat"),
            ({b"stsz": u32s(0, 0, 3, 3, 2)}, b"sample-size count"),
            ({b"stsz": u32s(0, 1, 1000001)}, b"packet budget"),
            ({b"stz2": u32s(0, 4, 3) + b"\x32\x40"}, b"one sample-size table"),
            ({b"co64": u32s(0, 2) + struct.pack(">2Q", first, second)}, b"one chunk-offset table"),
            ({b"stsd": u32s(0, 1) + box(b"encv", b"\0" * 7 + b"\1")}, b"encrypted MP4 sample entry"),
        ]
        bad = [(media + movie(entries | change), error) for change, error in bad_tables]
        bad += [
            (media + movie(entries, external=True), b"external or unsupported"),
            (media + movie(entries, fragmented=True), b"fragmented"),
            (media + movie(entries) + box(b"moof"), b"fragmented"),
            (media + movie(entries)[:-1], b"invalid ISO BMFF box size"),
            (media, b"requires moov and mdat"),
        ]
        for data, reason in bad:
            path.write_bytes(data)
            result = command(executable, path)
            assert result.returncode == 1 and not result.stdout and reason in result.stderr, (reason, result)

        if sparse:
            offset = (1 << 32) + 123
            end = offset + 5
            single = tables((offset, offset), "variable", True)
            single.update({
                b"co64": u32s(0, 1) + struct.pack(">Q", offset),
                b"stsc": u32s(0, 1, 1, 1, 1),
                b"stsz": u32s(0, 5, 1),
                b"stts": u32s(0, 1, 1, 100),
                b"ctts": u32s(0, 1, 1, 0),
                b"stss": u32s(0, 1, 1),
            })
            with path.open("wb") as file:
                file.write(struct.pack(">I4sQ", 1, b"mdat", end))
                file.seek(offset)
                file.write(b"large")
                file.write(movie(single))
            assert rows(command(executable, path))[-1]["offset"] == offset
    print("MP4 packet index, timestamps, sample layouts and rejection checks passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--sparse", action="store_true", help="also check a sparse co64 file over 4 GiB")
    args = parser.parse_args()
    check(args.executable.resolve(), args.sparse)
