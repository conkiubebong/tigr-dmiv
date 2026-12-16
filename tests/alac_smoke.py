# SPDX-License-Identifier: MIT OR Apache-2.0
"""Independent ALAC packet fixtures and optional FFmpeg cross-checks."""

import argparse
from pathlib import Path
import random
import struct
import subprocess
import tempfile


def u32(*values):
    return struct.pack(">" + "I" * len(values), *values)


def box(kind, payload):
    return u32(8 + len(payload)) + kind + payload


def movie(packet, depth, channels, frames, *, nested=False, offset=8, codec=b"alac"):
    rate = 48000
    cookie = struct.pack(">IBBBBBBHIII", frames, 0, depth, 40, 10, 14,
                         channels, 255, 0, 0, rate)
    config = box(b"alac", u32(0) + cookie)
    extension = box(b"wave", config) if nested else config
    entry = b"\0" * 6 + struct.pack(">HH", 1, int(nested)) + b"\0" * 6
    entry += struct.pack(">HHHHI", channels, depth, 0, 0, rate << 16)
    if nested:
        entry += b"\0" * 16
    descriptions = box(b"stsd", u32(0, 1) + box(codec, entry + extension))
    sizes = box(b"stsz", u32(0, len(packet), 1)) if packet else box(b"stsz", u32(0, 0, 1, 0))
    tables = descriptions + sizes + box(b"stts", u32(0, 1, 1, frames))
    tables += box(b"stsc", u32(0, 1, 1, 1, 1)) + box(b"stco", u32(0, 1, offset))
    refs = box(b"dinf", box(b"dref", u32(0, 1) + box(b"url ", u32(1))))
    header = box(b"mdhd", u32(0, 0, 0, rate, frames, 0))
    handler = box(b"hdlr", u32(0, 0) + b"soun" + b"\0" * 12)
    media = header + handler + box(b"minf", refs + box(b"stbl", tables))
    return box(b"mdat", packet) + box(b"moov", box(b"trak", box(b"mdia", media)))


