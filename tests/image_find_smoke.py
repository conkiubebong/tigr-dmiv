# SPDX-License-Identifier: MIT OR Apache-2.0
"""Verify the screenshot workflow, similarity boundary and region coordinates."""

import argparse
import json
from pathlib import Path
from struct import pack
from subprocess import run
from tempfile import TemporaryDirectory
from zlib import compress, crc32


def png(width, height, rgba):
    def chunk(label, body):
        return pack(">I", len(body)) + label + body + pack(">I", crc32(label + body))

    stride = width * 4
    filtered = b"".join(b"\0" + rgba[y * stride:(y + 1) * stride] for y in range(height))
    header = pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", compress(filtered)) + chunk(b"IEND", b"")


def execute(dmiv, *args, code=0):
    result = run([dmiv, *map(str, args)], capture_output=True, check=False, timeout=30)
    assert result.returncode == code, (args, result.returncode, result.stderr)
    return result.stdout


def find(dmiv, screen, image, *options):
    return json.loads(execute(dmiv, "image-find", screen, image, *options))


def verify_png(dmiv, directory):
    w, h = 11, 7
    tw, th = 3, 2
    coords = ((5, 1), (7, 5))
    screen, icon, crop, gray = (directory / filename for filename in
                                ("màn hình.png", "nút.png", "tách.pam", "xám.pgm"))
    canvas = bytearray(b"\x11\x47\x25\xff" * w * h)
    rgb = bytes((91 + 23 * i) & 255 for i in range(tw * th * 3))
    pixels = b"".join(rgb[i:i + 3] + b"\xff" for i in range(0, len(rgb), 3))
    for x, y in coords:
        for row in range(th):
            start = ((y + row) * w + x) * 4
            canvas[start:start + tw * 4] = pixels[row * tw * 4:(row + 1) * tw * 4]
    screen.write_bytes(png(w, h, canvas))
    # The exact path compares visible sample channels independently of stored alpha.
    icon.write_bytes(png(tw, th, b"".join(pixels[i:i + 3] + b"\x80" for i in range(0, len(pixels), 4))))
    exact = {"found": True, "x": 5, "y": 1, "width": 3, "height": 2, "score": 100, "sad": 0}
    assert find(dmiv, screen, icon) == exact
    assert find(dmiv, screen, icon, "--roi", 6, 4, 5, 3) == dict(exact, x=7, y=5)
    assert find(dmiv, screen, icon, "--roi", 0, 0, 2, 2) == {"found": False}
    execute(dmiv, "image-crop", screen, *coords[0], tw, th, crop)
    assert find(dmiv, screen, crop) == exact
    execute(dmiv, "image-gray", screen, gray)
    expected = bytes((77 * canvas[i] + 150 * canvas[i + 1] + 29 * canvas[i + 2] + 128) >> 8
                     for i in range(0, len(canvas), 4))
    assert gray.read_bytes() == f"P5\n{w} {h}\n255\n".encode() + expected
    execute(dmiv, "image-gray", screen, gray, code=1)

    # A one-channel error of 10 on 18 channels yields 99.78% rounded down.
    perturbed = bytes([pixels[0] + 10]) + pixels[1:]
    icon.write_bytes(png(tw, th, perturbed))
    assert find(dmiv, screen, icon) == {"found": False}
    assert find(dmiv, screen, icon, "--min-score", "99.78%") == dict(exact, score=99.78, sad=10)
    assert find(dmiv, screen, icon, "--min-score", "99.79") == {"found": False}
    for flags in (("--min-score", "100.01"), ("--min-score", "90.123"), ("--roi", 0, 0, 99, 7),
                  ("--roi", 0, 0, 0, 0), ("--gray", "--gray"), ("--roi", 1, 2)):
        assert not execute(dmiv, "image-find", screen, icon, *flags, code=1)

    # These two colors have the same weighted gray sample and differ in RGB.
    screen.write_bytes(png(1, 1, b"\x96\0\0\xff"))
    icon.write_bytes(png(1, 1, b"\0\x4d\0\xff"))
    assert find(dmiv, screen, icon) == {"found": False}
    assert find(dmiv, screen, icon, "--gray") == dict(exact, x=0, y=0, width=1, height=1)


def verify_raw(dmiv, directory):
    source, decoded = directory / "raw.bin", directory / "decoded.pnm"
    cases = [
        (1, b"\x19\x7f\xea\x80", b"\x19\x7f\xea\x80", 4),
        (2, b"\x19\x7f\xea\x00", b"\x19\x7f\xea", 3),
        (3, b"\x19\x7f\xea", b"\x19\x7f\xea", 3),
        (4, pack("<H", 0xf81f), b"\xff\x00\xff", 3),
        (5, b"\xea\x7f\x19\x80", b"\x19\x7f\xea\x80", 4),
        (43, pack("<I", 1023 | (512 << 10) | (2 << 30)), b"\xff\x80\x00\xaa", 4),
    ]
    for kind, pixels, expected, channels in cases:
        for extension in (b"", pack("<I", 1)):
            source.write_bytes(pack("<III", 2, 1, kind) + extension + pixels * 2)
            execute(dmiv, "screencap-decode", source, decoded)
            header = (b"P6\n2 1\n255\n" if channels == 3 else
                      b"P7\nWIDTH 2\nHEIGHT 1\nDEPTH 4\nMAXVAL 255\nTUPLTYPE RGB_ALPHA\nENDHDR\n")
            assert decoded.read_bytes() == header + expected * 2
            decoded.unlink()
    for malformed in (b"", pack("<III", 1, 1, 22) + bytes(8), pack("<III", 2, 1, 1) + bytes(7),
                      pack("<III", 2**31, 2**31, 1)):
        source.write_bytes(malformed)
        assert not execute(dmiv, "screencap-decode", source, decoded, code=1)
        assert not decoded.exists()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dmiv", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="Kiểm tra screencap ") as directory:
        verify_png(args.dmiv.resolve(), Path(directory))
        verify_raw(args.dmiv.resolve(), Path(directory))
    print("PASS Android PNG and raw conversion, grayscale, crop, ROI, ties and exact score threshold")
