# SPDX-License-Identifier: MIT OR Apache-2.0
"""Test PCM WAVE resampling, exact timing, and signal quality."""

import argparse
import math
import random
import struct
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from wav_transition_smoke import (
    _parts,
    chunk,
    frames,
    pack_samples,
    pcm_format,
    rf64_header,
    riff,
    unpack_samples,
)


def execute(args):
    return subprocess.run(args, capture_output=True, timeout=40, check=False)


def command(binary, source, target, rate):
    return [binary, "wav-resample", source, target, "--rate", str(rate)]


def call(binary, source, target, rate):
    result = execute(command(binary, source, target, rate))
    assert result.returncode == 0, result.stderr
    assert result.stdout == b""
    return target.read_bytes()


def wave(samples, width, depth, channels, rate, mask=None, rf64=False):
    fmt = pcm_format(width, channels, rate, depth if mask is not None else None, mask)
    payload = pack_samples(samples, width, depth)
    if rf64:
        return (
            rf64_header(fmt, len(payload), len(samples))
            + payload
            + b"\0" * (len(payload) & 1)
        )
    return riff(chunk(b"JUNK", b"odd") + chunk(b"fmt ", fmt) + chunk(b"data", payload))


def samples_of(data, width, depth, channels, rate, count, mask=None):
    fmt, payload = _parts(data)
    tag, actual_channels, hz, bytes_per_second, align, bits = struct.unpack_from(
        "<HHIIHH", fmt
    )
    assert (actual_channels, hz, bytes_per_second, align, bits) == (
        channels,
        rate,
        rate * channels * width,
        channels * width,
        width * 8,
    )
    if mask is not None:
        assert tag == 0xFFFE and struct.unpack_from("<HI", fmt, 18) == (depth, mask)
    assert len(payload) == count * width * channels
    return unpack_samples(payload, width, depth)


