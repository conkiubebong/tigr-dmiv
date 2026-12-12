# SPDX-License-Identifier: MIT OR Apache-2.0
"""Check MPEG-TS remux framing, clocks, compressed data and publication."""

import argparse
import concurrent.futures
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

from mp4_avc_smoke import PPS, SPS, START, lengths
from mp4_fragments_smoke import NON_SYNC, moof, tfhd, trun
from mp4_packets_smoke import box, movie, u32s
from mpegts_smoke import crc32_mpeg, pes_index, tracks
from remux_mkv_smoke import aac_fixture, fixture, fragment_initialization, sample_entry, tables


TS_PACKET_BYTES = 188
AUD = START + b"\x09\xf0"


def run(*command):
    return subprocess.run([str(part) for part in command], timeout=120, check=True,
                          capture_output=True).stdout


def successful(binary, source, output):
    assert not run(binary, "remux-ts", source, output)


def extract(binary, source, pid, output):
    run(binary, "ts-extract", source, pid, output)
    data = output.read_bytes()
    output.unlink()
    return data


def failed(binary, source, output):
    attempt = subprocess.run([binary, "remux-ts", source, output], capture_output=True, timeout=30)
    assert attempt.returncode != 0 and not attempt.stdout and b"dmiv:" in attempt.stderr, attempt


def transport_layout(data, expected_pid):
    assert len(data) % TS_PACKET_BYTES == 0
    counters = {}
    program_clocks = []
    maps = {0: 0, 4096: 0}
    starts = []
    for at in range(0, len(data), TS_PACKET_BYTES):
        packet = data[at:at + TS_PACKET_BYTES]
        assert packet[0] == 0x47 and not packet[1] & 0x80
        pid = ((packet[1] & 31) << 8) | packet[2]
        start = bool(packet[1] & 64)
        mode = (packet[3] >> 4) & 3
        cc = packet[3] & 15
        assert mode != 0 and packet[3] & 0xc0 == 0
        if mode & 1:
            if pid in counters:
                assert cc == (counters[pid] + 1) % 16
            counters[pid] = cc
        elif pid in counters:
            assert cc == counters[pid]
        if mode & 2:
            end = 5 + packet[4]
            assert end <= TS_PACKET_BYTES and (end == TS_PACKET_BYTES) == (mode == 2)
            if end > 5 and packet[5] & 0x10:
                assert pid == expected_pid and end >= 12 and packet[10] & 0x7e == 0x7e
                pcr = int.from_bytes(packet[6:12], "big")
                assert pcr & 511 == 0
                program_clocks.append(pcr >> 15)
            if end > 5 and packet[5] & 0x40:
                assert start and mode == 3
                starts.append(pid)
        if pid in maps:
            assert mode == 1 and start and packet[4] == 0
            length = 3 + (((packet[6] & 15) << 8) | packet[7])
            section = packet[5:5 + length]
            assert crc32_mpeg(section) == 0
            assert packet[5 + length:] == b"\xff" * (TS_PACKET_BYTES - 5 - length)
            if pid == 4096:
                assert (((section[8] & 31) << 8) | section[9]) == expected_pid
            maps[pid] += 1
    assert maps[0] == maps[4096] >= 1
    assert program_clocks and program_clocks[0] == 0
    assert all(0 < t - s < 9000 for s, t in zip(program_clocks, program_clocks[1:]))
    return starts


def adts_frames(data):
    at = 0
    while at < len(data):
        header = data[at:at + 7]
        assert len(header) == 7 and header[:2] == b"\xff\xf1" and header[2] >> 6 == 1
        rate = (header[2] >> 2) & 15
        channels = ((header[2] & 1) << 2) | (header[3] >> 6)
        length = ((header[3] & 3) << 11) | (header[4] << 3) | (header[5] >> 5)
        assert at + length <= len(data) and length >= 8 and header[6] & 3 == 0
        yield (rate, channels, data[at + 7:at + length])
        at += length


