# SPDX-License-Identifier: MIT OR Apache-2.0
"""Check native FLAC encoding against exact PCM and independent FFmpeg."""

import argparse
from dataclasses import dataclass
from pathlib import Path
import random
import struct
from tempfile import TemporaryDirectory

from flac_decode_smoke import checksum, execute
from wav_transition_smoke import chunk, pack_samples, pcm_format, rf64_header, riff


@dataclass
class Signal:
    name: str
    width: int
    depth: int
    channels: int
    rate: int
    values: list
    mask: int | None = None
    rf64: bool = False
    subframe: str | None = None
    assignment: int | None = None

    def wave(self, pcm=None):
        if pcm is None:
            pcm = pack_samples(self.values, self.width, self.depth)
        fmt = pcm_format(self.width, self.channels, self.rate,
                         self.depth if self.mask is not None else None, self.mask)
        if self.rf64:
            return rf64_header(fmt, len(pcm), len(self.values)) + pcm + bytes(len(pcm) % 2)
        return riff(chunk(b"fmt ", fmt) + chunk(b"JUNK", b"x") + chunk(b"data", pcm))


def signals():
    rng = random.Random(62039)
    return (
        Signal("constant 4 bit", 1, 4, 1, 48000, [(-7,)] * 9, 4, subframe="constant"),
        Signal("ramp 8 bit", 1, 8, 1, 44100, [((i % 197) - 99,) for i in range(4097)], subframe="fixed"),
        Signal("stereo 12 bit", 2, 12, 2, 32000, [(i - 1024, 1023 - i) for i in range(2048)], 3, subframe="fixed"),
        Signal("stereo 16 bit", 2, 16, 2, 48000,
               [(i % 4093 - 2000, (i * 5) % 4093 - 2000) for i in range(8203)], subframe="fixed"),
        Signal("six channel 24 bit RF64", 3, 24, 6, 96000,
               [tuple(((i * (191 + c * 21)) % 16777213) - 8388606 for c in range(6))
                for i in range(4207)], 0x3f, rf64=True, subframe="fixed"),
        Signal("eight channel constant", 2, 16, 8, 48000,
               [tuple(c * 257 - 600 for c in range(8))] * 128, 0x63f, subframe="constant"),
        Signal("wide rice 24 bit", 3, 24, 1, 48000,
               [(rng.randrange(-150000, 150000),) for _ in range(4096)], subframe="fixed"),
        Signal("random full range 32 bit", 4, 32, 2, 48000,
               [(-2147483648, 2147483647)] + [
                   tuple(rng.randrange(-2147483648, 2147483648) for _ in range(2))
                   for _ in range(4086)], subframe="verbatim"),
        Signal("variable residual energy", 2, 16, 1, 48000,
               [(rng.randrange(-(1 << (i // 1024 + 1)), 1 << (i // 1024 + 1)),)
                for i in range(4096)], subframe="fixed"),
        Signal("left side stereo", 2, 16, 2, 47001,
               [(8 * i, 8 * i + i % 2) for i in range(1025)], subframe="fixed", assignment=8),
        Signal("right side stereo", 2, 16, 2, 176410,
               [(8 * i + i % 2, 8 * i) for i in range(1025)], subframe="fixed", assignment=9),
        Signal("short unusual rate", 2, 16, 1, 10000, [(7,)] * 17, subframe="constant"),
    )


def metadata(encoded):
    assert encoded[:8] in (b"fLaC\x80\0\0\x22", b"fLaC\0\0\0\x22")
    at = 4
    while True:
        final = encoded[at] & 128
        at += 4 + int.from_bytes(encoded[at + 1:at + 4], "big")
        if final:
            break
    rate_and_count = int.from_bytes(encoded[18:26], "big")
    return (rate_and_count >> 44, ((rate_and_count >> 41) & 7) + 1,
            ((rate_and_count >> 36) & 31) + 1, rate_and_count & ((1 << 36) - 1), at)


def frame_mode(encoded, start):
    assert encoded[start:start + 2] == b"\xff\xf8"
    count = int.from_bytes(encoded[start + 5:start + 7], "big") + 1
    rate = encoded[start + 2] & 15
    at = start + 8 + (1 if rate == 12 else 2 if rate in (13, 14) else 0)
    assert checksum(encoded[start:at], 8, 7) == 0
    code = encoded[at] >> 1
    return ("constant" if code == 0 else "verbatim" if code == 1 else "fixed"), count, code, at


def samples32(values, depth):
    return b"".join(struct.pack("<i", value << (32 - depth)) for row in values for value in row)


def run_checks(dmiv, ffmpeg):
    with TemporaryDirectory(prefix="DMIV âm thanh ") as folder:
        root = Path(folder)
        for signal in signals():
            wav, flac = root / f"{signal.name}.wav", root / f"{signal.name}.flac"
            wav.write_bytes(signal.wave())
            execute(dmiv, "flac-encode", wav, flac)
            data = flac.read_bytes()
            rate, channels, depth, count, start = metadata(data)
            assert (rate, channels, depth, count) == (
                signal.rate, signal.channels, signal.depth, len(signal.values)), signal.name
            mode, frame_size, code, subframe = frame_mode(data, start)
            assert mode == signal.subframe and frame_size == min(count, 4096), (signal.name, mode)
            if signal.assignment is not None:
                assert data[start + 3] >> 4 == signal.assignment, signal.name
            if signal.name == "wide rice 24 bit":
                order = code - 8
                field = (subframe + 1) * 8 + order * depth
                assert field % 8 == 0 and data[field // 8] >> 6 == 1
            elif signal.name == "variable residual energy":
                order = code - 8
                field = (subframe + 1) * 8 + order * depth
                assert (data[field // 8] >> 2) & 15 == 2
            decoded = execute(ffmpeg, "-v", "error", "-xerror", "-i", flac, "-f", "s32le",
                              "-acodec", "pcm_s32le", "-").stdout
            assert decoded == samples32(signal.values, depth), signal.name
            converted = root / f"{signal.name} roundtrip.wav"
            execute(dmiv, "flac-decode", flac, converted)
            decoded = execute(ffmpeg, "-v", "error", "-i", converted, "-f", "s32le",
                              "-acodec", "pcm_s32le", "-").stdout
            assert decoded == samples32(signal.values, depth), signal.name
            if signal.mask is not None:
                assert int.from_bytes(converted.read_bytes()[40:44], "little") == signal.mask
            if mode != "verbatim":
                assert len(data) < len(signal.wave()) or count < 128, signal.name

        original = wav.read_bytes()
        existing = flac.read_bytes()
        assert execute(dmiv, "flac-encode", wav, flac, ok=False).returncode == 1
        assert flac.read_bytes() == existing and wav.read_bytes() == original
        assert execute(dmiv, "flac-encode", wav, wav, ok=False).returncode == 1
        bad = root / "bad.wav"
        external = root / "unpublished.flac"
        padding = signals()[2]
        invalid = bytearray(pack_samples(padding.values, padding.width, padding.depth))
        invalid[-2] |= 1
        for malformed in (b"not WAVE", original[:-1], padding.wave(invalid),
                          riff(chunk(b"fmt ", pcm_format(2, 9)) + chunk(b"data", bytes(18)))):
            bad.write_bytes(malformed)
            before = set(root.iterdir())
            rejected = execute(dmiv, "flac-encode", bad, external, ok=False)
            assert rejected.returncode == 1 and not rejected.stdout and set(root.iterdir()) == before, rejected
    print("PASS FLAC subframes, both Rice widths, partitions, stereo assignment, exact PCM, RF64 and publication")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dmiv", type=lambda value: Path(value).resolve())
    parser.add_argument("--ffmpeg", required=True, type=lambda value: Path(value).resolve())
    args = parser.parse_args()
    run_checks(args.dmiv, args.ffmpeg)
