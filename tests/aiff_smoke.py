# SPDX-License-Identifier: MIT OR Apache-2.0
"""Verify native AIFF probing and PCM WAVE output against fixtures and FFmpeg."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from g711_smoke import DECODE_SHA, command, output_chunks


def chunk(kind, data):
    return kind + struct.pack(">I", len(data)) + data + bytes(len(data) & 1)


def form(kind, data):
    return b"FORM" + struct.pack(">I", len(data) + 4) + kind + data


def common(rate, channels, depth, frames, compression=None):
    power = rate.bit_length() - 1
    clock = struct.pack(">HQ", 16383 + power, rate << (63 - power))
    payload = struct.pack(">HIH", channels, frames, depth) + clock
    if compression is not None:
        payload += compression + b"\x03raw"
    return chunk(b"COMM", payload)


def snd(samples, offset=0, block=0):
    return chunk(b"SSND", struct.pack(">II", offset, block) + bytes(offset) + samples)


def fixture(clock, channels, depth, frames, samples, *, compression=None, reordered=False, offset=0):
    source = common(clock, channels, depth, frames, compression)
    audio = snd(samples, offset) if frames else b""
    chunks = audio + source if reordered else source + chunk(b"ANNO", b"odd") + audio
    if compression is None:
        return form(b"AIFF", chunks)
    return form(b"AIFC", chunk(b"FVER", bytes.fromhex("a2805140")) + chunks)


def pcm(depth, frames, channels, order, unsigned=False):
    width = (depth + 7) // 8
    full = 1 << depth
    shift = 8 * width - depth
    samples = [(((j * 173509) % full) - full // 2) << shift for j in range(frames * channels)]
    source = b"".join((sample + (128 if unsigned else 0)).to_bytes(width, order, signed=not unsigned)
                      for sample in samples)
    target = b"".join((sample + (128 if width == 1 else 0)).to_bytes(width, "little", signed=width != 1)
                      for sample in samples)
    return source, target


def verify(executable, folder, name, encoded, info, *, expected=None, ffmpeg=None, ffprobe=None):
    clock, channels, depth, frames, codec = info
    src, dst = folder / f"{name}.aiff", folder / f"{name}.wav"
    src.write_bytes(encoded)
    details = json.loads(command(executable, "probe", src).stdout)
    assert details["container"] == "aiff" and details["size_bytes"] == len(encoded), details
    track, = details["tracks"]
    assert (track["sample_rate"], track["channels"], track["sample_depth"],
            track["duration_ticks"], track["codec"]) == info, details
    command(executable, "aiff-decode", src, dst)
    wave = output_chunks(dst.read_bytes())
    payload = wave[b"data"]
    tag, nch, rate, byterate, stride, stored = struct.unpack_from("<HHIIHH", wave[b"fmt "])
    width = (depth + 7) // 8
    assert (nch, rate, stride, byterate, stored, len(payload)) == (
        channels, clock, channels * width, clock * channels * width,
        width * 8, frames * channels * width)
    if tag == 0xfffe:
        assert struct.unpack_from("<HHII", wave[b"fmt "], 16) == (22, depth, 0, 1)
    else:
        assert tag == 1 and stored == depth
    if expected is not None:
        assert payload == expected, name
    if ffmpeg:
        raw = {1: "u8", 2: "s16le", 3: "s24le", 4: "s32le"}[width]
        oracle = command(ffmpeg, "-v", "error", "-i", src, "-map", "0:a:0",
                         "-c:a", "pcm_" + raw, "-f", raw, "-").stdout
        assert payload == oracle, (name, sha256(payload).hexdigest(), sha256(oracle).hexdigest())
    if ffprobe:
        oracle = json.loads(command(ffprobe, "-v", "error", "-select_streams", "a:0", "-show_entries",
                                    "stream=sample_rate,channels,codec_name,duration_ts,time_base",
                                    "-of", "json", src).stdout)
        stream, = oracle["streams"]
        assert (int(stream["sample_rate"]), stream["channels"], stream["codec_name"],
                stream["duration_ts"], stream["time_base"]) == (clock, channels, codec, frames, f"1/{clock}"), (name, stream)


def check_invalid(executable, folder):
    cc = common(8000, 1, 8, 1)
    ss = snd(b"\x80")
    valid = form(b"AIFF", cc + ss)
    unsupported = common(8000, 1, 16, 1, b"ima4")
    truncated_rate = cc[:16] + b"\x7f\xff" + cc[18:]
    variants = (
        valid[:-1], form(b"AIFF", cc), form(b"AIFF", cc + ss + ss),
        form(b"AIFF", cc + cc + ss), form(b"AIFF", truncated_rate + ss),
        form(b"AIFF", cc + chunk(b"SSND", struct.pack(">II", 5, 0) + b"x")),
        form(b"AIFF", common(8000, 1, 8, 2) + ss),
        form(b"AIFC", unsupported + ss),
        form(b"AIFC", chunk(b"FVER", b"\xff" * 4) + common(8000, 1, 8, 1, b"NONE") + ss),
    )
    src, dst = folder / "invalid.aiff", folder / "invalid.wav"
    for bad in variants:
        src.write_bytes(bad)
        assert command(executable, "probe", src, code=None).returncode != 0
        assert command(executable, "aiff-decode", src, dst, code=None).returncode != 0
        assert not dst.exists()
        assert not list(folder.glob(dst.name + ".*"))
    src.write_bytes(valid)
    dst.write_bytes(b"original")
    assert command(executable, "aiff-decode", src, dst, code=None).returncode != 0
    assert dst.read_bytes() == b"original"
    return len(variants)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=lambda p: Path(p).resolve())
    parser.add_argument("--ffmpeg", type=lambda p: Path(p).resolve())
    parser.add_argument("--ffprobe", type=lambda p: Path(p).resolve())
    args = parser.parse_args()
    with TemporaryDirectory(prefix="dmiv-aiff-") as tmp:
        directory = Path(tmp)
        cases = (
            (8, 8000, 1, 7, None, "big", "pcm_s8"),
            (16, 44100, 2, 31, None, "big", "pcm_s16be"),
            (24, 96000, 2, 12001, None, "big", "pcm_s24be"),
            (32, 192000, 1, 23, None, "big", "pcm_s32be"),
            (12, 22050, 2, 33, None, "big", "pcm_s16be"),
            (16, 48000, 2, 43, b"sowt", "little", "pcm_s16le"),
            (16, 48000, 1, 41, b"twos", "big", "pcm_s16be"),
            (8, 8000, 1, 35, b"raw ", "big", "pcm_u8"),
            (24, 48000, 1, 39, b"in24", "big", "pcm_s24be"),
            (32, 48000, 1, 37, b"in32", "big", "pcm_s32be"),
            (24, 48000, 1, 4, None, "big", "pcm_s24be"),
            (24, 48000, 1, 5, None, "big", "pcm_s24be"),
            (24, 48000, 1, 6, None, "big", "pcm_s24be"),
            (24, 48000, 1, 7, None, "big", "pcm_s24be"),
        )
        for i, (depth, clock, channels, frames, compression, order, codec) in enumerate(cases):
            data, expected = pcm(depth, frames, channels, order, compression == b"raw ")
            encoded = fixture(clock, channels, depth, frames, data, compression=compression,
                              reordered=i == 3, offset=3 if i in (0, 2) else 0)
            verify(args.executable, directory, f"pcm-{i}", encoded, (clock, channels, depth, frames, codec),
                   expected=expected, ffmpeg=args.ffmpeg, ffprobe=args.ffprobe)
        laws = (("alaw", b"alaw"), ("mulaw", b"ulaw"))
        for law, tag in laws:
            data = bytes(range(256)) * 129
            encoded = fixture(8000, 1, 16, len(data), data, compression=tag)
            verify(args.executable, directory, law, encoded, (8000, 1, 16, len(data), "pcm_" + law),
                   ffmpeg=args.ffmpeg, ffprobe=args.ffprobe)
            samples = output_chunks((directory / f"{law}.wav").read_bytes())[b"data"]
            assert sha256(samples[:512]).hexdigest() == DECODE_SHA[law]
            assert samples == samples[:512] * 129
        empty = fixture(8000, 2, 16, 0, b"")
        verify(args.executable, directory, "empty", empty, (8000, 2, 16, 0, "pcm_s16be"), expected=b"")
        rejects = check_invalid(args.executable, directory)
    conversions = len(cases) + len(laws) + 1
    print(f"PASS {conversions} AIFF conversions, {rejects} invalid inputs and exclusive output")


if __name__ == "__main__":
    main()