def check_synthetic(binary, directory, exclusive, sparse):
    source, output = directory / "nguồn MPEG.mp4", directory / "đầu ra.ts"
    data = directory / "extracted.bin"
    sps_pps = START + SPS + START + PPS
    original_aud = b"\x09\x10"
    nal_units = [(original_aud, b"\x65\x12\x87"), (b"\x41\x44\x55",), (b"\x65\x33\x22",)]
    for width in (1, 2, 4):
        samples = [lengths(units, width) for units in nal_units]
        blob = fixture(samples, timescale=1000, descriptions=[sample_entry(width)], overrides={
            b"stts": u32s(0, 1, 3, 40),
            b"ctts": u32s(0x01000000, 3, 1, 80, 1, 0xffffffd8, 1, 0xffffffd8),
            b"stss": u32s(0, 2, 1, 3),
        })
        source.write_bytes(blob)
        successful(binary, source, output)
        wire = output.read_bytes()
        assert source.read_bytes() == blob
        assert transport_layout(wire, 256) == [256, 256]
        assert tracks(binary, output) == [{"program": 1, "pid": 256, "stream_type": 27, "codec": "h264"}]
        wanted = (START + original_aud + sps_pps + START + nal_units[0][1]
                  + AUD + START + nal_units[1][0] + AUD + sps_pps + START + nal_units[2][0])
        assert extract(binary, output, 256, data) == wanted
        entries = pes_index(binary, output, 256)
        assert [item["pts_90k"] for item in entries] == [73800, 66600, 70200]
        assert [item["dts_90k"] for item in entries] == [63000, 66600, 70200]
        failed(binary, source, output)
        assert output.read_bytes() == wire
        output.unlink()

    ordinary = lengths([b"\x65initial"], 4)
    fragmented = lengths([b"\x41fragment"], 4)
    header = tfhd(moof=True, size=len(fragmented), sample_flags=NON_SYNC)
    part = moof(header + trun(1, offset=len(moof(header + trun(1, offset=0))) + 8))
    source.write_bytes(box(b"mdat", ordinary) + fragment_initialization(initial=ordinary)
                       + part + box(b"mdat", fragmented))
    successful(binary, source, output)
    assert extract(binary, output, 256, data) == AUD + sps_pps + START + ordinary[4:] + AUD + START + fragmented[4:]
    assert [x["dts_90k"] for x in pes_index(binary, output, 256)] == [63000, 72000]
    output.unlink()

    audio = [b"first", b"\xaa" * 184, b"last" * 70]
    source.write_bytes(aac_fixture(audio, [1024, 2048, 1024], bytes.fromhex("1190"), 48000))
    successful(binary, source, output)
    assert transport_layout(output.read_bytes(), 256) == []
    assert list(adts_frames(extract(binary, output, 256, data))) == [(3, 2, payload) for payload in audio]
    assert [x["pts_90k"] for x in pes_index(binary, output, 256)] == [63000, 68760]
    output.unlink()
    source.write_bytes(aac_fixture(audio, [960] * len(audio), bytes.fromhex("1194"), 48000))
    failed(binary, source, output)
    assert not output.exists()

    if exclusive:
        # The native output has flushed before the invalid second sample.
        large = lengths([b"\x65" + b"q" * (1048576 + 281)], 4)
        source.write_bytes(fixture([large, b"\x00\x00\x00\x40\x65"]))
        failed(binary, source, output)
        assert not output.exists() and not list(directory.glob("*.dmiv-tmp-*"))
        source.write_bytes(fixture([large]))

        def attempt(_):
            return subprocess.run([binary, "remux-ts", source, output], capture_output=True, timeout=30).returncode

        with concurrent.futures.ThreadPoolExecutor(2) as executor:
            assert sorted(executor.map(attempt, range(2))) == [0, 1]
        assert extract(binary, output, 256, data) == AUD + sps_pps + START + large[4:]
        assert not list(directory.glob("*.dmiv-tmp-*"))
        output.unlink()
    else:
        source.write_bytes(fixture([b"\x00\x00\x00\x40\x65"]))
        failed(binary, source, output)
        assert not output.exists()

    if sparse:
        oversized = (1 << 32) + 128
        sample = lengths([b"\x65\x44\x77"], 4)
        with source.open("wb") as out:
            out.write(struct.pack(">I4sQ", 1, b"free", oversized))
            out.seek(oversized)
            out.write(struct.pack(">I4s", 8 + len(sample), b"mdat") + sample)
            out.write(movie(tables([sample], [oversized + 8])))
        successful(binary, source, output)
        assert extract(binary, output, 256, data) == AUD + sps_pps + START + sample[4:]
        output.unlink()


def media_packets(ffprobe, source):
    document = json.loads(run(ffprobe, "-v", "error", "-show_streams", "-show_packets",
                              "-show_data_hash", "sha256", "-of", "json", source))
    return document["streams"], document["packets"]


def sample_hash(ffmpeg, source, selector, codec):
    settings = ["-c:v", "rawvideo", "-pix_fmt", "yuv420p", "-fps_mode", "passthrough"] \
        if codec == "video" else ["-c:a", "pcm_s16le"]
    return run(ffmpeg, "-nostdin", "-v", "error", "-threads", 1, "-i", source, "-map", selector,
               *settings, "-threads", 1, "-f", "hash", "-hash", "sha256", "pipe:1")


