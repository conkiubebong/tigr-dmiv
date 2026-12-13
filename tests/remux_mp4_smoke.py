# SPDX-License-Identifier: MIT OR Apache-2.0
"""Check TS-to-MP4 sample tables, timeline, decoder parity and publication."""

import argparse
import concurrent.futures
import json
import subprocess
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

from mp4_avc_smoke import START, lengths
from mpegts_smoke import AUDIO, PACKET, VIDEO, packet, pat, pes, pmt, timestamp

SPS = bytes.fromhex("6764000bacd9430fb011000003000100000300320f142996")
PPS = bytes.fromhex("68ef8fcb")
WRAP = 1 << 33
IDR = b"\x65\xb8\x80"
SLICE = b"\x41\xb8\x80"


def run(*command, check=True):
    return subprocess.run([str(part) for part in command], check=check, timeout=120, capture_output=True)


def adts(data, rate=3, channels=2):
    size = len(data) + 7
    return bytes((255, 0xf1, 0x40 | (rate << 2) | (channels >> 2),
                  ((channels & 3) << 6) | (size >> 11), (size >> 3) & 255,
                  ((size & 7) << 5) | 31, 252)) + data


def transport_unit(pid, counter, body, start=True):
    packets = []
    for at in range(0, len(body), 184):
        packets.append(packet(pid, counter, body[at:at + 184], start=start and at == 0))
        counter = (counter + 1) % 16
    return b"".join(packets), counter


def tables():
    program1 = pmt(41, [(27, VIDEO, b""), (15, AUDIO, b"")])
    program2 = pmt(84, [(15, 620, b"")])
    return (packet(0, 0, b"\x00" + pat([(41, 100), (84, 101)]), start=True)
            + packet(100, 0, b"\x00" + program1, start=True)
            + packet(101, 0, b"\x00" + program2, start=True))


def video_unit(payload, pts, dts, counter):
    complete = pes(payload, bounded=False,
                   timing=timestamp(pts % WRAP, 3) + timestamp(dts % WRAP, 1), mode=3)
    return transport_unit(VIDEO, counter, complete)


def audio_unit(payload, pts, counter, pid=AUDIO):
    complete = pes(payload, 0xc0, timing=timestamp(pts % WRAP, 2), mode=2)
    return transport_unit(pid, counter, complete)


def packet_rows(binary, target, track):
    result = run(binary, "packets", target, track)
    rows = [json.loads(row) for row in result.stdout.splitlines()]
    return rows[0], rows[1], rows[2:]


def sample_bytes(data, row):
    return data[row["offset"]:row["offset"] + row["size"]]


def check_synthetic(binary, directory, exclusive):
    source = directory / "nguồn 33 bit.ts"
    target = directory / "đầu ra.mp4"
    a0, ac = audio_unit(adts(b"one") + adts(b"two"), WRAP - 8000, 0)
    a1, _ = audio_unit(adts(b"three"), WRAP - 4160, ac)
    alternate, _ = audio_unit(adts(b"alternate", rate=4), WRAP, 0, 620)
    v0, cc = video_unit(START + SPS + START + PPS + START + IDR, WRAP - 3600, WRAP - 7200, 0)
    v1, cc = video_unit(START + SLICE, WRAP + 3600, WRAP - 3600, cc)
    v2, _ = video_unit(START + SLICE, WRAP - 900, WRAP, cc)
    blob = tables() + a0 + v0 + a1 + v1 + alternate + v2
    source.write_bytes(blob)
    run(binary, "remux-mp4", source, target)
    original = target.read_bytes()
    assert source.read_bytes() == blob
    assert original[4:8] == b"ftyp" and original[32:36] == b"mdat"
    movie = 28 + int.from_bytes(original[36:44], "big")
    assert original[movie + 4:movie + 8] == b"moov"
    assert movie + int.from_bytes(original[movie:movie + 4], "big") == len(original)
    info, desc, frames = packet_rows(binary, target, 0)
    assert info["timescale"] == 90000 and desc["format"] == int.from_bytes(b"avc1", "big")
    assert [row["dts"] for row in frames] == [0, 3600, 7200]
    assert [row["pts"] for row in frames] == [3600, 10800, 6300]
    assert [row["duration"] for row in frames] == [3600, 3600, 3600]
    assert [row["sync"] for row in frames] == [True, False, False]
    assert [sample_bytes(original, row) for row in frames] == [lengths([nal], 4) for nal in (IDR, SLICE, SLICE)]
    info, desc, frames = packet_rows(binary, target, 1)
    assert info["timescale"] == 48000 and desc["format"] == int.from_bytes(b"mp4a", "big")
    assert [row["dts"] for row in frames] == [0, 1024, 2048]
    assert [sample_bytes(original, row) for row in frames] == [b"one", b"two", b"three"]
    failed = run(binary, "remux-mp4", source, target, check=False)
    assert failed.returncode != 0 and target.read_bytes() == original
    target.unlink()
    for first, last in ((b"\0" * 4, b""), (b"", b"\x99" * 16)):
        wrapped = b"".join(first + blob[i:i + PACKET] + last for i in range(0, len(blob), PACKET))
        source.write_bytes(wrapped)
        run(binary, "remux-mp4", source, target, "--program", 41)
        assert target.read_bytes() == original
        target.unlink()
    source.write_bytes(blob)
    run(binary, "remux-mp4", source, target, "--program", 84)
    info, _, frames = packet_rows(binary, target, 0)
    assert info["timescale"] == 44100 and sample_bytes(target.read_bytes(), frames[0]) == b"alternate"
    target.unlink()
    bad = [
        (tables() + a0 + v0 + a1 + v2, (), b"continuity"),
        (tables() + v0 + a0 + audio_unit(adts(b"change", rate=4), 0, ac)[0], (), b"configuration changed"),
        (tables() + v0 + a0 + audio_unit(adts(b"short")[:-2], 0, ac)[0], (), b"ADTS frame exceeds"),
        (tables() + a0 + v0 + packet(VIDEO, 5, discontinuity=True), (), b"clock epochs"),
        (blob, ("--program", 65536), b"program must be"),
        (blob, ("--program", 4321), b"program"),
    ]
    if exclusive:
        large, lc = video_unit(START + SPS + START + PPS + START + IDR + b"q" * 1064960, 3600, 0, 0)
        malformed, _ = video_unit(START + b"\xe5\xb8\x80", 7200, 3600, lc)
        bad.append((tables() + a0 + large + malformed, (), b"AVC NAL header"))
    for content, options, error in bad:
        source.write_bytes(content)
        result = run(binary, "remux-mp4", source, target, *options, check=False)
        assert result.returncode == 1 and error in result.stderr and not target.exists(), result
        assert not list(directory.glob("*.dmiv-tmp-*"))
    if exclusive:
        source.write_bytes(blob)

        def compete(_):
            return run(binary, "remux-mp4", source, target, check=False).returncode

        with concurrent.futures.ThreadPoolExecutor(2) as workers:
            assert sorted(workers.map(compete, range(2))) == [0, 1]
        assert target.read_bytes() == original and not list(directory.glob("*.dmiv-tmp-*"))