def fields_to_bytes(fields):
    code = "".join(f"{value & ((1 << width) - 1):0{width}b}" for value, width in fields)
    code += "0" * (-len(code) % 8)
    return int(code, 2).to_bytes(len(code) // 8, "big")


def verbatim(samples, channels, depth, *, explicit=True, end=True):
    count = len(samples) // channels
    fields = [(channels - 1, 3), (0, 16), (int(explicit), 1), (0, 2), (1, 1)]
    if explicit:
        fields.append((count, 32))
    fields.extend((sample, depth) for sample in samples)
    if end:
        fields.append((7, 3))
    return fields_to_bytes(fields)


def silence(count, *, run=None):
    fields = [(0, 3), (0, 16), (1, 1), (0, 2), (0, 1), (count, 32)]
    fields += [(0, 16), (0, 4), (1, 4), (4, 3), (0, 5)]
    # Residual zero followed by an escaped zero run.
    fields += [(0, 1), (511, 9), (count - 1 if run is None else run, 16), (7, 3)]
    return fields_to_bytes(fields)


def wave_pcm(data):
    assert data[:4] == b"RIFF" and data[8:12] == b"WAVE"
    assert struct.unpack_from("<I", data, 4)[0] == len(data) - 8
    at = 12
    fmt = None
    payload = None
    while at < len(data):
        name, size = struct.unpack_from("<4sI", data, at)
        end = at + 8 + size
        assert end <= len(data)
        if name == b"fmt ":
            fmt = data[at + 8:end]
        if name == b"data":
            payload = data[at + 8:end]
        at = end + (size & 1)
    assert at == len(data) and fmt is not None and payload is not None
    return fmt, payload


def pack_pcm(samples, depth):
    width = (depth + 7) // 8
    return b"".join((x << (width * 8 - depth)).to_bytes(width, "little", signed=True)
                    for x in samples)


def run_cli(executable, source, output, track=0, *, valid=True):
    result = subprocess.run([executable, "alac-decode", str(source), str(track), str(output)],
                            capture_output=True)
    if valid:
        assert result.returncode == 0, result.stderr
    else:
        assert result.returncode == 1 and result.stderr.startswith(b"dmiv: "), result


def independent_cases(root, executable):
    for depth, channels, samples in [
        (16, 1, [123, -32768, 32767]),
        (20, 1, [0, -1, 524287]),
        (24, 2, [1, -2, -8388608, 8388607, 329, -333]),
        (32, 2, [2147483647, -2147483648, 29, -1]),
    ]:
        frames = len(samples) // channels
        source = root / f"verbatim-{depth}.m4a"
        target = root / f"verbatim-{depth}.wav"
        packet = verbatim(samples, channels, depth, explicit=depth != 24)
        source.write_bytes(movie(packet, depth, channels, frames, nested=depth == 24))
        run_cli(executable, source, target)
        fmt, payload = wave_pcm(target.read_bytes())
        assert struct.unpack_from("<HI", fmt, 2) == (channels, 48000)
        if depth > 16:
            assert struct.unpack_from("<H", fmt, 18)[0] == depth
        assert payload == pack_pcm(samples, depth)
        old = target.read_bytes()
        run_cli(executable, source, target, valid=False)
        assert target.read_bytes() == old

    source = root / "zero-run.m4a"
    target = root / "zero-run.wav"
    source.write_bytes(movie(silence(2048), 16, 1, 2048))
    run_cli(executable, source, target)
    assert wave_pcm(target.read_bytes())[1] == bytes(4096)

    packet = verbatim([123, 456], 1, 16)
    malformed = [
        movie(silence(4, run=4), 16, 1, 4),
        movie(verbatim([123], 1, 16, end=False), 16, 1, 1),
        movie(packet[:-1], 16, 1, 2),
        movie(packet + b"\0", 16, 1, 2),
        movie(packet, 16, 1, 1),
        movie(packet, 16, 1, 2, codec=b"mp4a"),
        movie(packet, 16, 2, 2),
        movie(packet, 16, 1, 2, offset=7),
        movie(packet, 16, 1, 2)[:-1],
        movie(b"", 16, 1, 2),
    ]
    missing = root / "missing.wav"
    for i, bad in enumerate(malformed):
        source = root / f"invalid-{i}.m4a"
        source.write_bytes(bad)
        run_cli(executable, source, missing, valid=False)
        assert not missing.exists()
    run_cli(executable, root / "zero-run.m4a", missing, track=1, valid=False)
    assert not missing.exists()


def ffmpeg_cases(root, executable, ffmpeg):
    rng = random.Random(10478)
    for name, channels, layout, depth, frames, fragmented in [
        ("mono", 1, "mono", 16, 6173, False),
        ("stereo24", 2, "stereo", 24, 9001, False),
        ("surround", 6, "5.1", 16, 8703, False),
        ("wide", 8, "7.1(wide)", 16, 6173, False),
        ("fragmented", 2, "stereo", 16, 6161, True),
    ]:
        samples = []
        for i in range(frames):
            for channel in range(channels):
                if i < 4096:
                    value = (i * (channel + 3) + i // 16 * channel) % 13001 - 6500
                    samples.append(value << (depth - 16))
                else:
                    samples.append(rng.randrange(-(1 << (depth - 1)), 1 << (depth - 1)))
        expected = pack_pcm(samples, depth)
        raw = root / f"{name}.pcm"
        source = root / (f"{name}.mov" if name == "stereo24" else f"{name}.mp4")
        target = root / f"{name}.wav"
        raw.write_bytes(expected)
        fmt = f"s{depth}le"
        ff = [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error"]
        options = ["-movflags", "+frag_keyframe+empty_moov", "-frag_duration", "70000"] if fragmented else []
        subprocess.run(ff + ["-f", fmt, "-ar", "48000", "-ch_layout", layout, "-i", str(raw),
                             "-c:a", "alac", "-sample_fmt", "s16p" if depth == 16 else "s32p"]
                       + options + [str(source)], check=True)
        oracle = subprocess.check_output(ff + ["-i", str(source), "-f", fmt,
                                             "-c:a", f"pcm_{fmt}", "-"])
        run_cli(executable, source, target)
        assert wave_pcm(target.read_bytes())[1] == oracle == expected, name


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=lambda x: str(Path(x).resolve()))
    parser.add_argument("--ffmpeg")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="dmiv-alac-") as directory:
        root = Path(directory)
        independent_cases(root, args.executable)
        if args.ffmpeg:
            ffmpeg_cases(root, args.executable, args.ffmpeg)
    print("PASS ALAC CLI, PCM depths, zero runs, nested cookie and malformed packets"
          + (", FFmpeg and fragmented MP4" if args.ffmpeg else ""))


if __name__ == "__main__":
    main()
