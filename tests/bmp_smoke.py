# SPDX-License-Identifier: MIT OR Apache-2.0
"""Check BMP CLI probe, transforms, encoding and exclusive output."""

import argparse
import json
from pathlib import Path
from struct import pack
from subprocess import PIPE, Popen, run
from tempfile import TemporaryDirectory


def fixture(width, signed_height, rgba=False, reserved=False):
    height = abs(signed_height)
    depth = 32 if rgba or reserved else 24
    step = depth // 8
    stride = (width * step + 3) & ~3
    rgb_row = width * (4 if rgba else 3)
    mask = pack("<IIIII", 0xff0000, 0xff00, 0xff, 0xff000000, 0x73524742) + bytes(64) if rgba else b""
    size = 54 + len(mask)
    dib = pack("<IiiHHIIiiII", 40 + len(mask), width, signed_height, 1, depth, 3 if rgba else 0,
               stride * height, 0, 0, 0, 0)
    rows = bytearray(stride * height)
    expected = bytearray(rgb_row * height)
    for y in range(height):
        stored = y if signed_height < 0 else height - y - 1
        for x in range(width):
            rgb = ((7 * x + 11 * y) & 255, (19 * x + 37 * y) & 255, (29 * x + 41 * y) & 255)
            alpha = (53 * x + 7 * y) & 255
            i = stored * stride + x * step
            sample = bytes(reversed(rgb))
            rows[i:i + step] = sample + (bytes([alpha]) if step == 4 else b"")
            i = y * rgb_row + x * (4 if rgba else 3)
            expected[i:i + (4 if rgba else 3)] = bytes((*rgb, alpha) if rgba else rgb)
    return pack("<2sIHHI", b"BM", size + len(rows), 0, 0, size) + dib + mask + rows, bytes(expected)


def ppm(width, height, pixels):
    return f"P6\n{width} {height}\n255\n".encode() + pixels


def pam(width, height, pixels):
    return f"P7\nWIDTH {width}\nHEIGHT {height}\nDEPTH 4\nMAXVAL 255\nTUPLTYPE RGB_ALPHA\nENDHDR\n".encode() + pixels


def execute(dmiv, *args, code=0):
    result = run([dmiv, *map(str, args)], capture_output=True, check=False, timeout=35)
    assert result.returncode == code, (args, result.returncode, result.stderr)
    return result


def wide_fixture(width, height, step):
    # More than two 1 MiB blocks with a different row pattern at every boundary.
    plain = [bytes((29 * i + 7 * y) & 255 for i in range(768)) for y in range(256)]
    rows = bytearray()
    expected = bytearray()
    stride = (width * step + 3) & ~3
    for y in range(height):
        pattern = plain[y & 255]
        rgb = (pattern * (width * 3 // len(pattern) + 1))[:width * 3]
        expected.extend(rgb)
        bgr = bytearray(stride)
        bgr[0:width * step:step] = rgb[2::3]
        bgr[1:width * step:step] = rgb[1::3]
        bgr[2:width * step:step] = rgb[0::3]
        rows.extend(bgr)
    if step == 4:
        rows = b"".join(rows[y * stride:(y + 1) * stride] for y in reversed(range(height)))
    signed_height = -height if step == 3 else height
    header = pack("<2sIHHIIiiHHIIiiII", b"BM", 54 + len(rows), 0, 0, 54, 40, width, signed_height,
                  1, step * 8, 0, len(rows), 0, 0, 0, 0)
    return header + rows, bytes(expected)


def verify(dmiv, directory, exclusive):
    source = directory / "nguồn.bmp"
    image = directory / "đích.pnm"
    encoded = directory / "đích.bmp"
    for bits, height, rgba in ((24, 2, False), (24, -2, False), (32, 2, False), (32, -2, True)):
        data, pixels = fixture(7, height, rgba, bits == 32 and not rgba)
        source.write_bytes(data)
        metadata = json.loads(execute(dmiv, "probe", source).stdout)
        assert metadata["container"] == "bmp" and metadata["size_bytes"] == len(data)
        assert metadata["image"] == {"width": 7, "height": 2, "components": 4 if rgba else 3, "sample_depth": 8}
        writer = pam if rgba else ppm
        execute(dmiv, "image-decode", source, image)
        expected = writer(7, 2, pixels)
        assert image.read_bytes() == expected
        execute(dmiv, "bmp-encode", image, encoded)
        execute(dmiv, "bmp-encode", image, encoded, code=1)
        image.unlink()
        execute(dmiv, "image-decode", encoded, image)
        assert image.read_bytes() == expected
        image.unlink()
        encoded.unlink()

    for step in (3, 4):
        width, height = 1027, 757
        data, pixels = wide_fixture(width, height, step)
        source.write_bytes(data)
        execute(dmiv, "image-decode", source, image)
        assert image.read_bytes() == ppm(width, height, pixels)
        image.unlink()

    data, pixels = fixture(7, 2)
    source.write_bytes(data)
    execute(dmiv, "image-crop", source, 1, 1, 2, 1, image)
    assert image.read_bytes() == ppm(2, 1, pixels[24:30])
    image.unlink()
    execute(dmiv, "image-resize", source, 1, 1, image)
    reduced = bytes((sum(pixels[channel::3]) + 7) // 14 for channel in range(3))
    assert image.read_bytes() == ppm(1, 1, reduced)
    image.unlink()
    execute(dmiv, "image-over", source, source, 0, 0, image)
    assert image.read_bytes() == pam(7, 2, b"".join(pixels[i:i + 3] + b"\xff" for i in range(0, len(pixels), 3)))
    image.unlink()

    source.write_bytes(data[:-1])
    assert json.loads(execute(dmiv, "probe", source).stdout)["image"]["width"] == 7
    execute(dmiv, "image-decode", source, image, code=1)
    assert not image.exists() and not list(directory.glob("*.dmiv-tmp-*"))
    source.write_bytes(data)
    if exclusive:
        workers = []
        for _ in range(4):
            workers.append(Popen([dmiv, "image-decode", source, image], stdout=PIPE, stderr=PIPE))
        for worker in workers:
            worker.communicate(timeout=30)
        assert sorted(worker.returncode for worker in workers) == [0, 1, 1, 1]
        assert image.read_bytes() == ppm(7, 2, pixels)
        assert not list(directory.glob("*.dmiv-tmp-*"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dmiv", type=Path)
    parser.add_argument("--exclusive", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="BMP kiểm tra ") as directory:
        verify(args.dmiv.resolve(), Path(directory), args.exclusive)
    print("PASS BMP probe, scanlines, transforms, encoding and destination checks")