def ff_packets(ffprobe, source, selector):
    document = json.loads(run(ffprobe, "-v", "error", "-select_streams", selector,
                              "-show_entries", "stream=time_base,codec_name,width,height,pix_fmt:packet=dts,pts",
                              "-of", "json", source).stdout)
    stream = document["streams"][0]
    timebase = Fraction(stream.pop("time_base"))
    packets = [(int(row["dts"]) * timebase, int(row["pts"]) * timebase) for row in document["packets"]]
    return stream, packets, timebase


def decode_hash(ffmpeg, source, selector, video):
    settings = ["-c:v", "rawvideo", "-fps_mode", "passthrough"] if video else ["-c:a", "pcm_s16le"]
    return run(ffmpeg, "-nostdin", "-v", "error", "-threads", 1, "-i", source, "-map", selector,
               *settings, "-threads", 1, "-f", "hash", "-hash", "sha256", "pipe:1").stdout


def check_real(binary, ffmpeg, ffprobe, directory):
    ff = [ffmpeg, "-nostdin", "-v", "error"]
    cases = (
        ("avc", "libx264", 44100, ["-preset", "veryfast", "-sc_threshold", "0", "-x264-params", "slices=2"]),
        ("hevc10", "libx265", 48000, ["-preset", "ultrafast", "-pix_fmt", "yuv420p10le",
          "-x265-params", "pools=none:frame-threads=1:log-level=error:open-gop=1"]),
    )
    for name, codec, rate, encoder in cases:
        source, target = (directory / f"{name}.{ext}" for ext in ("ts", "mp4"))
        run(*ff, "-f", "lavfi", "-i", "testsrc2=size=190x110:rate=25",
            "-f", "lavfi", "-i", f"sine=frequency=971:sample_rate={rate}", "-t", 2.28,
            "-map", "0:v", "-map", "1:a", "-c:v", codec, "-threads:v", 1, "-g", 12, "-bf", 2,
            *encoder, "-c:a", "aac", "-f", "mpegts", source)
        run(binary, "remux-mp4", source, target)
        common = None
        for selector in ("a:0", "v:0"):
            meta, before, src_tick = ff_packets(ffprobe, source, selector)
            other, after, dst_tick = ff_packets(ffprobe, target, selector)
            assert meta == other and len(before) == len(after) and before, (name, selector, meta, other)
            if common is None:
                common = before[0][0] - after[0][0]
            assert all(abs(start - stop - common) <= 2 * max(src_tick, dst_tick)
                       for src, dst in zip(before, after, strict=True)
                       for start, stop in zip(src, dst, strict=True)), (name, selector)
            assert decode_hash(ffmpeg, source, f"0:{selector}", selector.startswith("v")) == decode_hash(
                ffmpeg, target, f"0:{selector}", selector.startswith("v"))
        relocated = directory / f"{name}-faststart.mp4"
        run(binary, "faststart", target, relocated)
        assert decode_hash(ffmpeg, relocated, "0:v:0", True) == decode_hash(ffmpeg, target, "0:v:0", True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--exclusive", action="store_true")
    parser.add_argument("--ffmpeg", type=Path)
    parser.add_argument("--ffprobe", type=Path)
    args = parser.parse_args()
    if bool(args.ffmpeg) != bool(args.ffprobe):
        parser.error("provide both --ffmpeg and --ffprobe")
    with TemporaryDirectory() as folder:
        directory = Path(folder)
        check_synthetic(args.binary.resolve(), directory, args.exclusive)
        if args.ffmpeg:
            check_real(args.binary.resolve(), args.ffmpeg.resolve(), args.ffprobe.resolve(), directory)
    print("PASS TS-to-MP4 sample tables, 33-bit clocks, coded bytes and publication")


if __name__ == "__main__":
    main()
