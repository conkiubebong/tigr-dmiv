# SPDX-License-Identifier: MIT OR Apache-2.0
"""Exercise JPEG inspection and PNM file export through the CLI."""

import argparse
import json
import os
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory


def segment(marker, payload):
    return bytes((255, marker)) + struct.pack(">H", len(payload) + 2) + payload


def jpeg(width, height, rgb=False, marker=0xC0):
    values = (96, 172, 225) if rgb else (96,)
    channels = b"RGB" if rgb else b"\x01"
    components = b"".join(bytes((ident, 0x11, 0)) for ident in channels)
    frame = struct.pack(">BHHB", 8, height, width, len(values)) + components
    scan = bytes((len(values),)) + b"".join(bytes((ident, 0)) for ident in channels) + b"\x00\x3f\x00"
    dc = b"\x00\x00\x03" + bytes(14) + bytes((0, 6, 7))
    ac = b"\x10\x01" + bytes(15) + b"\x00"
    bits = ""
    for value in values:
        delta = value - 128
        size = abs(delta).bit_length()
        amplitude = delta if delta > 0 else delta + (1 << size) - 1
        bits += ("01" if size == 6 else "10") + f"{amplitude:0{size}b}" + "0"
    mcus = ((width + 7) // 8) * ((height + 7) // 8)
    bits += "000" * ((mcus - 1) * len(values))
    bits += "1" * (-len(bits) % 8)
    entropy = bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)).replace(b"\xff", b"\xff\x00")
    encoded = b"\xff\xd8" + segment(0xDB, b"\x00" + bytes((8,)) * 64)
    encoded += segment(marker, frame) + segment(0xC4, dc + ac)
    encoded += segment(0xDA, scan) + entropy + b"\xff\xd9"
    return encoded, values


def pnm(width, height, values):
    fmt = "P5" if len(values) == 1 else "P6"
    return f"{fmt}\n{width} {height}\n255\n".encode("ascii") + bytes(values) * (width * height)


def progressive_gray(width, height):
    def scan(first, last, approximation, bits):
        bits += "1" * (-len(bits) % 8)
        data = bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits), 8))
        return segment(0xDA, bytes((1, 1, 0, first, last, approximation))) + data.replace(b"\xff", b"\xff\x00")

    blocks = ((width + 7) // 8) * ((height + 7) // 8)
    exponent = blocks.bit_length() - 1
    assert exponent <= 14
    remainder = format(blocks - (1 << exponent), f"0{exponent}b") if exponent else ""
    dc = b"\x00\x00\x02" + bytes(14) + b"\x02\x00"
    ac = b"\x10\x01" + bytes(15) + bytes((exponent << 4,))
    frame = struct.pack(">BHHB", 8, height, width, 1) + b"\x01\x11\x00"
    return (b"\xff\xd8" + segment(0xDB, b"\x00" + bytes([8]) * 64)
            + segment(0xC2, frame) + segment(0xC4, dc + ac)
            + scan(0, 0, 1, "0001" + "01" * (blocks - 1))
            + scan(1, 63, 0, "0" + remainder)
            + scan(0, 0, 0x10, "1" * blocks) + b"\xff\xd9")


def check(executable, exclusive):
    def call(*args, cwd):
        return subprocess.run([executable, *args], cwd=cwd, capture_output=True, check=False)

    with TemporaryDirectory() as folder:
        root = Path(folder)
        source = root / "ảnh nén.jpg"
        output = root / "ảnh giải mã.pnm"
        for width, height, rgb in ((1, 1, False), (11, 17, False), (25, 9, True), (721, 513, True)):
            encoded, pixels = jpeg(width, height, rgb)
            source.write_bytes(encoded)
            result = call("probe", source.name, cwd=root)
            assert result.returncode == 0 and not result.stderr, result
            assert json.loads(result.stdout) == {
                "container": "jpeg",
                "size_bytes": len(encoded),
                "tracks": [],
                "image": {
                    "width": width, "height": height, "components": len(pixels),
                    "sample_depth": 8, "frame_marker": 0xC0,
                },
            }
            result = call("image-decode", source.name, output.name, cwd=root)
            assert result.returncode == 0 and not result.stdout and not result.stderr, result
            expected = pnm(width, height, pixels)
            assert output.read_bytes() == expected
            existing = call("image-decode", source.name, output.name, cwd=root)
            assert existing.returncode == 1 and b"output path already exists" in existing.stderr, existing
            assert output.read_bytes() == expected
            output.unlink()
            assert source.read_bytes() == encoded

        progressive = progressive_gray(25, 17)
        source.write_bytes(progressive)
        result = call("probe", source, cwd=root)
        assert result.returncode == 0 and json.loads(result.stdout)["image"]["frame_marker"] == 0xC2, result
        result = call("image-decode", source.name, output.name, cwd=root)
        assert result.returncode == 0 and not result.stdout and not result.stderr, result
        assert output.read_bytes() == pnm(25, 17, (125,))
        output.unlink()
        unsupported, _ = jpeg(15, 17, True, marker=0xC3)
        bad_spectral, _ = jpeg(15, 17, True, marker=0xC2)
        for invalid, error in (
            (unsupported, b"unsupported JPEG coding mode"),
            (bad_spectral, b"progressive JPEG spectral selection"),
            (progressive[:-3], b"JPEG"),
            (b"\xff\xd8\xff", b"truncated JPEG"),
            (encoded[:-2], b"JPEG marker"),
            (encoded.replace(struct.pack(">BHHB", 8, 513, 721, 3), b"\x08\x13\x88\x13\x88\x03", 1),
             b"pixel budget"),
        ):
            source.write_bytes(invalid)
            result = call("image-decode", source, output, cwd=root)
            assert result.returncode == 1 and error in result.stderr and not result.stdout, result
            assert not output.exists()
        missing = call("image-decode", root / "missing.jpg", output, cwd=root)
        assert missing.returncode == 1 and not output.exists(), missing
        usage = call("image-decode", source, cwd=root)
        assert usage.returncode == 2 and not usage.stdout, usage

        if exclusive:
            source.write_bytes(encoded)
            args = [executable, "image-decode", source, output]
            with subprocess.Popen(args, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as first:
                with subprocess.Popen(args, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as second:
                    a = first.communicate()
                    b = second.communicate()
            assert sorted((first.returncode, second.returncode)) == [0, 1], (a, b)
            assert output.read_bytes() == expected
            assert not list(root.glob("*.dmiv-tmp-*"))
            if os.name != "nt":
                absent = root / "absent.pnm"
                target = root / "link.pnm"
                target.symlink_to(absent)
                result = call("image-decode", source, target, cwd=root)
                assert result.returncode == 1 and target.is_symlink() and not absent.exists(), result
                assert not list(root.glob("*.dmiv-tmp-*"))

    print("JPEG and PNM smoke passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--exclusive", action="store_true")
    args = parser.parse_args()
    check(args.executable.resolve(), args.exclusive)
