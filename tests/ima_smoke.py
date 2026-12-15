# SPDX-License-Identifier: MIT OR Apache-2.0
"""Check DVI IMA ADPCM block ordering, PCM bytes and WAVE metadata."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import random
import struct
import subprocess
import tempfile

from g711_smoke import chunk, output_chunks

STEPS = (
    7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37,
    41, 45, 50, 55, 60, 66, 73, 80, 88, 97, 107, 118, 130, 143, 157, 173,
    190, 209, 230, 253, 279, 307, 337, 371, 408, 449, 494, 544, 598, 658,
    724, 796, 876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066,
    2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358, 5894,
    6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899, 15289,
    16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767,
)
GROWTH = {
    2: (-1, 2),
    3: (-1, -1, 1, 2),
    4: (-1, -1, -1, -1, 2, 4, 6, 8),
    5: (-1,) * 8 + (1, 2, 4, 6, 8, 10, 13, 16),
}
GROUP_BYTES = {2: 4, 3: 12, 4: 4, 5: 20}
RATE = 22050


def command(*args, code=0):
    result = subprocess.run(args, capture_output=True, timeout=90)
    if code is not None:
        assert result.returncode == code, (args, result.returncode, result.stderr)
    return result


def fmt(bits, channels, groups, mask=None):
    align = channels * (4 + groups * GROUP_BYTES[bits])
    frames = 1 + groups * (GROUP_BYTES[bits] * 8 // bits)
    body = struct.pack("<HHIIHHHH", 17 if mask is None else 0xfffe, channels, RATE,
                       RATE * align // frames, align, bits, 2 if mask is None else 22, frames)
    if mask is not None:
        body += struct.pack("<II", mask, 17) + bytes.fromhex("00001000800000aa00389b71")
    return body


def wave(bits, channels, groups, payload, *, declared=None, rf64=False, mask=None):
    format_part = chunk(b"fmt ", fmt(bits, channels, groups, mask))
    fact = b"" if declared is None else chunk(b"fact", struct.pack("<I", declared))
    body = b"WAVE" + chunk(b"JUNK", b"abc") + format_part + fact
    body += chunk(b"data", payload, 0xffffffff if rf64 else None)
    if not rf64:
        return chunk(b"RIFF", body)
    ds64 = struct.pack("<QQQI", len(body) + 36, len(payload), declared or 0, 0)
    return b"RF64" + b"\xff" * 4 + body[:4] + chunk(b"ds64", ds64) + body[4:]


def block(bits, channels, groups, rng):
    bpc = GROUP_BYTES[bits]
    header = bytearray()
    rows = []
    values = []
    for lane in range(channels):
        sample = rng.randrange(-32768, 32768)
        index = rng.randrange(89)
        header.extend(struct.pack("<hBB", sample, index, 17 if lane == 0 else 0))
        values.append([sample])
        lane_bytes = bytearray()
        for _ in range(groups):
            word = rng.getrandbits(8 * bpc)
            lane_bytes.extend(word.to_bytes(bpc, "little"))
            for pos in range(0, 8 * bpc, bits):
                code = (word >> pos) & ((1 << bits) - 1)
                magnitude = code & ((1 << (bits - 1)) - 1)
                step = STEPS[index]
                delta = step >> (bits - 1)
                for place in range(bits - 1):
                    if magnitude & (1 << place):
                        delta += step >> (bits - 2 - place)
                sample = min(32767, max(-32768, sample + (delta if code == magnitude else -delta)))
                index = min(88, max(0, index + GROWTH[bits][magnitude]))
                values[lane].append(sample)
        rows.append(lane_bytes)
    for at in range(0, groups * bpc, 4):
        for row in rows:
            header.extend(row[at:at + 4])
    return bytes(header), tuple(value for frame in zip(*values) for value in frame)


def generated(bits, channels, groups, count, last=None):
    rng = random.Random(7217 + 11 * channels + bits)
    packets = []
    sound = []
    for i in range(count):
        packet, samples = block(bits, channels, last if last is not None and i == count - 1 else groups, rng)
        packets.append(packet)
        sound.extend(samples)
    return b"".join(packets), struct.pack(f"<{len(sound)}h", *sound)


def check_pcm(target, expected, channels, mask=None):
    contents = output_chunks(target.read_bytes())
    assert contents[b"data"] == expected
    fmt_data = contents[b"fmt "]
    tag, count, rate, byte_rate, stride, depth = struct.unpack_from("<HHIIHH", fmt_data)
    assert (count, rate, byte_rate, stride, depth) == (channels, RATE, RATE * 2 * channels, 2 * channels, 16)
    if mask is None and channels <= 2:
        assert tag == 1
    else:
        assert tag == 0xfffe
        assert struct.unpack_from("<HHII", fmt_data, 16) == (22, 16, mask or 0, 1)


def compare_ffmpeg(ffmpeg, path, expected):
    observed = command(ffmpeg, "-v", "error", "-xerror", "-i", path, "-f", "s16le", "pipe:1").stdout
    assert observed == expected, (path.name, len(observed), len(expected),
                                   next((i for i, (a, b) in enumerate(zip(observed, expected)) if a != b), -1))


def verify(binary, directory, ffmpeg=None, exclusive=False, sparse=False):
    for bits in (2, 3, 4, 5):
        for channels in (1, 2, 3, 8):
            groups = 3
            mask = 0xB if channels == 3 else None
            payload, expected = generated(bits, channels, groups, 5)
            frames = len(expected) // (channels * 2)
            src = directory / f"IMA {bits} bits {channels} channels.wav"
            out = directory / f"PCM {bits} bits {channels} channels.wav"
            src.write_bytes(wave(bits, channels, groups, payload, declared=frames,
                                 rf64=(bits + channels) % 2 == 0, mask=mask))
            command(binary, "ima-decode", src, out)
            check_pcm(out, expected, channels, mask)
            track, = json.loads(command(binary, "probe", src).stdout)["tracks"]
            assert (track["codec"], track["timescale"], track["duration_ticks"], track["channels"]) == (
                "adpcm_ima_wav", RATE, frames, channels)
            if ffmpeg and channels in (1, 2):
                compare_ffmpeg(ffmpeg, src, expected)

    for i, (bits, channels, groups, count, last, trim) in enumerate((
        (4, 1, 255, 69, 3, 2), (4, 2, 129, 72, 0, 0),
        (3, 2, 17, 9, 8, 3), (2, 1, 4, 1, 0, 0), (5, 2, 1, 0, None, 0),
    )):
        data, raw = generated(bits, channels, groups, count, last)
        frames = len(raw) // (channels * 2) - trim
        src = directory / f"tail{i}.wav"
        out = directory / f"tail{i}-out.wav"
        src.write_bytes(wave(bits, channels, groups, data, declared=frames if trim else None))
        command(binary, "ima-decode", src, out)
        check_pcm(out, raw[:2 * channels * frames], channels)
        if ffmpeg and count and not trim:
            compare_ffmpeg(ffmpeg, src, raw)

    if ffmpeg:
        original = directory / "FFmpeg IMA.wav"
        out = directory / "FFmpeg IMA decoded.wav"
        command(ffmpeg, "-v", "error", "-nostdin", "-f", "lavfi", "-i",
                "sine=frequency=997:sample_rate=22050:duration=0.25",
                "-c:a", "adpcm_ima_wav", original)
        declared, = struct.unpack_from("<I", output_chunks(original.read_bytes())[b"fact"])
        decoded = command(ffmpeg, "-v", "error", "-i", original,
                          "-f", "s16le", "pipe:1").stdout
        assert len(decoded) > 2 * declared
        command(binary, "ima-decode", original, out)
        check_pcm(out, decoded[:2 * declared], 1)

    valid, exact = generated(4, 2, 1, 2)
    src = directory / "input.wav"
    out = directory / "output.wav"
    cases = [wave(4, 2, 1, valid[:-1]), wave(4, 2, 1, valid, declared=100),
             wave(4, 2, 1, valid, declared=9), wave(4, 2, 1, valid)[:-1]]
    bad_step = bytearray(valid)
    bad_step[-len(valid) // 2 + 2] = 89
    cases.append(wave(4, 2, 1, bytes(bad_step)))
    for bad in cases:
        src.write_bytes(bad)
        before = set(directory.iterdir())
        command(binary, "ima-decode", src, out, code=1)
        assert set(directory.iterdir()) == before
    src.write_bytes(wave(4, 2, 1, valid))
    out.write_bytes(b"existing")
    command(binary, "ima-decode", src, out, code=1)
    assert out.read_bytes() == b"existing"
    out.unlink()
    if exclusive:
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(command, binary, "ima-decode", src, out, code=None) for _ in range(2)]
            assert sorted(job.result().returncode for job in jobs) == [0, 1]
        check_pcm(out, exact, 2)
    if sparse:
        junk = 0xfffffffe
        body = chunk(b"fmt ", fmt(4, 2, 1)) + chunk(b"data", valid, 0xffffffff)
        end = 48 + 8 + junk + len(body)
        with src.open("wb") as file:
            file.write(b"RF64" + b"\xff" * 4 + b"WAVE")
            file.write(chunk(b"ds64", struct.pack("<QQQI", end - 8, len(valid), len(exact) // 4, 0)))
            file.write(b"JUNK" + struct.pack("<I", junk))
            file.seek(junk, 1)
            file.write(body)
        out.unlink(missing_ok=True)
        command(binary, "ima-decode", src, out)
        check_pcm(out, exact, 2)
    print("PASS IMA ADPCM 2–5 bits, channel stripes, RIFF/RF64, block tails, metadata and publication")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=lambda p: Path(p).resolve())
    parser.add_argument("--ffmpeg", type=lambda p: Path(p).resolve())
    parser.add_argument("--exclusive", action="store_true")
    parser.add_argument("--sparse", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="DMIV IMA âm thanh ") as temp:
        verify(args.binary, Path(temp), args.ffmpeg, args.exclusive, args.sparse)
