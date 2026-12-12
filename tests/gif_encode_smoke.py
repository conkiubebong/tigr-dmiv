# SPDX-License-Identifier: MIT OR Apache-2.0
"""Exercise GIF encoding, binary alpha and destination publication."""

import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


WIDTH, HEIGHT = 3, 2
PAM = b"P7\nWIDTH 3\nHEIGHT 2\nDEPTH 4\nMAXVAL 255\nTUPLTYPE RGB_ALPHA\nENDHDR\n"
GRAY_ALPHA = (b"P7\r\n# alpha comments\r\nHEIGHT 2\r\nWIDTH 3\r\nDEPTH 2\r\n"
              b"TUPLTYPE GRAYSCALE_ALPHA\r\nMAXVAL 255\r\nENDHDR\r\n")


def check(executable, exclusive):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        rgb_path = root / "ảnh RGB.ppm"
        rgba_path = root / "ảnh trong suốt.pam"
        gray_path = root / "ảnh xám.pam"
        gif_path = root / "ảnh động.gif"
        frame_path = root / "khung.pam"
        rgb = b"\xbd\x22\x17" * 6
        rgba = b"\xff\x80\x39\x7f" + b"\x21\x55\xf0\x80" * 5
        gray_alpha = bytes((19, 255, 200, 0, 219, 255, 17, 255, 66, 0, 35, 128))
        rgb_path.write_bytes(b"P6\n3 2\n255\n" + rgb)
        rgba_path.write_bytes(PAM + rgba)
        gray_path.write_bytes(GRAY_ALPHA + gray_alpha)

        def run(*args):
            return subprocess.run([executable, *args], cwd=root, capture_output=True, check=False)

        command = ["gif-encode", "7", "2", gif_path.name, rgb_path.name, rgba_path.name, gray_path.name]
        result = run(*command)
        assert result.returncode == 0 and not result.stdout and not result.stderr, result
        saved = gif_path.read_bytes()
        assert saved[:6] == b"GIF89a" and saved[-1] == 0x3B
        canvases = [
            b"\xbd\x22\x17\xff" * 6,
            bytes(4) + b"\x21\x55\xf0\xff" * 5,
            b"".join(bytes((g, g, g, 255)) if a >= 128 else bytes(4)
                     for g, a in zip(gray_alpha[::2], gray_alpha[1::2])),
        ]
        result = run("probe", gif_path.name)
        assert result.returncode == 0 and json.loads(result.stdout)["image"] == {
            "width": WIDTH, "height": HEIGHT, "components": 4, "sample_depth": 8,
        }
        for i, expected in enumerate(canvases):
            result = run("gif-frame", gif_path.name, str(i), frame_path.name)
            assert result.returncode == 0 and not result.stderr, result
            assert json.loads(result.stdout) == {"frame_index": i, "delay_cs": 7, "repeat_count": 2}
            assert frame_path.read_bytes() == PAM + expected
            frame_path.unlink()
        present = run(*command)
        assert present.returncode == 1 and b"already exists" in present.stderr and not present.stdout
        assert gif_path.read_bytes() == saved
        gif_path.unlink()

        single = run("gif-encode", "0", "-1", gif_path.name, rgba_path.name)
        assert single.returncode == 0 and not single.stdout and not single.stderr, single
        frame = run("gif-frame", gif_path.name, "0", frame_path.name)
        assert frame.returncode == 0 and json.loads(frame.stdout)["repeat_count"] == -1
        assert frame_path.read_bytes() == PAM + canvases[1]
        frame_path.unlink()
        gif_path.unlink()

        gray_path.write_bytes(b"P5\n3 2\n255\n" + bytes(range(6)))
        mono = run("gif-encode", "0", "-1", gif_path.name, gray_path.name)
        assert mono.returncode == 0 and not mono.stdout, mono
        assert run("image-decode", gif_path.name, frame_path.name).returncode == 0
        gray_pixels = b"".join(bytes((value, value, value, 255)) for value in range(6))
        assert frame_path.read_bytes() == PAM + gray_pixels
        gif_path.unlink()
        frame_path.unlink()
        gray_path.write_bytes(GRAY_ALPHA + gray_alpha)

        for source, delay, repeat, error in (
            (rgb_path.name, "-2", "0", b"GIF delay"),
            (rgb_path.name, "65536", "0", b"exceeds 65535"),
            (rgb_path.name, "0", "-2", b"repeat count"),
            (rgb_path.name, "0", "65536", b"exceeds 65535"),
            ("missing.pam", "1", "0", b"existing media file"),
        ):
            result = run("gif-encode", delay, repeat, gif_path.name, source)
            assert result.returncode == 1 and error in result.stderr and not gif_path.exists(), result

        for data, error in (
            (PAM.replace(b"MAXVAL 255", b"MAXVAL 65535") + rgba, b"maxval 255"),
            (PAM.replace(b"RGB_ALPHA", b"CMYK") + rgba, b"tuple type"),
            (PAM.replace(b"WIDTH 3", b"WIDTH 3\nWIDTH 3") + rgba, b"duplicate PAM"),
            (PAM.replace(b"WIDTH 3", b"WIDTH 3 ABC") + rgba, b"extra PAM header"),
            (PAM.replace(b"HEIGHT 2", b"HEIGHT -2") + rgba, b"invalid PAM header number"),
            (PAM[:-1], b"unterminated PAM header"),
            (PAM + rgba[:-1], b"raster size"),
            (PAM.replace(b"WIDTH 3", b"WIDTH 65000").replace(b"HEIGHT 2", b"HEIGHT 65000"), b"pixel budget"),
        ):
            rgba_path.write_bytes(data)
            result = run("gif-encode", "1", "0", gif_path.name, rgba_path.name)
            assert result.returncode == 1 and error in result.stderr and not gif_path.exists(), result
        rgba_path.write_bytes(b"P5\n1 1\n255\n\x00")
        mismatch = run("gif-encode", "1", "0", gif_path.name, rgb_path.name, rgba_path.name)
        assert mismatch.returncode == 1 and b"one canvas size" in mismatch.stderr and not gif_path.exists()
        assert run("gif-encode", "1", "0", gif_path.name).returncode == 2

        if exclusive:
            rgba_path.write_bytes(PAM + rgba)
            args = [executable, *command]
            with subprocess.Popen(args, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as one:
                with subprocess.Popen(args, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as two:
                    a = one.communicate()
                    b = two.communicate()
            assert sorted((one.returncode, two.returncode)) == [0, 1], (a, b)
            assert gif_path.read_bytes() == saved
            assert not list(root.glob("*.dmiv-tmp-*"))

    print("GIF encode from PGM, PPM and PAM, metadata, alpha and publication checks passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--exclusive", action="store_true")
    args = parser.parse_args()
    check(args.executable.resolve(), args.exclusive)
