# SPDX-License-Identifier: MIT OR Apache-2.0
"""Exercise the MP4-to-Matroska writer with exact structural fixtures."""

import argparse
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

from matroska_smoke import command as read_json
from mp4_avc_smoke import avc_entry, lengths
from mp4_packets_smoke import box, movie, u32s


def sample_entry(width=4, kind=b"avc1", aspect=(4, 3)):
    entry = bytearray(avc_entry(width, kind=kind))
    struct.pack_into(">HH", entry, 32, 96, 64)
    if aspect:
        entry.extend(box(b"pasp", u32s(*aspect)))
    entry.extend(box(b"colr", b"nclx" + struct.pack(">HHHB", 1, 13, 6, 128)))
    struct.pack_into(">I", entry, 0, len(entry))
    return bytes(entry)


def tables(samples, offsets, descriptions=None):
    if descriptions is None:
        descriptions = [sample_entry()]
    return {
        b"stsd": u32s(0, len(descriptions)) + b"".join(descriptions),
        b"stsc": u32s(0, 1, 1, 1, 1),
        b"stsz": u32s(0, 0, len(samples), *(len(payload) for payload in samples)),
        b"stts": u32s(0, 1, len(samples), 120),
        b"co64": u32s(0, len(offsets)) + struct.pack(f">{len(offsets)}Q", *offsets),
    }


def fixture(samples, *, overrides=None, descriptions=None, **kwargs):
    positions = []
    at = 8
    for payload in samples:
        positions.append(at)
        at += len(payload)
    entries = tables(samples, positions, descriptions)
    entries.update(overrides or {})
    return box(b"mdat", b"".join(samples)) + movie(entries, **kwargs)


def expect_success(dmiv, source, destination, *options):
    result = subprocess.run([dmiv, "remux-mkv", source, destination, *options], capture_output=True, timeout=30)
    assert result.returncode == 0 and not result.stdout and not result.stderr, result


def elements(data, start=0, end=None):
    end = len(data) if end is None else end
    while start < end:
        at = start
        width = 9 - data[at].bit_length()
        identity = int.from_bytes(data[at:at + width], "big")
        at += width
        width = 9 - data[at].bit_length()
        size = int.from_bytes(data[at:at + width], "big") ^ (1 << (width * 7))
        assert size < (1 << (width * 7)) - 1
        body = at + width
        start = body + size
        assert start <= end
        yield identity, at - (identity.bit_length() + 7) // 8, body, start
    assert start == end


def field(data, body, end, key):
    ((_, at, start, stop),) = [element for element in elements(data, body, end) if element[0] == key]
    return at, start, stop


def read_uint(data, body, end, key):
    _, start, stop = field(data, body, end, key)
    return int.from_bytes(data[start:stop], "big")


def check_seek_tables(data, expected):
    _, segment, end = field(data, 0, len(data), 0x18538067)
    seek_at, seek, seek_end = field(data, segment, end, 0x114D9B74)
    assert seek_at == segment
    indices = {}
    for key, _, body, stop in elements(data, seek, seek_end):
        assert key == 0x4DBB
        indices[read_uint(data, body, stop, 0x53AB)] = read_uint(data, body, stop, 0x53AC)
    for key in (0x1549A966, 0x1654AE6B, 0x1C53BB6B):
        at, _, _ = field(data, segment, end, key)
        assert indices[key] == at - segment
    _, cues, cues_end = field(data, segment, end, 0x1C53BB6B)
    found = []
    for key, _, body, stop in elements(data, cues, cues_end):
        assert key == 0xBB
        found.append(read_uint(data, body, stop, 0xB3))
        _, seek, seek_end = field(data, body, stop, 0xB7)
        assert read_uint(data, seek, seek_end, 0xF7) == 1
        cluster_at = read_uint(data, seek, seek_end, 0xF1) + segment
        cluster, at, cluster_body, cluster_end = next(elements(data, cluster_at, end))
        assert cluster == 0x1F43B675 and at == cluster_at
        kind, _, first_block, _ = list(elements(data, cluster_body, cluster_end))[1]
        assert kind == 0xA3 and data[first_block + 3] & 128
        actual = read_uint(data, cluster_body, cluster_end, 0xE7)
        actual += int.from_bytes(data[first_block + 1:first_block + 3], "big", signed=True)
        assert actual == found[-1]
    assert found == expected

    _, tracks, tracks_end = field(data, segment, end, 0x1654AE6B)
    _, track, track_end = field(data, tracks, tracks_end, 0xAE)
    _, video, video_end = field(data, track, track_end, 0xE0)
    _, color, color_end = field(data, video, video_end, 0x55B0)
    assert [read_uint(data, color, color_end, key) for key in (0x55BB, 0x55BA, 0x55B1, 0x55B9)] == [1, 13, 6, 2]


