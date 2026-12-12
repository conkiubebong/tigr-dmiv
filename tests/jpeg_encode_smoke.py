# SPDX-License-Identifier: MIT OR Apache-2.0
"""Check PNM input, native JPEG publication and decoded samples."""

import argparse
import json
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory


def fixtures():
    yield (5, 7, (35,), "444", b"P5\n5 7\n255 ")
    yield (17, 19, (35, 132, 197), "444", b"P6\r\n# comment\r\n17\t19\r\n255\r\n")
    yield (17, 19, (35, 132, 197), "420", b"P6\n17# width\n19\n255# maxval\n")
    yield (1, 1, (10,), "444", b"P5\n1 1\n255\r")


def check(executable, exclusive):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        source = root / "ảnh gốc.pnm"
        target = root / "ảnh xuất.jpg"
        decoded = root / "ảnh giải mã.pnm"

        def call(*args):
            return subprocess.run([executable, *args], cwd=root, capture_output=True, check=False)

        for width, height, pixel, sampling, header in fixtures():
            # The first fixture starts raster data with '#', a legal byte
            # that must survive parsing after the single separator.
            raw = bytes(pixel) * (width * height)
            data = header + raw
            source.write_bytes(data)
            command = ("image-encode", source.name, "100", sampling, target.name)
            result = call(*command)
            assert result.returncode == 0 and not result.stdout and not result.stderr, result
            jpeg = target.read_bytes()
            assert jpeg[:2] == b"\xff\xd8" and jpeg[-2:] == b"\xff\xd9"
            sof = jpeg.index(b"\xff\xc0")
            assert jpeg[sof + 11] == (0x22 if sampling == "420" else 0x11)
            assert struct.unpack(">HH", jpeg[sof + 5:sof + 9]) == (height, width)
            probed = call("probe", target.name)
            probed.check_returncode()
            assert json.loads(probed.stdout)["image"] == {
                "width": width, "height": height, "components": len(pixel),
                "sample_depth": 8, "frame_marker": 0xC0,
            }
            call("image-decode", target.name, decoded.name).check_returncode()
            magic = "P5" if len(pixel) == 1 else "P6"
            decoded_header = f"{magic}\n{width} {height}\n255\n".encode()
            image = decoded.read_bytes()
            assert image.startswith(decoded_header)
            samples = image[len(decoded_header):]
            assert len(samples) == len(raw)
            assert max(abs(x - y) for x, y in zip(samples, raw)) <= 2
            exists = call(*command)
            assert exists.returncode == 1 and b"output path already exists" in exists.stderr, exists
            assert target.read_bytes() == jpeg and source.read_bytes() == data
            target.unlink()
            decoded.unlink()

        for data, quality, sampling, error in (
            (b"P2\n1 1\n255\n1", "85", "444", b"binary PGM"),
            (b"P5 1 1 65535\n\x00\x01", "85", "444", b"maxval 255"),
            (b"P5 1 1 255\n", "85", "444", b"raster size"),
            (b"P5 1 1 255\n\x00\x01", "85", "444", b"raster size"),
            (b"P5 1 0 255\n", "85", "444", b"geometry"),
            (b"P5 5000 5000 255\n", "85", "444", b"pixel budget"),
            (b"P5 65536 1 255\n", "85", "444", b"exceeds 65535"),
            (b"P51 1 255\n\x00", "85", "444", b"header separator"),
            (b"P5 1 1 255", "85", "444", b"raster separator"),
            (b"P5 1 1 255\n\x00", "101", "444", b"quality"),
            (b"P5 1 1 255\n\x00", "8a", "444", b"quality"),
            (b"P5 1 1 255\n\x00", "85", "422", b"sampling"),
            (b"P5 1 1 255\n\x00", "85", "420", b"requires RGB8"),
        ):
            source.write_bytes(data)
            result = call("image-encode", source.name, quality, sampling, target.name)
            assert result.returncode == 1 and error in result.stderr and not result.stdout, result
            assert not target.exists()

        missing = call("image-encode", "missing.ppm", "85", "444", target.name)
        assert missing.returncode == 1 and not target.exists(), missing
        usage = call("image-encode", source.name, target.name)
        assert usage.returncode == 2, usage

        if exclusive:
            source.write_bytes(b"P6\n81 65\n255\n" + bytes([35, 132, 197]) * (81 * 65))
            args = [executable, "image-encode", source.name, "85", "420", target.name]
            with subprocess.Popen(args, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as first:
                with subprocess.Popen(args, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as second:
                    a = first.communicate()
                    b = second.communicate()
            assert sorted((first.returncode, second.returncode)) == [0, 1], (a, b)
            assert target.read_bytes()[-2:] == b"\xff\xd9"
            assert not list(root.glob("*.dmiv-tmp-*"))

    print("PGM and PPM to JPEG smoke passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--exclusive", action="store_true")
    args = parser.parse_args()
    check(args.executable.resolve(), args.exclusive)
