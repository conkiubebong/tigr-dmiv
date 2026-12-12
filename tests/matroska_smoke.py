# SPDX-License-Identifier: MIT OR Apache-2.0
"""Check native Matroska/WebM metadata, frame spans and clock edge cases."""

import argparse
import json
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory


HEADER = 0x1A45DFA3
SEGMENT = 0x18538067
INFO = 0x1549A966
TRACKS = 0x1654AE6B
CLUSTER = 0x1F43B675


def vint(value, width=0, *, size=False):
    if not width:
        width = next(i for i in range(1, 9) if value < (1 << (7 * i)) - size)
    assert 0 <= value < (1 << (7 * width)) - size
    return (value | (1 << (7 * width))).to_bytes(width, "big")


def element_header(element_id, size, width=0):
    identifier = element_id.to_bytes((element_id.bit_length() + 7) // 8, "big")
    if size is None:
        return identifier + vint((1 << (7 * width)) - 1, width)
    return identifier + vint(size, width, size=True)


def element(element_id, data, *, unknown=0):
    return element_header(element_id, None if unknown else len(data), unknown) + data


def integer(element_id, value):
    return element(element_id, value.to_bytes((value.bit_length() + 7) // 8 or 1, "big"))


def ebml_header(doc=b"matroska", extra=b""):
    return element(HEADER, element(0x4282, doc) + extra)


def segment_info(scale=1_000_000, duration=120.25):
    info = integer(0x2AD7B1, scale)
    if duration is not None:
        info += element(0x4489, struct.pack(">d", duration))
    return element(INFO, info)


def track(number, codec, *, kind=1, default=0, delay=0, timestamp_scale=1.0,
          private=b"", lacing=1, encoding=False):
    data = integer(0xD7, number) + integer(0x83, kind) + element(0x86, codec)
    if kind == 1:
        data += element(0xE0, integer(0xB0, 96) + integer(0xBA, 64))
    if kind == 2:
        data += element(0xE1, integer(0x9F, 2) + element(0xB5, struct.pack(">f", 48_000)))
    if default:
        data += integer(0x23E383, default)
    if delay:
        data += integer(0x56AA, delay)
    if timestamp_scale != 1.0:
        data += element(0x23314F, struct.pack(">d", timestamp_scale))
    if not lacing:
        data += integer(0x9C, 0)
    if private:
        data += element(0x63A2, private)
    if encoding:
        data += element(0x6D80, element(0x6240, integer(0x5033, 1)))
    return element(0xAE, data)


def block(number, ticks, flags, payload, *, group=False):
    data = vint(number) + struct.pack(">hB", ticks, flags) + payload
    return element(0xA1 if group else 0xA3, data)


def cluster(timestamp, data, *, late=False, unknown=0):
    clock = integer(0xE7, timestamp)
    return element(CLUSTER, data + clock if late else clock + data, unknown=unknown)


def command(dmiv, *args, success=True):
    result = subprocess.run([dmiv, *args], capture_output=True, timeout=30)
    if success:
        assert result.returncode == 0 and not result.stderr, result
        return [json.loads(line) for line in result.stdout.splitlines()]
    assert result.returncode == 1 and not result.stdout and b"dmiv:" in result.stderr, result
    return result.stderr


def check_laces(dmiv, root):
    private = b"test codec configuration"
    tracks = element(TRACKS, track(129, b'V_TEST/"\\', private=private, default=2_000_000)
                     + track(7, b"A_OPUS", kind=2, delay=6_500_000))
    one = b"single"
    fixed = [b"fixed-1", b"fixed-2", b"fixed-3"]
    xiph = [b"x" * 255, b"xiph-2", b"xiph-3"]
    ebml = [b"a", b"b" * 65, b"ec", b"ebml-last"]
    initial = block(129, -3, 0x89, one)
    initial += block(7, -2, 0x84, b"\x01p0p1")
    initial += block(129, 8, 2, b"\x02\xff\x00\x06" + b"".join(xiph))
    initial += block(129, 16, 4, b"\x02" + b"".join(fixed))
    initial += block(129, 24, 6, b"\x03\x81\xff\x80" + b"".join(ebml))
    a = block(129, -5, 0, b"reference", group=True)
    a += integer(0x9B, 3) + element(0xFB, b"\xff")
    a += element(0x75A2, (-500).to_bytes(2, "big", signed=True))
    b = element(0x75A2, (651).to_bytes(2, "big")) + block(129, 6, 8, b"independent", group=True)
    root_data = cluster(11, initial, late=True, unknown=8) + tracks + segment_info()
    root_data += cluster(90, element(0xA0, a) + element(0xA0, b), unknown=1)
    root_data += element(0x1C53BB6B, b"") + cluster(120, block(129, 0, 128, b"third"))
    encoded = ebml_header() + element(SEGMENT, root_data, unknown=8)
    source = root / "Đa track.mkv"
    source.write_bytes(encoded)

    meta, = command(dmiv, "probe", source)
    assert meta["container"] == "matroska" and meta["size_bytes"] == len(encoded)
    assert meta["duration_ns"] == 120_250_000 and meta["timestamp_scale_ns"] == 1_000_000
    video, audio = meta["tracks"]
    assert (video["number"], video["width"], video["height"], video["codec"]) == (129, 96, 64, 'V_TEST/"\\')
    assert (audio["number"], audio["channels"], audio["sample_rate"]) == (7, 2, 48000)

    header, config, *packets = command(dmiv, "packets", source, "0")
    assert header["number"] == 129 and header["index"] == 0 and header["timescale"] == 10**9
    assert config["type"] == "codec_private"
    assert encoded[config["offset"]:config["offset"] + config["size"]] == private
    expected_payload = [one, *xiph, *fixed, *ebml, b"reference", b"independent", b"third"]
    expected_pts = [8, 19, 21, 23, 27, 29, 31, 35, 37, 39, 41, 85, 96, 120]
    assert len(packets) == len(expected_payload) == header["packet_count"]
    for i, (packet, expected, pts) in enumerate(zip(packets, expected_payload, expected_pts)):
        assert packet["index"] == i and packet["pts"] == pts * 10**6 and packet["dts"] is None, packet
        size, offset = packet["size"], packet["offset"]
        assert size == len(expected) and encoded[offset:offset + size] == expected
    assert all(packets[0][key] for key in ("sync", "invisible", "discardable"))
    assert packets[-3]["duration"] == 3_000_000 and packets[-3]["discard_padding_ns"] == -500
    assert not packets[-3]["sync"] and packets[-2]["sync"] and packets[-2]["invisible"]
    assert packets[-2]["discard_padding_ns"] == 651

    header, *packets = command(dmiv, "packets", source, "1")
    assert header["number"] == 7 and [packet["pts"] for packet in packets] == [2_500_000, None]
    assert all(packet["duration"] is None for packet in packets)
    assert [encoded[p["offset"]:p["offset"] + p["size"]] for p in packets] == [b"p0", b"p1"]
    command(dmiv, "packets", source, "2", success=False)


def check_wide_clock(dmiv, root):
    start = (1 << 53) + 7
    tracks = element(TRACKS, track(1, b"V_VP9", timestamp_scale=1.5, default=7))
    media = segment_info(3, 3_002_399_751_580_313.0) + tracks
    media += cluster(start, block(1, 3, 0x80, b"written-packet"))
    source = root / "clock.webm"
    source.write_bytes(ebml_header(b"webm") + element(SEGMENT, media))
    meta, = command(dmiv, "probe", source)
    assert meta["duration_ns"] == 9_007_199_254_740_939, meta
    _, packet = command(dmiv, "packets", source, "0")
    assert packet["pts"] == start * 3 + 14 and packet["duration"] == 7, packet


def check_errors(dmiv, root):
    valid_tracks = element(TRACKS, track(1, b"V_VP8"))
    simple = block(1, 0, 0x80, b"frame")
    prefix = segment_info() + valid_tracks
    cases = [
        ("packets", prefix + cluster(0, block(1, 0, 4, b"\x02ab")), b"fixed lace"),
        ("packets", prefix + cluster(0, block(1, 0, 2, b"\x01\xff\xff")), b"Xiph lace"),
        ("packets", prefix + cluster(0, block(1, 0, 6, b"\x02\x81\x80abc")), b"lace size"),
        ("packets", prefix + element(CLUSTER, simple), b"Cluster Timestamp"),
        ("packets", prefix + cluster(0, integer(0xE7, 5) + simple), b"duplicate"),
        ("packets", prefix + cluster(0, element(0xA0, integer(0x9B, 5))), b"missing Matroska Block"),
        ("packets", prefix + cluster(0, element(0xA0, block(1, 0, 0, b"a", group=True) * 2)), b"duplicate Matroska Block"),
        ("packets", prefix + cluster(0, element(0xA3, b"\x81\x00")), b"block header"),
        ("packets", prefix + cluster(0, simple) + valid_tracks, b"duplicate Matroska Tracks"),
        ("packets", prefix + element(CLUSTER, b"\xe7\x89\x00"), b"parent"),
        ("packets", segment_info() + element(TRACKS, track(1, b"V_VP8", encoding=True)), b"compression or encryption"),
        ("packets", segment_info() + element(TRACKS, track(1, b"V_VP8", lacing=0))
         + cluster(0, block(1, 0, 4, b"\x01ab")), b"lacing header"),
        ("packets", segment_info(1 << 60) + valid_tracks + cluster(80, simple), b"64-bit"),
        ("probe", segment_info(0) + valid_tracks, b"TimestampScale"),
        ("probe", segment_info(duration=float("inf")) + valid_tracks, b"nonnegative EBML float"),
        ("probe", segment_info() + element(TRACKS, track(1, b"V_VP8") * 2), b"duplicate Matroska track"),
        ("probe", element(0xEC, b"", unknown=1), b"unknown-size EBML element"),
        ("probe", b"\x00", b"variable-length integer"),
    ]
    source = root / "malformed.mkv"
    for mode, encoded, expected in cases:
        source.write_bytes(ebml_header() + element(SEGMENT, encoded))
        args = (mode, source, "0") if mode == "packets" else (mode, source)
        assert expected in command(dmiv, *args, success=False), (mode, expected)
    source.write_bytes(ebml_header(b"other") + element(SEGMENT, prefix))
    assert b"document type" in command(dmiv, "probe", source, success=False)
    source.write_bytes(ebml_header(extra=integer(0x4285, 5)) + element(SEGMENT, prefix))
    assert b"read version" in command(dmiv, "probe", source, success=False)
    return len(cases) + 2


def check_sparse(dmiv, root):
    source = root / "sparse.webm"
    hole = 1 << 32
    frame = b"after a 4 GiB Void"
    with source.open("wb") as target:
        target.write(ebml_header(b"webm") + element_header(SEGMENT, None, 8))
        target.write(segment_info() + element(TRACKS, track(1, b"V_VP8")))
        target.write(element_header(0xEC, hole))
        target.seek(hole, 1)
        target.write(cluster(5, block(1, 0, 128, frame)))
    assert source.stat().st_blocks * 512 < 65536
    meta, = command(dmiv, "probe", source)
    assert meta["size_bytes"] == source.stat().st_size
    _, packet = command(dmiv, "packets", source, "0")
    assert packet["offset"] > hole and packet["pts"] == 5_000_000
    with source.open("rb") as stored:
        stored.seek(packet["offset"])
        assert stored.read(packet["size"]) == frame


def check(dmiv, sparse=False):
    with TemporaryDirectory(prefix="DMIV Matroska ") as directory:
        root = Path(directory)
        check_laces(dmiv, root)
        check_wide_clock(dmiv, root)
        invalid = check_errors(dmiv, root)
        if sparse:
            check_sparse(dmiv, root)
    print(f"PASS Matroska/WebM spans, four lace modes, wide clocks and {invalid} malformed inputs"
          + (" with a >4 GiB packet offset" if sparse else ""))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dmiv", type=Path)
    parser.add_argument("--sparse", action="store_true")
    args = parser.parse_args()
    check(args.dmiv.resolve(), args.sparse)
