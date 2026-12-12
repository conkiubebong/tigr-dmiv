# SPDX-License-Identifier: MIT OR Apache-2.0
"""Exercise TIFF probing, page selection, sixteen-bit export and publication."""

import argparse
import json
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory
import zlib


RGB = bytes((17, 244, 122, 125, 26, 111, 49, 31, 110, 0, 4, 8, 10, 20, 30, 50, 200, 99))
GRAY = (0x0102, 0xCA71, 0x1234, 0x0033, 0xFF00, 0x00FF)
RGBA = (0x1431, 0x4411, 0xA4EE, 0x8000, 0x125A, 0xC007, 0, 0xFFFF)
PPM = b"P6\n3 2\n255\n" + RGB
PGM = b"P5\n2 3\n65535\n" + struct.pack(">6H", *GRAY)
PAM = (b"P7\nWIDTH 2\nHEIGHT 1\nDEPTH 4\nMAXVAL 65535\nTUPLTYPE RGB_ALPHA\nENDHDR\n"
       + struct.pack(">8H", *RGBA))


def fixture(big=False, byteorder="<", corrupt_deflate=False):
    endian = b"II" if byteorder == "<" else b"MM"
    prefix, step, size, pointer = (8, 20, 8, "Q") if big else (2, 12, 4, "I")
    if big:
        stream = bytearray(endian + struct.pack(byteorder + "HHHQ", 43, 8, 0, 16))
    else:
        stream = bytearray(endian + struct.pack(byteorder + "HI", 42, 8))
    previous = None
    differences = b"".join(
        struct.pack(byteorder + "HH", GRAY[i], (GRAY[i + 1] - GRAY[i]) & 65535)
        for i in range(0, len(GRAY), 2)
    )
    compressed = zlib.compress(differences)
    if corrupt_deflate:
        compressed = compressed[:-1] + bytes((compressed[-1] ^ 1,))
    alpha_deltas = RGBA[:4] + tuple((RGBA[i + 4] - RGBA[i]) & 65535 for i in range(4))
    alpha = zlib.compress(struct.pack(byteorder + "8H", *alpha_deltas))
    for width, height, samples, bits, photo, compression, orientation, predictor, payload in (
        (3, 2, 3, 8, 2, 1, 1, 1, RGB),
        (2, 3, 1, 16, 1, 8, 6, 2, compressed),
        (2, 1, 4, 16, 2, 8, 1, 2, alpha),
    ):
        at = len(stream)
        if previous is not None:
            struct.pack_into(byteorder + pointer, stream, previous, at)
        fields = {256: (3, width), 257: (3, height), 258: (3, bits), 259: (3, compression),
                  262: (3, photo), 273: (16 if big else 4, 0), 274: (3, orientation),
                  277: (3, samples), 278: (4, height), 279: (4, len(payload)), 317: (3, predictor)}
        if samples == 4:
            fields[338] = (3, 2)
        previous = at + prefix + step * len(fields)
        fields[273] = fields[273][0], previous + size
        stream += struct.pack(byteorder + ("Q" if big else "H"), len(fields))
        for tag, (kind, value) in sorted(fields.items()):
            stream += struct.pack(byteorder + "HH" + pointer, tag, kind, 1)
            value_format = {3: "H", 4: "I", 16: "Q"}[kind]
            stream += struct.pack(byteorder + value_format, value).ljust(size, b"\x00")
        stream += bytes(size) + payload
    return bytes(stream)


def check(executable, exclusive):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        source = root / "ảnh nhiều trang.tif"
        target = root / "trang đã xuất.pnm"

        def run(*args):
            return subprocess.run([executable, *args], cwd=root, capture_output=True, check=False)

        for big in (False, True):
            for order in ("<", ">"):
                data = fixture(big, order)
                source.write_bytes(data)
                result = run("probe", source.name)
                assert result.returncode == 0 and not result.stderr, result
                assert json.loads(result.stdout) == {
                    "container": "tiff", "size_bytes": len(data), "tracks": [],
                    "image": {"width": 3, "height": 2, "components": 3, "sample_depth": 8},
                }
                result = run("image-decode", source.name, target.name)
                assert result.returncode == 0 and not result.stderr and not result.stdout, result
                assert target.read_bytes() == PPM
                target.unlink()
                result = run("tiff-page", source.name, "1", target.name)
                assert result.returncode == 0 and not result.stderr, result
                assert json.loads(result.stdout) == {"page_index": 1, "orientation": 6, "sample_depth": 16}
                assert target.read_bytes() == PGM
                exists = run("tiff-page", source.name, "1", target.name)
                assert exists.returncode == 1 and b"already exists" in exists.stderr and not exists.stdout
                assert target.read_bytes() == PGM
                target.unlink()
                result = run("tiff-page", source.name, "2", target.name)
                assert result.returncode == 0 and not result.stderr, result
                assert json.loads(result.stdout) == {"page_index": 2, "orientation": 1, "sample_depth": 16}
                assert target.read_bytes() == PAM
                target.unlink()

        for index, error in (("-1", b"decimal TIFF page index"), ("3.5", b"decimal TIFF page index"),
                             ("2147483648", b"decimal TIFF page index"), ("3", b"outside the file")):
            result = run("tiff-page", source.name, index, target.name)
            assert result.returncode == 1 and error in result.stderr and not result.stdout, result
            assert not target.exists()
        source.write_bytes(fixture(corrupt_deflate=True))
        result = run("tiff-page", source.name, "1", target.name)
        assert result.returncode == 1 and b"checksum mismatch" in result.stderr and not target.exists()
        assert run("image-decode", source.name, target.name).returncode == 0
        assert target.read_bytes() == PPM
        target.unlink()

        if exclusive:
            source.write_bytes(fixture(True, ">"))
            command = [executable, "tiff-page", source.name, "1", target.name]
            with subprocess.Popen(command, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as one:
                with subprocess.Popen(command, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as two:
                    a, b = one.communicate(), two.communicate()
            assert sorted((one.returncode, two.returncode)) == [0, 1], (a, b)
            assert target.read_bytes() == PGM
            assert not list(root.glob("*.dmiv-tmp-*"))

    print("TIFF and BigTIFF probe, page selection, 16-bit PGM and output checks passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--exclusive", action="store_true")
    args = parser.parse_args()
    check(args.executable.resolve(), args.exclusive)