def check_external(binary, ffmpeg, ffprobe, directory):
    ff = [ffmpeg, "-nostdin", "-hide_banner", "-v", "error", "-y"]
    cases = [
        ("avc-audio", "libx264", ["-preset", "veryfast", "-g", "12", "-bf", "2", "-x264-params", "aud=1"],
         ["-movflags", "+faststart"], "mp4", 2),
        ("fragmented-hevc", "libx265",
         ["-preset", "ultrafast", "-g", "12", "-bf", "2",
          "-x265-params", "pools=none:frame-threads=1:log-level=error", "-tag:v", "hvc1"],
         ["-movflags", "empty_moov+default_base_moof+frag_keyframe"], "mp4", 1),
        ("movie-avc", "libx264", ["-preset", "ultrafast", "-bf", "0"], [], "mov", 0),
    ]
    for name, encoder, controls, movie_flags, ext, num_audio in cases:
        source = directory / f"{name}.{ext}"
        output = directory / f"{name}.ts"
        reference = directory / f"{name}-reference.ts"
        args = ["-f", "lavfi", "-i", "testsrc2=size=192x112:rate=25"]
        audio_inputs = ["sine=frequency=723:sample_rate=48000", "sine=frequency=1213:sample_rate=44100"]
        for i, frequency in enumerate(audio_inputs[:num_audio]):
            if i == 1:
                args += ["-itsoffset", "0.1"]
            args += ["-f", "lavfi", "-i", frequency]
        args += ["-map", "0:v"]
        for i in range(num_audio):
            args += ["-map", f"{i + 1}:a"]
        run(*ff, *args, "-t", "0.92", "-c:v", encoder, "-threads:v", 1, *controls,
            "-c:a", "aac", *movie_flags, source)
        successful(binary, source, output)
        run(*ff, "-i", source, "-map", "0", "-c", "copy", "-f", "mpegts", reference)
        streams, packets = media_packets(ffprobe, source)
        _, target_packets = media_packets(ffprobe, output)
        assert len(streams) == num_audio + 1
        assert len(tracks(binary, output)) == len(streams)
        assert sample_hash(ffmpeg, source, "0:v:0", "video") == sample_hash(ffmpeg, output, "0:v:0", "video")
        common = None
        for stream in streams:
            index = stream["index"]
            clock = Fraction(stream["time_base"]) * 90000
            packet_sequence = [p for p in packets if p["stream_index"] == index]
            if index == 0:
                extracted = pes_index(binary, output, 256 + index)
            else:
                extracted = [
                    {"pts_90k": p["pts"]} for p in target_packets if p["stream_index"] == index
                ]
            assert len(packet_sequence) == len(extracted), (name, index, len(packet_sequence), len(extracted))
            for source_packet, target_packet in zip(packet_sequence, extracted):
                difference = target_packet["pts_90k"] - round(source_packet["pts"] * clock)
                if common is None:
                    common = difference
                assert abs(difference - common) <= (1 if index == 0 else 2), (name, index, difference, common)
                if index == 0:
                    assert abs(target_packet["dts_90k"] - round(source_packet["dts"] * clock) - common) <= 1
            if index != 0:
                payload = extract(binary, output, 256 + index, directory / "raw.aac")
                hashes = ["SHA256:" + sha256(frame).hexdigest() for _, _, frame in adts_frames(payload)]
                assert hashes == [p["data_hash"] for p in packet_sequence], name
                byte_at = 0
                frame_at = 0
                for group in pes_index(binary, output, 256 + index):
                    first_pts = round(packet_sequence[frame_at]["pts"] * clock)
                    assert abs(group["pts_90k"] - first_pts - common) <= 1
                    end = byte_at + group["size"]
                    frame_at += sum(1 for _ in adts_frames(payload[byte_at:end]))
                    byte_at = end
                assert frame_at == len(packet_sequence) and byte_at == len(payload)
                selector = f"0:a:{index - 1}"
                assert sample_hash(ffmpeg, reference, selector, "audio") == sample_hash(ffmpeg, output, selector, "audio")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--exclusive", action="store_true")
    parser.add_argument("--sparse", action="store_true")
    parser.add_argument("--ffmpeg", type=Path)
    parser.add_argument("--ffprobe", type=Path)
    args = parser.parse_args()
    if bool(args.ffmpeg) != bool(args.ffprobe):
        parser.error("--ffmpeg and --ffprobe must be provided together")
    binary = args.binary.resolve()
    with TemporaryDirectory() as temporary:
        directory = Path(temporary)
        check_synthetic(binary, directory, args.exclusive, args.sparse)
        if args.ffmpeg:
            check_external(binary, args.ffmpeg.resolve(), args.ffprobe.resolve(), directory)
    print("PASS MP4/MOV to TS: packet continuity, PCR, payload, clocks and exclusive publication")


if __name__ == "__main__":
    main()
