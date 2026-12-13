# SPDX-License-Identifier: MIT OR Apache-2.0
"""Check G.711 payloads, WAVE interoperability, validation and publication."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile


LAWS = {"alaw": 6, "mulaw": 7}
# FFmpeg n8.1.4-18-g22b33bc196, signed PCM16LE ramp and codewords 0..255.
ENCODE_SHA = {
    "alaw": "de19ff5b8d6a1950aa98385b61c7f7740a2ca88926fa86afd5986341f343a82c",
    "mulaw": "e0be5288dc67592c7281f521cafb4d38cdee27e7d1aced826a99b07b0a557b78",
}
DECODE_SHA = {
    "alaw": "e04788d110e58ff8c70c93b8480190d973e3b67876b6119abbaec766cc75c174",
    "mulaw": "3dab54339e520bb2c924826e3b72a917a2b612e9fd12fc867500f1d983a75827",
}


def chunk(name, data, size=None):
    return name + struct.pack("<I", len(data) if size is None else size) + data + bytes(len(data) & 1)


def wave(samples, rate=8000, channels=1, tag=1, *, bits=None, extended=False,
         mask=0, legacy=False, fact=True, rf64=False):
    bits = bits if bits is not None else (16 if tag == 1 else 8)
    stride = channels * (bits // 8)
    frames = len(samples) // stride
    fmt = struct.pack("<HHIIHH", 0xFFFE if extended else tag, channels, rate,
                      rate * stride, stride, bits)
    if extended:
        fmt += struct.pack("<HHII", 22, bits, mask, tag)
        fmt += bytes.fromhex("00001000800000aa00389b71")
    elif not legacy and tag != 1:
        fmt += b"\0\0"
    body = b"WAVE" + chunk(b"JUNK", b"odd") + chunk(b"fmt ", fmt)
    if tag != 1 and fact:
        body += chunk(b"fact", struct.pack("<I", frames))
    body += chunk(b"data", samples, 0xFFFFFFFF if rf64 else None)
    if rf64:
        ds = struct.pack("<QQQI", len(body) + 36, len(samples), frames, 0)
        return b"RF64" + b"\xff" * 4 + body[:4] + chunk(b"ds64", ds) + body[4:]
    return b"RIFF" + struct.pack("<I", len(body)) + body


def output_chunks(data):
    assert data[:4] == b"RIFF" and data[8:12] == b"WAVE"
    assert struct.unpack_from("<I", data, 4)[0] == len(data) - 8
    at = 12
    found = {}
    while at < len(data):
        key, length = struct.unpack_from("<4sI", data, at)
        assert key not in found
        found[key] = data[at + 8 : at + 8 + length]
        assert len(found[key]) == length
        if length & 1:
            assert data[at + 8 + length] == 0
        at += 8 + length + (length & 1)
    assert at == len(data)
    return found


def command(executable, *args, code=0):
    result = subprocess.run([executable, *map(str, args)], capture_output=True, timeout=90)
    if code is not None:
        assert result.returncode == code, (args, result.returncode, result.stderr)
    return result


def verify_output(path, rate, channels, frames, tag, mask=None):
    blocks = output_chunks(path.read_bytes())
    fmt = blocks[b"fmt "]
    actual, nch, clock, byte_rate, stride, bits = struct.unpack_from("<HHIIHH", fmt)
    assert (nch, clock) == (channels, rate)
    assert (stride, byte_rate) == (channels * bits // 8, rate * channels * bits // 8)
    assert bits == (16 if tag == 1 else 8)
    if mask is not None:
        assert actual == 0xFFFE
        assert struct.unpack_from("<HHII", fmt, 16) == (22, bits, mask, tag)
    else:
        assert actual == tag
        assert len(fmt) == (16 if tag == 1 else 18)
    if tag != 1:
        assert blocks[b"fact"] == struct.pack("<I", frames)
    payload = blocks[b"data"]
    assert len(payload) == frames * stride
    return payload


def ffmpeg_payload(ffmpeg, pcm, law):
    return command(ffmpeg, "-v", "error", "-i", pcm, "-c:a", "pcm_" + law,
                   "-f", law, "pipe:1").stdout


def exhaustive(dmiv, directory, ffmpeg):
    pcm = directory / "PCM giá trị.wav"
    pcm.write_bytes(wave(struct.pack("<65536h", *range(-32768, 32768))))
    for law, tag in LAWS.items():
        compressed = directory / (law + "-ramp.wav")
        command(dmiv, "g711-encode", pcm, compressed, "--law", law)
        codes = verify_output(compressed, 8000, 1, 65536, tag)
        assert hashlib.sha256(codes).hexdigest() == ENCODE_SHA[law]
        if ffmpeg:
            assert ffmpeg_payload(ffmpeg, pcm, law) == codes
        source = directory / (law + "-all.wav")
        source.write_bytes(wave(bytes(range(256)), rate=16000, channels=2, tag=tag, rf64=True))
        out = directory / (law + "-decoded.wav")
        command(dmiv, "g711-decode", source, out)
        raw = verify_output(out, 16000, 2, 128, 1)
        assert hashlib.sha256(raw).hexdigest() == DECODE_SHA[law]
        track, = json.loads(command(dmiv, "probe", source).stdout)["tracks"]
        assert track["codec"] == "pcm_" + law and track["duration_ticks"] == 128
        if ffmpeg:
            reference = command(ffmpeg, "-v", "error", "-i", source, "-f", "s16le", "pipe:1").stdout
            assert reference == raw


def streaming(dmiv, directory):
    # The encoded sizes exercise all 4-byte residues and the native block edge.
    sizes = (0, 1, 2, 3, 4, 5, 65533, 65534, 65535, 65536, 65537, 65538, 65539)
    for law, tag in LAWS.items():
        for count in sizes:
            pcm = struct.pack("<h", 1000) * count
            source = directory / "varied-input.wav"
            source.write_bytes(wave(pcm, rate=22050, rf64=count % 2 == 0))
            encoded = directory / "varied-encoded.wav"
            decoded = directory / "varied-decoded.wav"
            command(dmiv, "g711-encode", source, encoded, "--law", law)
            stream = verify_output(encoded, 22050, 1, count, tag)
            expected_code = 0xFA if law == "alaw" else 0xCE
            assert stream == bytes([expected_code]) * count
            if count:
                track, = json.loads(command(dmiv, "probe", encoded).stdout)["tracks"]
                assert (track["codec"], track["duration_ticks"]) == ("pcm_" + law, count)
            command(dmiv, "g711-decode", encoded, decoded)
            linear = verify_output(decoded, 22050, 1, count, 1)
            assert linear == struct.pack("<h", 1008 if law == "alaw" else 988) * count
            encoded.unlink()
            decoded.unlink()


def edge_formats(dmiv, directory, ffmpeg):
    for law, tag in LAWS.items():
        pcm = directory / (law + "-three.wav")
        pcm.write_bytes(wave(struct.pack("<9h", *range(-4, 5)), 48000, 3,
                             extended=True, mask=0xB, rf64=True))
        compressed = directory / (law + "-extended.wav")
        command(dmiv, "g711-encode", pcm, compressed, "--law", law)
        verify_output(compressed, 48000, 3, 3, tag, mask=0xB)
        output = directory / (law + "-extended-decoded.wav")
        command(dmiv, "g711-decode", compressed, output)
        expanded = verify_output(output, 48000, 3, 3, 1, mask=0xB)
        if ffmpeg:
            actual = command(ffmpeg, "-v", "error", "-i", compressed, "-f", "s16le", "pipe:1").stdout
            assert actual == expanded
        legacy = directory / (law + "-16-byte-format.wav")
        legacy.write_bytes(wave(bytes(range(17)), tag=tag, legacy=True, fact=False))
        command(dmiv, "g711-decode", legacy, directory / (law + "-legacy-decoded.wav"))


def rejects(dmiv, directory):
    data = wave(bytes([0xD5, 0x55, 0xAA]), tag=6)
    fact = data.index(b"fact")
    fmt = data.index(b"fmt ")
    data_chunk = data.index(b"data")
    extra_fact = chunk(b"fact", struct.pack("<I", 3))
    doubled = data[:4] + struct.pack("<I", len(data) - 8 + len(extra_fact)) + data[8:data_chunk] + extra_fact + data[data_chunk:]
    cases = (
        data[:-1],
        data[:fact + 8] + struct.pack("<I", 2) + data[fact + 12:],
        data[:fmt + 8] + struct.pack("<H", 0x11) + data[fmt + 10:],
        data[:fmt + 24] + b"\x01\x00" + data[fmt + 26:],
        doubled,
        wave(b"\x01", tag=6, channels=2),
        wave(b"\x00\x00"),
    )
    invalid = directory / "invalid.wav"
    target = directory / "rejected.wav"
    for bad in cases:
        invalid.write_bytes(bad)
        before = set(directory.iterdir())
        command(dmiv, "g711-decode", invalid, target, code=1)
        assert set(directory.iterdir()) == before
    invalid.write_bytes(wave(bytes(3), bits=24))
    command(dmiv, "g711-encode", invalid, target, "--law", "alaw", code=1)
    command(dmiv, "g711-encode", invalid, target, "--law", "unknown", code=1)
    assert not target.exists()
    invalid.write_bytes(data)
    target.write_bytes(b"existing")
    command(dmiv, "g711-decode", invalid, target, code=1)
    assert target.read_bytes() == b"existing"
    return invalid


def race(dmiv, source, target):
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(command, dmiv, "g711-decode", source, target, code=None) for _ in range(2)]
        assert sorted(job.result().returncode for job in futures) == [0, 1]
    verify_output(target, 8000, 1, 3, 1)


def verify(dmiv, ffmpeg=None, exclusive=False):
    with tempfile.TemporaryDirectory(prefix="DMIV G.711 âm thanh ") as folder:
        directory = Path(folder)
        exhaustive(dmiv, directory, ffmpeg)
        streaming(dmiv, directory)
        edge_formats(dmiv, directory, ffmpeg)
        source = rejects(dmiv, directory)
        if exclusive:
            race(dmiv, source, directory / "race.wav")
    print("PASS G.711 exhaustive PCM16 and codewords, block tails, RIFF/RF64, metadata and rejected output")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dmiv", type=lambda p: Path(p).resolve())
    parser.add_argument("--ffmpeg", type=lambda p: Path(p).resolve())
    parser.add_argument("--exclusive", action="store_true")
    args = parser.parse_args()
    verify(args.dmiv, args.ffmpeg, args.exclusive)
