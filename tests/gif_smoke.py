# SPDX-License-Identifier: MIT OR Apache-2.0
"""Validate GIF inspection, frame selection and PAM through the native CLI."""

import argparse
import json
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory


RED = bytes((96, 16, 32, 255))
GREEN = bytes((10, 172, 22, 255))
BLUE = bytes((41, 52, 253, 255))
WHITE = bytes((255, 244, 230, 255))
TRANSPARENT = bytes(4)


def _frame(x, y, width, height, values, delay=None, dispose=0, transparent=False):
    codes = [code for value in values for code in (4, value)] + [5]
    packed = sum(value << (3 * i) for i, value in enumerate(codes))
    payload = packed.to_bytes((3 * len(codes) + 7) // 8, "little")
    result = b""
    if delay is not None:
        flags = dispose << 2 | int(transparent)
        result += b"\x21\xf9\x04" + struct.pack("<BHB", flags, delay, 2) + b"\0"
    return (result + b"\x2c" + struct.pack("<HHHHB", x, y, width, height, 0)
            + b"\x02" + bytes((len(payload),)) + payload + b"\0")


def fixture():
    palette = RED[:3] + GREEN[:3] + BLUE[:3] + WHITE[:3]
    header = b"GIF89a" + struct.pack("<HHBBB", 4, 2, 0x81, 0, 0) + palette
    loop = b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x03\x00\x00"
    frames = (
        _frame(0, 0, 4, 2, [0] * 8, 2, 1),
        _frame(1, 0, 2, 1, [1, 2], 7, 3, True),
        _frame(0, 1, 3, 1, [3, 3, 2], 9, 2, True),
        _frame(3, 0, 1, 1, [1]),
    )
    return header + loop + b"".join(frames) + b"\x3b"


def pam(rgba):
    return b"P7\nWIDTH 4\nHEIGHT 2\nDEPTH 4\nMAXVAL 255\nTUPLTYPE RGB_ALPHA\nENDHDR\n" + rgba


def check(executable, exclusive):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        source = root / "ảnh động.gif"
        dest = root / "khung xuất.pam"

        def run(*args):
            return subprocess.run([executable, *args], cwd=root, capture_output=True, check=False)

        data = fixture()
        source.write_bytes(data)
        result = run("probe", source.name)
        assert result.returncode == 0 and not result.stderr, result
        assert json.loads(result.stdout) == {
            "container": "gif", "size_bytes": len(data), "tracks": [],
            "image": {"width": 4, "height": 2, "components": 4, "sample_depth": 8},
        }
        first = run("image-decode", source.name, dest.name)
        assert first.returncode == 0 and not first.stdout and not first.stderr, first
        assert dest.read_bytes() == pam(RED * 8)
        dest.unlink()

        frames = (
            (0, 2, RED * 8),
            (1, 7, RED + GREEN + RED * 6),
            (2, 9, RED * 4 + WHITE * 2 + RED * 2),
            (3, 0, RED * 3 + GREEN + TRANSPARENT * 3 + RED),
        )
        for index, delay, rgba in frames:
            result = run("gif-frame", source.name, str(index), dest.name)
            assert result.returncode == 0 and not result.stderr, result
            assert json.loads(result.stdout) == {"frame_index": index, "delay_cs": delay, "repeat_count": 3}
            assert dest.read_bytes() == pam(rgba)
            exists = run("gif-frame", source.name, str(index), dest.name)
            assert exists.returncode == 1 and b"already exists" in exists.stderr and not exists.stdout
            assert dest.read_bytes() == pam(rgba)
            dest.unlink()

        for index, message in (("-1", b"decimal GIF frame index"), ("2.0", b"decimal GIF frame index"),
                               ("9999999999", b"decimal GIF frame index"), ("4", b"outside the animation")):
            result = run("gif-frame", source.name, index, dest.name)
            assert result.returncode == 1 and message in result.stderr and not result.stdout, result
            assert not dest.exists()
        source.write_bytes(data[:-4])
        error = run("gif-frame", source.name, "3", dest.name)
        assert error.returncode == 1 and b"GIF" in error.stderr and not error.stdout
        assert not dest.exists()
        assert run("image-decode", source.name, dest.name).returncode == 0
        dest.unlink()
        big = b"GIF89a" + struct.pack("<HHBBB", 65000, 65000, 0, 0, 0) + b"\x3b"
        source.write_bytes(big)
        result = run("image-decode", source.name, dest.name)
        assert result.returncode == 1 and b"pixel budget" in result.stderr and not dest.exists()
        assert run("gif-frame", source.name).returncode == 2

        if exclusive:
            source.write_bytes(data)
            args = [executable, "gif-frame", source.name, "3", dest.name]
            with subprocess.Popen(args, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as one:
                with subprocess.Popen(args, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as two:
                    a = one.communicate()
                    b = two.communicate()
            assert sorted((one.returncode, two.returncode)) == [0, 1], (a, b)
            assert dest.read_bytes() == pam(frames[3][2])
            assert not list(root.glob("*.dmiv-tmp-*"))

    print("GIF probe, frame selection, disposal, timing and PAM checks passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--exclusive", action="store_true")
    args = parser.parse_args()
    check(args.executable.resolve(), args.exclusive)
