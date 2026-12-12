# SPDX-License-Identifier: MIT OR Apache-2.0
"""Compare native FLAC decoding with known integer PCM and software FFmpeg."""

import argparse
from dataclasses import dataclass
from json import loads
from pathlib import Path
from random import Random
from struct import pack, unpack_from
from subprocess import PIPE, Popen, run
from tempfile import TemporaryDirectory


def execute(*args, ok=True):
    result = run(args, stdout=PIPE, stderr=PIPE, check=False, timeout=120)
    if ok:
        assert result.returncode == 0, (args, result.returncode, result.stderr)
    return result


def checksum(data, bits, polynomial):
    mask = (1 << bits) - 1
    result = 0
    for octet in data:
        result ^= octet << (bits - 8)
        for _ in range(8):
            top = (result >> (bits - 1)) & 1
            result = ((result << 1) ^ (polynomial if top else 0)) & mask
    return result


class Writer:
    def __init__(self):
        self.data = bytearray()
        self.byte = 0
        self.used = 0

    def put(self, value, width):
        for i in range(width - 1, -1, -1):
            self.byte = (self.byte << 1) | ((value >> i) & 1)
            self.used += 1
            if self.used == 8:
                self.data.append(self.byte)
                self.used = self.byte = 0

    def unary(self, count):
        self.put(1, count + 1)

    def finish(self):
        self.put(0, (-self.used) % 8)
        return bytes(self.data)


def verbatim(out, depth, values, *, wasted=0):
    out.put(2 + bool(wasted), 8)
    if wasted:
        out.unary(wasted - 1)
    for value in values:
        out.put(value >> wasted, depth - wasted)


def rice_lpc(out, actual, *, raw, width, method):
    # x[n] = 2*x[n-1] - x[n-2] + residual[n], with sample precision 16.
    out.put(0x42, 8)
    out.put(actual[0], 16)
    out.put(actual[1], 16)
    out.put(3, 4)
    out.put(0, 5)
    out.put(2, 4)
    out.put(-1, 4)
    out.put(method, 2)
    out.put(0, 4)
    parameter_bits = 4 + method
    if raw:
        out.put((1 << parameter_bits) - 1, parameter_bits)
        out.put(width, 5)
    else:
        out.put(width, parameter_bits)
    for a, b, c in zip(actual, actual[1:], actual[2:]):
        residual = c - 2 * b + a
        if raw:
            out.put(residual, width)
        else:
            folded = 2 * residual if residual >= 0 else -2 * residual - 1
            out.unary(folded >> width)
            out.put(folded, width)


def fixed_zero(out, values):
    out.put(16, 8)  # Fixed order zero and fully residual-coded samples.
    out.put(0, 2)
    out.put(2, 4)
    count = len(values) // 4
    for partition, parameter in enumerate((0, 1, 2, 3)):
        out.put(parameter, 4)
        for value in values[partition * count:(partition + 1) * count]:
            folded = 2 * value if value >= 0 else -2 * value - 1
            out.unary(folded >> parameter)
            out.put(folded, parameter)


def coded_number(number):
    if number < 128:
        return bytes([number])
    assert number < 2048
    return bytes((0xc0 | (number >> 6), 0x80 | (number & 63)))


def frame(count, assignment, out, *, number=0, variable=False, rate_code=0, extra_rate=b""):
    if count <= 256:
        block_code = 6
        block = bytes([count - 1])
    else:
        block_code = 7
        block = (count - 1).to_bytes(2, "big")
    header = bytes((255, 0xf8 | variable, (block_code << 4) | rate_code, assignment << 4))
    header += coded_number(number) + block + extra_rate
    body = header + bytes([checksum(header, 8, 7)]) + out.finish()
    return body + checksum(body, 16, 0x8005).to_bytes(2, "big")


def wrapper(frames, rate, depth, channels, total, *, block=16, mask=None):
    streaminfo = pack(">HH", block, block) + bytes(6)
    streaminfo += ((rate << 44) | ((channels - 1) << 41) | ((depth - 1) << 36) | total).to_bytes(8, "big")
    streaminfo += bytes(16)
    prefix = b"fLaC" + bytes([128 if mask is None else 0, 0, 0, 34]) + streaminfo
    if mask is not None:
        field = f"WaveFormatExtensible_Channel_Mask=0X{mask:X}".encode("ascii")
        comment = pack("<III", 0, 1, len(field)) + field
        prefix += bytes([0x84]) + len(comment).to_bytes(3, "big") + comment
    return prefix + b"".join(frames)


def pcm(planes, depth):
    size = (depth + 7) // 8
    shift = 8 * size - depth
    bias = 128 if size == 1 else 0
    return b"".join(((value << shift) + bias).to_bytes(size, "little", signed=size > 1)
                    for row in zip(*planes) for value in row)


@dataclass
class Case:
    name: str
    encoded: bytes
    payload: bytes
    rate: int
    depth: int
    channels: int
    declared: int
    mask: int | None = None


