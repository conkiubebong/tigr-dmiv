# SPDX-License-Identifier: MIT OR Apache-2.0
"""Microsoft ADPCM CLI fixtures with a scalar spec oracle."""
import argparse
import array
import json
import math
from pathlib import Path
import struct
import subprocess
import tempfile


COEFFICIENTS = ((256, 0), (512, -256), (0, 0), (192, 64),
                (240, 0), (460, -208), (392, -232))
ADAPT = (230, 230, 230, 230, 307, 409, 512, 614, 768, 614, 512, 409, 307, 230, 230, 230)


def chunk(tag, payload, size=None):
    return tag + struct.pack("<I", len(payload) if size is None else size) + payload + b"\0" * (len(payload) & 1)


def samples_per_block(block_bytes, channels):
    return 2 + (block_bytes - 7 * channels) * 2 // channels


def make_adpcm(channels, align, blocks, *, coefficients=COEFFICIENTS, fact=None, rf64=False,
               extended=False, aggregate=False):
    samples = samples_per_block(align, channels)
    rate = 22050
    declared = align // channels if channels > 2 and not aggregate else align
    common = struct.pack("<HHIIHH", 0xFFFE if extended else 2, channels, rate,
                         rate * align // samples, declared, 4)
    coefficients_raw = b"".join(struct.pack("<hh", *pair) for pair in coefficients)
    if extended:
        extension = struct.pack("<HI", samples, 0) + bytes.fromhex("0200000000001000800000aa00389b71")
        if coefficients != COEFFICIENTS:
            extension += struct.pack("<H", len(coefficients)) + coefficients_raw
    else:
        extension = struct.pack("<HH", samples, len(coefficients)) + coefficients_raw
    data = b"".join(blocks)
    body = b"WAVE" + chunk(b"JUNK", b"odd")
    body += chunk(b"fmt ", common + struct.pack("<H", len(extension)) + extension)
    if fact is not None:
        body += chunk(b"fact", struct.pack("<I", fact))
    body += chunk(b"data", data, 0xFFFFFFFF if rf64 else None)
    if rf64:
        ds64 = chunk(b"ds64", struct.pack("<QQQI", 36 + len(body), len(data), fact or 0, 0))
        return b"RF64" + struct.pack("<I", 0xFFFFFFFF) + body[:4] + ds64 + body[4:]
    return b"RIFF" + struct.pack("<I", len(body)) + body


def make_pcm(channels, frames, rate=22050):
    payload = struct.pack(f"<{len(frames)}h", *frames)
    body = b"WAVE" + chunk(b"fmt ", struct.pack("<HHIIHH", 1, channels, rate,
                                                 rate * 2 * channels, 2 * channels, 16))
    return b"RIFF" + struct.pack("<I", len(body) + len(payload) + 8) + body + chunk(b"data", payload)


def wav_data(source):
    start = 12
    large = None
    while start + 8 <= len(source):
        tag, size = struct.unpack_from("<4sI", source, start)
        offset = start + 8
        if tag == b"ds64":
            large = struct.unpack_from("<Q", source, offset + 8)[0]
        if tag == b"data":
            if size == 0xFFFFFFFF:
                assert large is not None
                size = large
            assert len(source) >= offset + size
            return source[offset:offset + size]
        start = offset + size + (size & 1)
    raise AssertionError("WAVE has no data chunk")


def fixture_block(channels, align, offset=0, count=7):
    if channels > 2:
        return b"".join(fixture_block(1, align // channels, offset + ch * 11, count)
                        for ch in range(channels))
    predictors = bytes((offset + c * 3) % count for c in range(channels))
    header = struct.pack(f"<{3*channels}h", *(list(45 + 11 * c for c in range(channels))
                                               + list(133 * c - 4500 + offset for c in range(channels))
                                               + list(883 * c - 5536 for c in range(channels))))
    data = bytes((i * 29 + offset * 47 + 11) & 255 for i in range(align - 7 * channels))
    return predictors + header + data


def decode_block(data, channels, coefficients):
    if channels > 2:
        width = len(data) // channels
        parts = [decode_block(data[width * ch:width * (ch + 1)], 1, coefficients)
                 for ch in range(channels)]
        return [x for row in zip(*parts, strict=True) for x in row]
    a, b = zip(*(coefficients[p] for p in data[:channels]), strict=True)
    step, recent, older = [list(struct.unpack_from(f"<{channels}h", data, k * channels))
                          for k in (1, 3, 5)]
    result = older + recent
    for i, packet in enumerate(data[7 * channels:]):
        for j, digit in enumerate((packet >> 4, packet & 15)):
            ch = (2 * i + j) % channels
            numerator = a[ch] * recent[ch] + b[ch] * older[ch]
            prediction = abs(numerator) // 256 * (-1 if numerator < 0 else 1)
            residual = digit - 16 if digit >= 8 else digit
            value = max(-32768, min(32767, prediction + step[ch] * residual))
            step[ch] = max(16, min(2796202, step[ch] * ADAPT[digit] // 256))
            older[ch], recent[ch] = recent[ch], value
            result.append(value)
    return result


def expected_pcm(blocks, channels, coefficients, frames):
    values = [x for blk in blocks for x in decode_block(blk, channels, coefficients)]
    if frames is not None:
        values = values[:frames * channels]
    return struct.pack(f"<{len(values)}h", *values)


def cases():
    for channels, size in ((1, 255), (2, 1024), (3, 81), (4, 128), (5, 155), (6, 192)):
        blocks = [fixture_block(channels, size, i) for i in range(4)]
        yield f"std-{channels}", channels, make_adpcm(channels, size, blocks), expected_pcm(blocks, channels, COEFFICIENTS, None), True
    blocks = [fixture_block(4, 128, i) for i in range(2)]
    yield "aggregate-4", 4, make_adpcm(4, 128, blocks, aggregate=True), expected_pcm(blocks, 4, COEFFICIENTS, None), False
    blocks = [fixture_block(2, 39, i) for i in range(3)] + [fixture_block(2, 19, 6)]
    frames = 3 * samples_per_block(39, 2) + 1
    yield "rf64-tail", 2, make_adpcm(2, 39, blocks, fact=frames, rf64=True), expected_pcm(blocks, 2, COEFFICIENTS, frames), False
    coefficients = ((257, -13), (221, -47))
    blocks = [fixture_block(2, 47, i, count=2) for i in range(4)]
    yield "custom", 2, make_adpcm(2, 47, blocks, coefficients=coefficients), expected_pcm(blocks, 2, coefficients, None), False
    yield "extensible-custom", 2, make_adpcm(2, 47, blocks, coefficients=coefficients, extended=True), expected_pcm(blocks, 2, coefficients, None), False
    yield "extensible-std", 2, make_adpcm(2, 47, blocks, extended=True), expected_pcm(blocks, 2, COEFFICIENTS, None), False
    yield "empty", 1, make_adpcm(1, 32, []), b"", False


def run(argv, success=True):
    result = subprocess.run(list(map(str, argv)), capture_output=True, timeout=40)
    assert (result.returncode == 0) == success, (argv, result.returncode, result.stdout, result.stderr)
    return result.stdout


def ffmpeg_raw(ffmpeg, src):
    return run([ffmpeg, "-v", "error", "-threads", "1", "-i", src,
                "-c:a", "pcm_s16le", "-f", "s16le", "-"])


def check_decode(exe, work, ffmpeg):
    for name, channels, source, expected, against_ffmpeg in cases():
        infile = work / (name + ".wav")
        outfile = work / (name + "-pcm.wav")
        infile.write_bytes(source)
        probe = json.loads(run([exe, "probe", infile]))
        track, = probe["tracks"]
        assert track["codec"] == "adpcm_ms" and track["channels"] == channels, track
        assert track["duration_ticks"] == len(expected) // (channels * 2), track
        run([exe, "ms-adpcm-decode", infile, outfile])
        assert wav_data(outfile.read_bytes()) == expected, name
        if ffmpeg and against_ffmpeg:
            actual = ffmpeg_raw(ffmpeg, infile)
            assert actual == expected, (name, len(actual), len(expected),
                                        next((i for i, (a, b) in enumerate(zip(actual, expected)) if a != b), None))


def check_encode(exe, work, ffmpeg):
    for channels, count, align in ((1, 1, 32), (2, 4097, 255), (1, 8279, 1024), (2, 1024, 8192), (1, 0, 51)):
        samples = [round(12100 * math.sin(frame * (0.053 + ch * 0.038)))
                   for frame in range(count) for ch in range(channels)]
        source = work / f"pcm-{channels}-{count}.wav"
        encoded = work / f"enc-{channels}-{count}.wav"
        decoded = work / f"dec-{channels}-{count}.wav"
        source.write_bytes(make_pcm(channels, samples))
        run([exe, "ms-adpcm-encode", source, encoded, "--block-size", align])
        run([exe, "ms-adpcm-decode", encoded, decoded])
        wav = encoded.read_bytes()
        body = wav_data(wav)
        span = samples_per_block(align, channels)
        assert len(body) == (count + span - 1) // span * align
        blocks = [body[pos:pos + align] for pos in range(0, len(body), align)]
        pcm = wav_data(decoded.read_bytes())
        assert pcm == expected_pcm(blocks, channels, COEFFICIENTS, count)
        assert len(pcm) == len(samples) * 2
        payload = array.array("h")
        payload.frombytes(pcm)
        assert sum((x - y) ** 2 for x, y in zip(samples, payload, strict=True)) <= len(samples) * 1200**2
        if ffmpeg and count > 0:
            assert ffmpeg_raw(ffmpeg, encoded)[:len(pcm)] == pcm


def check_rejection(exe, work, exclusive):
    good = fixture_block(1, 32)
    errors = [
        make_adpcm(1, 32, [b"\xff" + good[1:]]),
        make_adpcm(1, 32, [good], fact=200),
        make_adpcm(1, 32, [good, b"x"]),
        make_adpcm(2, 32, [fixture_block(2, 32)])[:-1],
    ]
    for i, raw in enumerate(errors):
        source = work / f"bad-{i}.wav"
        target = work / f"bad-output-{i}.wav"
        source.write_bytes(raw)
        run([exe, "ms-adpcm-decode", source, target], success=False)
        assert not target.exists(), i
    source = work / "bad-pcm.wav"
    source.write_bytes(make_pcm(3, [5, 4, 3]))
    target = work / "reject.wav"
    run([exe, "ms-adpcm-encode", source, target], success=False)
    assert not target.exists()
    source.write_bytes(make_pcm(1, [33, 44, 55]))
    run([exe, "ms-adpcm-encode", source, target, "--block-size", "31"], success=False)
    assert not target.exists()
    if exclusive:
        command = [str(exe), "ms-adpcm-encode", str(source), str(target)]
        jobs = [subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                for _ in range(2)]
        assert sum(job.wait(timeout=20) == 0 for job in jobs) == 1
        result = target.read_bytes()
        run(command, success=False)
        assert target.read_bytes() == result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=lambda value: Path(value).resolve())
    parser.add_argument("--ffmpeg", type=lambda value: Path(value).resolve())
    parser.add_argument("--exclusive", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="dmiv-ms-adpcm-") as folder:
        work = Path(folder)
        check_decode(args.exe, work, args.ffmpeg)
        check_encode(args.exe, work, args.ffmpeg)
        check_rejection(args.exe, work, args.exclusive)
    print("PASS 12 Microsoft ADPCM decodes, 5 encodes and invalid inputs")


if __name__ == "__main__":
    main()