def reference(source, src_rate, out_rate, depth):
    """Independent floating-point FIR with analytical window evaluation."""
    rows = math.ceil(len(source) * out_rate / src_rate)
    radius = max(24, math.ceil(24 * src_rate / out_rate))
    phases = out_rate // math.gcd(src_rate, out_rate)
    cutoff = 0.9 * min(1.0, out_rate / src_rate)
    result = []
    floor = -(1 << (depth - 1))
    for frame in range(rows):
        center, remainder = divmod(frame * src_rate, out_rate)
        frac = remainder / out_rate
        if phases > 1024:
            frac = ((remainder * 1024 + out_rate // 2) // out_rate) / 1024
        weights = []
        indexes = []
        for tap in range(1 - radius, radius + 1):
            x = tap - frac
            win = 0.42 + 0.5 * math.cos(math.pi * x / radius)
            win += 0.08 * math.cos(2 * math.pi * x / radius)
            coeff = cutoff if x == 0 else math.sin(math.pi * cutoff * x) / (math.pi * x)
            weights.append(coeff * win)
            indexes.append(max(0, min(len(source) - 1, center + tap)))
        norm = sum(weights)
        for ch in range(len(source[0])):
            total = sum(w * source[i][ch] for w, i in zip(weights, indexes))
            result.append(min(-floor - 1, max(floor, round(total / norm))))
    return result


def tone(rate, hz, duration, amplitude=10000):
    return [
        round(amplitude * math.sin(2 * math.pi * hz * i / rate))
        for i in range(round(rate * duration))
    ]


def metrics(output, rate, frequency, amplitude, trim):
    power = 0.0
    error = 0.0
    use = output[trim : len(output) - trim]
    for i, actual in enumerate(use, trim):
        predicted = amplitude * math.sin(2 * math.pi * frequency * i / rate)
        power += predicted**2
        error += (actual - predicted) ** 2
    return 10 * math.log10(power / max(error, 1e-30))


def check_signal(binary, root, ffmpeg):
    measurements = []
    source = root / "signal.wav"
    target = root / "resampled.wav"
    configurations = (
        (44100, 48000, 3800, False),
        (48000, 44100, 5400, False),
        (48000, 16000, 4500, False),
        (48000, 16000, 12100, True),
        (96000, 8000, 10800, True),
    )
    for src, dst, freq, stop in configurations:
        raw = tone(src, freq, 0.25)
        source.write_bytes(wave([(x,) for x in raw], 2, 16, 1, src))
        target.unlink(missing_ok=True)
        expected = math.ceil(len(raw) * dst / src)
        dmiv = samples_of(call(binary, source, target, dst), 2, 16, 1, dst, expected)
        references = {"dmiv": dmiv}
        if ffmpeg is not None:
            external = subprocess.run(
                [
                    ffmpeg,
                    "-v",
                    "error",
                    "-i",
                    source,
                    "-af",
                    f"aresample={dst}",
                    "-threads",
                    "1",
                    "-f",
                    "s16le",
                    "-",
                ],
                capture_output=True,
                check=True,
                timeout=30,
            )
            frames_out = list(
                struct.unpack(f"<{len(external.stdout) // 2}h", external.stdout)
            )
            assert abs(len(frames_out) - expected) <= 1
            references["ffmpeg"] = frames_out
        score = {}
        for engine, actual in references.items():
            if stop:
                tail = actual[150:-150]
                rms = math.sqrt(sum(x * x for x in tail) / len(tail))
                measured = -20 * math.log10(max(rms, 1.0) / (10000 / math.sqrt(2)))
                assert measured >= 58.0, (engine, src, dst, freq, measured)
            else:
                measured = metrics(actual, dst, freq, 10000, 150)
                assert measured >= 59.0, (engine, src, dst, freq, measured)
            score[engine] = round(measured, 3)
        measurements.append(
            (src, dst, freq, "rejection_db" if stop else "snr_db", score)
        )
    return measurements


def verify(binary, root, ffmpeg=None, exclusive=False):
    source = root / "đầu vào.wav"
    target = root / "đầu ra.wav"
    specifications = (
        (1, 8, 1, None, 8000, 8000, 1),
        (2, 16, 2, None, 44100, 44100, 6250),
        (3, 24, 1, None, 48000, 44100, 0),
        (1, 8, 1, None, 16000, 8000, 5),
        (2, 16, 2, None, 44100, 48000, 523),
        (3, 20, 2, 3, 48000, 16000, 341),
        (3, 24, 6, 0x3F, 16000, 48000, 177),
        (4, 32, 1, None, 32001, 22003, 100),
        (4, 32, 8, 0x63F, 128000, 8000, 831),
        (4, 24, 2, 3, 48000, 96000, 37),
        (2, 12, 1, 4, 27563, 50011, 307),
        (1, 8, 1, None, 44100, 48000, 1),
        (2, 16, 1, None, 48000, 96000, 255),
        (2, 16, 1, None, 48000, 96000, 256),
        (2, 16, 1, None, 48000, 96000, 257),
        (4, 32, 1, None, 48000, 96000, 262),
    )
    for i, (width, depth, channels, mask, src, dst, count) in enumerate(specifications):
        seed = random.Random(881 + i)
        array = frames(seed, count, channels, depth)
        if src != dst and count and i in (8, 11):
            array = [
                tuple(
                    (-1 if ch % 2 == 0 else 1) * ((1 << (depth - 1)) - 1)
                    for ch in range(channels)
                )
            ] * count
        source.write_bytes(
            wave(array, width, depth, channels, src, mask, rf64=i in (3, 6))
        )
        target.unlink(missing_ok=True)
        actual = samples_of(
            call(binary, source, target, dst),
            width,
            depth,
            channels,
            dst,
            math.ceil(count * dst / src),
            mask,
        )
        if src == dst:
            assert actual == [x for row in array for x in row]
        elif array:
            expected = reference(array, src, dst, depth)
            assert max(abs(a - b) for a, b in zip(actual, expected)) <= (
                32 if depth == 32 else 1
            )
            if i in (8, 11):
                assert actual == list(array[0]) * (len(actual) // channels)
    quality = check_signal(binary, root, ffmpeg)
    assert quality
    for record in quality:
        print(*record)

    valid = wave([(5,), (-8,)], 2, 16, 1, 48000)
    invalid_depth = bytearray(wave([(8,)], 2, 12, 1, 48000, 4))
    invalid_depth[-2] |= 1
    for raw, rate in (
        (valid[:-1], 44100),
        (invalid_depth, 44100),
        (valid, 0),
        (valid, 999999),
        (valid, 2000),
        (valid, "oops"),
    ):
        target.unlink(missing_ok=True)
        source.write_bytes(raw)
        result = execute(command(binary, source, target, rate))
        assert result.returncode == 1 and not target.exists(), result
    source.write_bytes(valid)
    target.write_bytes(b"keep")
    result = execute(command(binary, source, target, 16000))
    assert result.returncode == 1 and target.read_bytes() == b"keep"
    if exclusive:
        target.unlink()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(
                pool.map(execute, [command(binary, source, target, 16000)] * 2)
            )
        assert sorted(r.returncode for r in results) == [0, 1]
        assert not list(root.glob("*.tmp.*"))
    print(
        f"PASS {len(specifications)} PCM layouts, {len(quality)} signal tests and publication checks"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=lambda value: Path(value).resolve())
    parser.add_argument("--ffmpeg", type=lambda value: Path(value).resolve())
    parser.add_argument("--exclusive", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="dmiv-wav-resample-") as directory:
        verify(args.binary, Path(directory), args.ffmpeg, args.exclusive)