def fixtures():
    out = Writer()
    out.put(0, 8)
    out.put(-9, 8)
    native = wrapper([frame(5, 0, out)], 8000, 8, 1, 5)
    yield Case("constant-odd", native, pcm([[-9] * 5], 8), 8000, 8, 1, 5)

    out = Writer()
    raw4 = [-8, -3, 0, 3, 7]
    verbatim(out, 4, raw4)
    native = wrapper([frame(len(raw4), 0, out)], 22050, 4, 1, len(raw4))
    yield Case("four-bit-pcm", native, pcm([raw4], 4), 22050, 4, 1, len(raw4))

    out = Writer()
    mono = [i * 2047 - 16000 for i in range(16)]
    verbatim(out, 16, mono)
    packet = frame(len(mono), 0, out)
    original = wrapper([packet], 44100, 16, 1, len(mono))
    # A two-byte verbatim sample straddles the native 1 MiB input page.
    pad_length = (1 << 20) - 1 - 42 - 4 - 8
    native = original[:4] + b"\0" + original[5:42] + b"\x81" + pad_length.to_bytes(3, "big") + bytes(pad_length) + packet
    yield Case("verbatim-page", native, pcm([mono], 16), 44100, 16, 1, len(mono))

    out = Writer()
    raw = [-2048, 2044, 0, -4, 344, -348, 128]
    verbatim(out, 12, raw, wasted=2)
    data = wrapper([frame(len(raw), 0, out, rate_code=13, extra_rate=pack(">H", 12345))],
                   12345, 12, 1, 0, mask=8)
    yield Case("wasted-unknown-count", data, pcm([raw], 12), 12345, 12, 1, 0, 8)

    first = [180 - 3 * i + (i % 3) for i in range(17)]
    second = [-170 + 2 * i + (i % 4) for i in range(19)]
    out = Writer()
    rice_lpc(out, first, raw=False, width=2, method=1)
    parts = [frame(len(first), 0, out, variable=True, rate_code=12, extra_rate=b"\x30")]
    out = Writer()
    rice_lpc(out, second, raw=True, width=5, method=0)
    parts.append(frame(len(second), 0, out, number=len(first), variable=True,
                       rate_code=14, extra_rate=pack(">H", 4800)))
    data = wrapper(parts, 48000, 16, 1, len(first) + len(second), block=19)
    # STREAMINFO minimum excludes the short final frame but must include the first one.
    data = data[:8] + pack(">H", 17) + data[10:]
    yield Case("variable-lpc", data, pcm([first + second], 16), 48000, 16, 1, 36)

    parts = []
    all_values = []
    for n in range(138):
        values = [(n + j) % 9 - 4 for j in range(16)]
        out = Writer()
        fixed_zero(out, values)
        parts.append(frame(16, 0, out, number=n))
        all_values.extend(values)
    data = wrapper(parts, 44100, 20, 1, len(all_values))
    yield Case("fixed-rice-numbering", data, pcm([all_values], 20), 44100, 20, 1, len(all_values))

    left = [-(1 << 31), (1 << 31) - 1, -13, 0, 45671]
    right = [(1 << 31) - 1, -(1 << 31), 4, -1, -45671]
    side = [a - b for a, b in zip(left, right)]
    mid = [(a + b) // 2 for a, b in zip(left, right)]
    for mode, planes in ((8, ((32, left), (33, side))), (9, ((33, side), (32, right))),
                         (10, ((32, mid), (33, side)))):
        out = Writer()
        for depth, values in planes:
            verbatim(out, depth, values)
        data = wrapper([frame(len(left), mode, out)], 192000, 32, 2, len(left), mask=0)
        yield Case(f"stereo32-{mode}", data, pcm([left, right], 32), 192000, 32, 2, len(left), 0)

    channels = 8
    rng = Random(2381)
    values = [[rng.randint(-8388608, 8388607) for _ in range(18)] for _ in range(channels)]
    out = Writer()
    for plane in values:
        verbatim(out, 24, plane)
    data = wrapper([frame(18, channels - 1, out)], 96000, 24, channels, 18, block=18)
    yield Case("surround-24", data, pcm(values, 24), 96000, 24, channels, 18, 0x63f)


def read_wave(path):
    data = path.read_bytes()
    assert data[:4] == b"RIFF" and data[8:12] == b"WAVE"
    assert unpack_from("<I", data, 4)[0] == len(data) - 8
    chunks = {}
    at = 12
    while at < len(data):
        kind, length = unpack_from("<4sI", data, at)
        start = at + 8
        chunks[kind] = data[start:start + length]
        assert len(chunks[kind]) == length
        at = start + length + length % 2
        if length % 2:
            assert data[at - 1] == 0
    assert at == len(data)
    return chunks[b"fmt "], chunks[b"data"]


def check_case(dmiv, ffmpeg, source, target, case):
    source.write_bytes(case.encoded)
    probe = loads(execute(dmiv, "probe", source).stdout)
    assert probe["container"] == "flac" and len(probe["tracks"]) == 1, probe
    track = probe["tracks"][0]
    assert (track["sample_depth"], track["sample_rate"], track["channels"]) == (case.depth, case.rate, case.channels)
    assert track["duration_ticks"] == (case.declared or None)
    execute(dmiv, "flac-decode", source, target)
    fmt, output = read_wave(target)
    tag, channels, rate, bytes_per_second, align, width = unpack_from("<HHIIHH", fmt)
    assert (channels, rate, width) == (case.channels, case.rate, ((case.depth + 7) // 8) * 8), case.name
    assert bytes_per_second == rate * align and align == width // 8 * channels
    if case.mask is not None or width != case.depth:
        assert tag == 0xfffe and unpack_from("<H", fmt, 18)[0] == case.depth
        if case.mask is not None:
            assert unpack_from("<I", fmt, 20)[0] == case.mask
    assert output == case.payload, case.name
    if ffmpeg:
        codec = "u8" if width == 8 else f"s{width}le"
        reference = execute(ffmpeg, "-nostdin", "-v", "error", "-threads", "1", "-i", source,
                            "-c:a", f"pcm_{codec}", "-fflags", "+bitexact", "-f", codec, "-")
        assert reference.stdout == output, case.name
    target.unlink()


def failures(dmiv, root, exclusive):
    case = next(case for case in fixtures() if case.name == "fixed-rice-numbering")
    source = root / "corrupt.flac"
    target = root / "race.wav"
    encoded = case.encoded
    header_crc = 42 + 6
    high_count = (1 << 32) + 16
    huge = encoded[:21] + bytes([(encoded[21] & 0xf0) | (high_count >> 32)]) + pack(">I", 16) + encoded[26:]
    for bad, phrase in [
        (encoded[:header_crc] + bytes([encoded[header_crc] ^ 1]) + encoded[header_crc + 1:], b"header CRC-8"),
        (encoded[:-1] + bytes([encoded[-1] ^ 1]), b"frame CRC-16"),
        (encoded[:-1], b"truncated FLAC frame"),
        (encoded[:22] + (case.declared + 16).to_bytes(4, "big") + encoded[26:], b"sample count"),
        (huge, b"RIFF WAVE size"),
    ]:
        source.write_bytes(bad)
        result = execute(dmiv, "flac-decode", source, target, ok=False)
        assert result.returncode == 1 and phrase in result.stderr, result.stderr
        assert not target.exists() and not list(root.glob("*.dmiv-tmp-*"))
    source.write_bytes(encoded)
    target.write_bytes(b"preserve me")
    result = execute(dmiv, "flac-decode", source, target, ok=False)
    assert result.returncode == 1 and b"already exists" in result.stderr and target.read_bytes() == b"preserve me"
    target.unlink()
    if exclusive:
        cmd = [dmiv, "flac-decode", source, target]
        with Popen(cmd, stdout=PIPE, stderr=PIPE) as first, Popen(cmd, stdout=PIPE, stderr=PIPE) as second:
            errors = [first.communicate(timeout=30)[1], second.communicate(timeout=30)[1]]
            assert sorted([first.returncode, second.returncode]) == [0, 1], errors
        assert read_wave(target)[1] == case.payload
    assert not list(root.glob("*.dmiv-tmp-*"))


def encoder_case(dmiv, ffmpeg, root):
    source = root / "ffmpeg-encoder.flac"
    actual = root / "ffmpeg-encoder.wav"
    execute(ffmpeg, "-nostdin", "-v", "error", "-f", "lavfi",
            "-i", "aevalsrc=sin(2*PI*440*t)*0.25|sin(2*PI*660*t)*0.5:s=48000:d=0.7",
            "-c:a", "flac", "-sample_fmt", "s32", "-bits_per_raw_sample", "24", "-compression_level", "8", source)
    execute(dmiv, "flac-decode", source, actual)
    expected = execute(ffmpeg, "-nostdin", "-v", "error", "-i", source, "-f", "s24le", "-").stdout
    assert read_wave(actual)[1] == expected


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dmiv", type=Path)
    parser.add_argument("--ffmpeg", type=Path)
    parser.add_argument("--exclusive", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="DMIV FLAC âm thanh ") as folder:
        root = Path(folder)
        dmiv = args.dmiv.resolve()
        ffmpeg = args.ffmpeg.resolve() if args.ffmpeg else None
        for case in fixtures():
            check_case(dmiv, ffmpeg, root / f"{case.name}.flac", root / "actual.wav", case)
        if ffmpeg:
            encoder_case(dmiv, ffmpeg, root)
        failures(dmiv, root, args.exclusive)
    print("PASS FLAC PCM, depth, LPC, Rice, stereo, channel masks, CRC and publication")