def verify_spans(dmiv, destination, samples, clocks, durations):
    data = destination.read_bytes()
    probe, = read_json(dmiv, "probe", destination)
    assert probe["container"] == "matroska" and probe["timestamp_scale_ns"] == 100_000
    assert len(probe["tracks"]) == 1 and probe["tracks"][0]["codec"] == "V_MPEG4/ISO/AVC"
    _, config, *packets = read_json(dmiv, "packets", destination, "0")
    assert config["type"] == "codec_private" and data[config["offset"]] == 1
    assert len(packets) == len(samples)
    for packet, sample, pts, duration in zip(packets, samples, clocks, durations):
        assert packet["pts"] == pts and packet["duration"] == duration
        assert packet["size"] == len(sample)
        at = packet["offset"]
        assert data[at:at + packet["size"]] == sample
    return data, packets


def check_sparse(dmiv, source, destination):
    offset = (1 << 32) + 81
    sample = lengths([b"\x65after 4 GiB"], 4)
    end = offset + len(sample)
    with source.open("wb") as file:
        file.write(struct.pack(">I4sQ", 1, b"mdat", end))
        file.seek(offset)
        file.write(sample)
        file.write(movie(tables([sample], [offset])))
    assert source.stat().st_blocks * 512 < 65536
    expect_success(dmiv, source, destination)
    verify_spans(dmiv, destination, [sample], [0], [100_000_000])
    destination.unlink()


def check(dmiv, sparse, exclusive):
    with TemporaryDirectory(prefix="DMIV remux ") as folder:
        root = Path(folder)
        source, destination = root / "nguồn.mp4", root / "đích.mkv"
        units = [b"\x65one", b"\x41" + b"X" * (1048576 + 19), b"\x41three", b"\x65four"]
        samples = [lengths([nal], 4) for nal in units]
        encoded = fixture(samples, overrides={
            b"stts": u32s(0, 3, 1, 120, 1, 240, 2, 120),
            b"ctts": u32s(1 << 24, 4, 1, (-12) & 0xFFFFFFFF, 1, 240, 1, (-120) & 0xFFFFFFFF, 1, 0),
            b"stss": u32s(0, 2, 1, 4),
        })
        source.write_bytes(encoded)
        expect_success(dmiv, source, destination)
        data, packets = verify_spans(dmiv, destination, samples, [0, 310_000_000, 210_000_000, 410_000_000],
                                     [100_000_000, 200_000_000, 100_000_000, 100_000_000])
        assert [packet["sync"] for packet in packets] == [True, False, False, True]
        check_seek_tables(data, [0, 4100])
        existing = subprocess.run([dmiv, "remux-mkv", source, destination], capture_output=True, timeout=30)
        assert existing.returncode == 1 and b"already exists" in existing.stderr
        assert source.read_bytes() == encoded and destination.read_bytes() == data
        destination.unlink()
        if exclusive:
            workers = [subprocess.Popen([dmiv, "remux-mkv", source, destination], stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE) for _ in range(4)]
            for worker in workers:
                stdout, _ = worker.communicate(timeout=30)
                assert not stdout
            assert sorted(worker.returncode for worker in workers) == [0, 1, 1, 1]
            assert destination.read_bytes() == data and not list(root.glob("*.dmiv-tmp-*"))
            destination.unlink()

        invalid = [
            (fixture(samples[:1], descriptions=[sample_entry(kind=b"hev1")]), b"avc1 or avc3"),
            (fixture(samples[:1], descriptions=[sample_entry(), sample_entry()]), b"one sample description"),
            (fixture(samples[:1], descriptions=[sample_entry(aspect=(0, 1))]), b"aspect ratio"),
            (fixture(samples[:1], fragmented=True), b"fragmented"),
            (fixture(samples[:1], external=True), b"data reference"),
            (fixture([b""]), b"nonempty, timed"),
            (fixture(samples[:1])[:-2], b"invalid ISO BMFF box size"),
        ]
        for bad, expected in invalid:
            source.write_bytes(bad)
            check = subprocess.run([dmiv, "remux-mkv", source, destination], capture_output=True, timeout=30)
            assert check.returncode == 1 and not check.stdout and expected in check.stderr, (check, expected)
            assert not destination.exists() and not list(root.glob("*.dmiv-tmp-*"))
        if sparse:
            check_sparse(dmiv, source, destination)
    print("PASS Matroska remux packet bytes, signed/VFR clocks, cue offsets, limits and destination checks")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dmiv", type=Path)
    parser.add_argument("--sparse", action="store_true")
    parser.add_argument("--exclusive", action="store_true")
    args = parser.parse_args()
    check(args.dmiv.resolve(), args.sparse, args.exclusive)
