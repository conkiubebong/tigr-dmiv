"""Check MPEG-TS PSI and MPEG-2 PES extraction with independent fixtures."""

import argparse
import concurrent.futures
import json
from pathlib import Path
import struct
import subprocess
import tempfile


PACKET = 188
VIDEO = 512
AUDIO = 513


def invoke(*command, check=True):
    return subprocess.run([str(part) for part in command], capture_output=True, check=check)


def crc32_mpeg(data):
    remainder = 0xffffffff
    for value in data:
        remainder ^= value << 24
        for _ in range(8):
            remainder = ((remainder << 1) ^ (0x04c11db7 if remainder >> 31 else 0)) & 0xffffffff
    return remainder


def section(table, number, body, current=True, index=0, last=0):
    payload = struct.pack(">HBBB", number, 0xc0 | current, index, last) + body
    header = bytes([table]) + struct.pack(">H", 0xb000 | (len(payload) + 4))
    data = header + payload
    return data + struct.pack(">I", crc32_mpeg(data))


def pat(programs, **options):
    return section(0, 12, b"".join(struct.pack(">HH", program, 0xe000 | pid)
                                    for program, pid in programs), **options)


def pmt(program, streams, descriptors=b""):
    payload = struct.pack(">HH", 0xe000 | streams[0][1], 0xf000 | len(descriptors)) + descriptors
    for stream_type, pid, extra in streams:
        payload += struct.pack(">BHH", stream_type, 0xe000 | pid, 0xf000 | len(extra)) + extra
    return section(2, program, payload)


def packet(pid, cc, payload=b"", *, start=False, discontinuity=False):
    flags = pid | (0x4000 if start else 0)
    prefix = struct.pack(">BH", 0x47, flags)
    if len(payload) == 184:
        assert not discontinuity
        return prefix + bytes([0x10 | cc]) + payload
    assert len(payload) < 184
    length = 183 - len(payload)
    mode = 0x30 if payload else 0x20
    adaptation = bytes([length])
    if length:
        adaptation += bytes([0x80 if discontinuity else 0]) + b"\xff" * (length - 1)
    return prefix + bytes([mode | cc]) + adaptation + payload


def null_packet():
    return packet(8191, 0, b"\xff" * 184)


def timestamp(value, prefix):
    return bytes([
        (prefix << 4) | ((value >> 29) & 14) | 1,
        (value >> 22) & 255,
        ((value >> 14) & 254) | 1,
        (value >> 7) & 255,
        ((value << 1) & 254) | 1,
    ])


def pes(payload, stream=0xe0, *, bounded=True, timing=b"", mode=0, padding=0):
    extra = timing + b"\xff" * padding
    length = 3 + len(extra) + len(payload) if bounded else 0
    header = b"\x00\x00\x01" + struct.pack(">BHBBB", stream, length, 0x80, mode << 6, len(extra))
    return header + extra + payload


def tracks(binary, source, program=None):
    command = [binary, "ts-tracks", source]
    if program is not None:
        command.append(program)
    return [json.loads(line) for line in invoke(*command).stdout.splitlines()]


def expected_track(program, pid, stream_type, codec):
    return {"program": program, "pid": pid, "stream_type": stream_type, "codec": codec}


def pes_index(binary, source, pid):
    return [json.loads(line) for line in invoke(binary, "ts-pes", source, pid).stdout.splitlines()]


def assert_failure(binary, scratch, name, content, *, command="ts-extract", option=VIDEO):
    source = scratch / (name + ".ts")
    target = scratch / (name + ".es")
    source.write_bytes(content)
    arguments = [binary, command, source, option]
    if command == "ts-extract":
        arguments.append(target)
    proc = invoke(*arguments, check=False)
    assert proc.returncode != 0, (name, proc.stdout)
    assert b"dmiv:" in proc.stderr, (name, proc.stderr)
    assert not target.exists(), name


def synthetic(binary, scratch, streaming):
    descriptor = bytes([0x80, 180]) + bytes(range(180))
    future = pat([(70, 200)], current=False)
    initial = pat([(0, 16), (41, 100)], index=0, last=1)
    other = pat([(84, 101)], index=1, last=1)
    program_map = pmt(41, [(27, VIDEO, b""), (15, AUDIO, descriptor)], descriptor)
    program2 = pmt(84, [(36, 620, b""), (6, 621, b"")])
    p0 = packet(0, 14, b"\x00" + future[:9], start=True)
    p1 = packet(0, 15, bytes([len(future) - 9]) + future[9:] + initial + other, start=True)
    # A short private section precedes the PMT on the same PID.
    p2 = packet(100, 9, b"\x00\x80\x30\x03abc" + program_map[:175], start=True)
    p3 = packet(100, 10, program_map[175:359])
    p4 = packet(100, 11, program_map[359:])
    tables = p0 + null_packet() + p1 + p2 + p3 + p4 + packet(101, 3, b"\x00" + program2, start=True)

    first = bytes((i * 13 + 7) % 256 for i in range(432))
    second = b"\x00\x00\x00\x01\x65" + bytes(range(1, 95))
    audio = b"\xff\xf1" + bytes(range(77))
    dt = timestamp((1 << 33) - 9, 3) + timestamp((1 << 33) - 10, 1)
    es = pes(first, timing=dt, mode=3, padding=245)
    sizes = [3, 5, 7, 175, 183, 184, len(es) - 557]
    assert 0 < sizes[-1] <= 184
    records = []
    at = 0
    for index, size in enumerate(sizes):
        records.append(packet(VIDEO, (14 + index) % 16, es[at:at + size], start=index == 0))
        at += size
    third = packet(VIDEO, 9, pes(second, bounded=False), start=True)
    a0 = packet(AUDIO, 3, pes(audio, 0xc0, timing=timestamp(1, 2), mode=2), start=True)
    lead = packet(VIDEO, 13, b"tail from the previous capture")
    adaptation = packet(VIDEO, 15)
    restart = packet(VIDEO, 4, discontinuity=True)
    source = scratch / "split.ts"
    prefix = tables + lead + records[0] + records[1] + adaptation + records[1] + a0
    capture = prefix + b"".join(records[2:]) + restart + third
    source.write_bytes(capture)

    expected = [expected_track(41, VIDEO, 27, "h264"), expected_track(41, AUDIO, 15, "aac-adts")]
    assert tracks(binary, source) == expected
    assert tracks(binary, source, 41) == expected
    assert tracks(binary, source, 84) == [expected_track(84, 620, 36, "hevc"),
                                           expected_track(84, 621, 6, "unknown")]
    clock_rows = [
        {"pid": VIDEO, "offset": len(tables + lead), "size": len(first),
         "pts_90k": (1 << 33) - 9, "dts_90k": (1 << 33) - 10},
        {"pid": VIDEO, "offset": len(capture) - PACKET, "size": len(second),
         "pts_90k": None, "dts_90k": None},
    ]
    assert pes_index(binary, source, VIDEO) == clock_rows
    assert pes_index(binary, source, AUDIO) == [
        {"pid": AUDIO, "offset": len(prefix) - PACKET, "size": len(audio), "pts_90k": 1, "dts_90k": None},
    ]
    for pid, expected_bytes in ((VIDEO, first + second), (AUDIO, audio)):
        target = scratch / f"output-{pid}.es"
        invoke(binary, "ts-extract", source, pid, target)
        assert target.read_bytes() == expected_bytes
        assert invoke(binary, "ts-extract", source, pid, target, check=False).returncode != 0
        assert target.read_bytes() == expected_bytes

    packets = [capture[at:at + PACKET] for at in range(0, len(capture), PACKET)]
    for stride in (192, 204):
        wrapped = scratch / f"wrapped-{stride}.ts"
        if stride == 192:
            wrapped.write_bytes(b"".join(struct.pack(">I", i * 300) + body for i, body in enumerate(packets)))
        else:
            wrapped.write_bytes(b"".join(body + b"\xcc" * 16 for body in packets))
        output = scratch / f"wrapped-{stride}.es"
        assert tracks(binary, wrapped, 41) == expected
        wrapped_rows = [
            dict(row, offset=row["offset"] // PACKET * stride + (4 if stride == 192 else 0))
            for row in clock_rows
        ]
        assert pes_index(binary, wrapped, VIDEO) == wrapped_rows
        invoke(binary, "ts-extract", wrapped, VIDEO, output)
        assert output.read_bytes() == first + second

    damaged_crc = bytearray(tables)
    damaged_crc[PACKET - 1] ^= 1
    assert_failure(binary, scratch, "crc", bytes(damaged_crc), command="ts-tracks", option=41)
    assert_failure(binary, scratch, "skipprogram", capture, command="ts-tracks", option=85)
    assert_failure(binary, scratch, "malformed-pmt", tables[:3 * PACKET] + packet(
        100, 0, b"\0" + pmt(41, [(27, VIDEO, b""), (15, VIDEO, b"")]), start=True),
        command="ts-tracks", option=41)
    assert_failure(binary, scratch, "invalid-transport-length", capture[:-1])
    assert_failure(binary, scratch, "missing-pid", capture, option=700)
    assert_failure(binary, scratch, "bad-pid", capture, option=8191)
    assert_failure(binary, scratch, "truncated-header", tables + records[0] + records[1])
    assert_failure(binary, scratch, "truncated-pes", prefix + b"".join(records[2:-1]))
    assert_failure(binary, scratch, "late-gap", prefix + b"".join(records[2:-2]) + records[-1])
    assert_failure(binary, scratch, "clock-gap", prefix + b"".join(records[2:-2]) + records[-1], command="ts-pes")
    assert_failure(binary, scratch, "late-sync", capture + b"\x00" * PACKET)
    assert_failure(binary, scratch, "duplicate-twice", prefix + records[1] + b"".join(records[2:]))
    invalid_dup = bytearray(records[1])
    invalid_dup[-1] ^= 1
    assert_failure(binary, scratch, "mismatched-duplicate", tables + records[0] + records[1] + bytes(invalid_dup))
    for name, byte_index, value in (("bad-adapt", 4, 184), ("reserved", 3, 0), ("tei", 1, 0x80),
                                    ("scrambled", 3, third[3] | 0x80)):
        damaged = bytearray(third)
        damaged[byte_index] = (damaged[byte_index] | value) if name == "tei" else value
        assert_failure(binary, scratch, name, tables + bytes(damaged))
    assert_failure(binary, scratch, "packet-overrun", tables + packet(
        VIDEO, 0, pes(b"\x00") + b"\x01", start=True))
    assert_failure(binary, scratch, "bad-pts", tables + packet(
        VIDEO, 0, pes(b"\x00", timing=b"\x20\x01\x00\x01\x00", mode=2), start=True))
    assert_failure(binary, scratch, "middle-discontinuity", tables + records[0] + restart + records[1])

    if streaming:
        crossing = scratch / "pages.ts"
        # Put the first split PES header on the last packet of an input page.
        crossing.write_bytes(null_packet() * 4095 + records[0] + b"".join(records) + null_packet() * 5000)
        out = scratch / "race.es"

        def run():
            return invoke(binary, "ts-extract", crossing, VIDEO, out, check=False).returncode

        with concurrent.futures.ThreadPoolExecutor(2) as executor:
            assert sorted(executor.map(lambda _: run(), range(2))) == [0, 1]
        assert out.read_bytes() == first
        assert not [p for p in scratch.iterdir() if p.name.startswith("race.es.")]


def ffmpeg_cases(binary, ffmpeg, ffprobe, scratch):
    cases = [
        ("h264", "libx264", ["-preset", "veryfast", "-g", "12", "-bf", "2"], 27),
        ("hevc", "libx265", ["-preset", "ultrafast", "-x265-params", "pools=none:frame-threads=1:log-level=error"], 36),
    ]
    base = [ffmpeg, "-nostdin", "-hide_banner", "-v", "error", "-y"]
    for codec, encoder, controls, stream_type in cases:
        source = scratch / f"{codec}.ts"
        invoke(*base, "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=25",
               "-f", "lavfi", "-i", "sine=frequency=763:sample_rate=48000", "-t", "0.88",
               "-map", "0:v", "-map", "1:a", "-c:v", encoder, "-threads:v", 1, *controls,
               "-c:a", "aac", "-b:a", "96k", "-mpegts_service_id", 61, "-streamid", "0:512",
               "-streamid", "1:513", "-f", "mpegts", source)
        assert tracks(binary, source) == [expected_track(61, VIDEO, stream_type, codec),
                                          expected_track(61, AUDIO, 15, "aac-adts")]
        if ffprobe is not None:
            reference = json.loads(invoke(ffprobe, "-v", "error", "-select_streams", "v",
                                          "-show_packets", "-show_entries", "packet=pos,pts,dts,size",
                                          "-of", "json", source).stdout)["packets"]
            observed = pes_index(binary, source, VIDEO)
            assert len(observed) == len(reference), (codec, observed, reference)
            for row, packet in zip(observed, reference):
                assert row["offset"] == int(packet["pos"]) and row["size"] == int(packet["size"])
                assert row["pts_90k"] == int(packet["pts"])
                inferred_dts = row["pts_90k"] if row["dts_90k"] is None else row["dts_90k"]
                assert inferred_dts == int(packet["dts"])
        for pid, format_name in ((VIDEO, codec), (AUDIO, "adts")):
            actual = scratch / f"{codec}-{pid}.raw"
            invoke(binary, "ts-extract", source, pid, actual)
            expected = invoke(*base, "-i", source, "-map", f"0:i:{pid}", "-c", "copy",
                              "-f", format_name, "pipe:1").stdout
            assert actual.read_bytes() == expected, (codec, pid, len(expected), actual.stat().st_size)
            # Decode the original container and extracted elementary data with
            # the same FFmpeg conversion, including delayed video pictures.
            decoder = ["-f", codec, "-i", actual] if pid == VIDEO else ["-f", "aac", "-i", actual]
            output = ["-pix_fmt", "yuv420p", "-f", "rawvideo"] if pid == VIDEO else ["-f", "s16le"]
            decoded = invoke(*base, *decoder, *output, "pipe:1").stdout
            reference = invoke(*base, "-i", source, "-map", f"0:i:{pid}", *output, "pipe:1").stdout
            assert decoded == reference and decoded, (codec, pid)

    baseline = scratch / "cavlc.ts"
    invoke(*base, "-f", "lavfi", "-i", "testsrc2=size=96x64:rate=25", "-frames:v", "9",
           "-c:v", "libx264", "-threads:v", 1, "-preset", "ultrafast", "-profile:v", "baseline",
           "-bf", "0", "-streamid", "0:512", "-f", "mpegts", baseline)
    substream = scratch / "cavlc.h264"
    result = scratch / "cavlc.y4m"
    invoke(binary, "ts-extract", baseline, VIDEO, substream)
    invoke(binary, "h264-decode", substream, result, 25, 1)
    actual = invoke(*base, "-i", result, "-pix_fmt", "yuv420p", "-f", "rawvideo", "pipe:1").stdout
    expected = invoke(*base, "-i", baseline, "-pix_fmt", "yuv420p", "-f", "rawvideo", "pipe:1").stdout
    assert actual == expected and len(actual) == 9 * 96 * 64 * 3 // 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--ffmpeg", type=Path)
    parser.add_argument("--ffprobe", type=Path)
    parser.add_argument("--streaming", action="store_true")
    args = parser.parse_args()
    binary = args.binary.resolve()
    with tempfile.TemporaryDirectory() as directory:
        scratch = Path(directory)
        synthetic(binary, scratch, args.streaming)
        if args.ffmpeg:
            ffmpeg_cases(binary, args.ffmpeg.resolve(), args.ffprobe.resolve() if args.ffprobe else None, scratch)
    print("PASS MPEG-TS program maps, PES split headers, continuity, payload bytes and publication")


if __name__ == "__main__":
    main()
