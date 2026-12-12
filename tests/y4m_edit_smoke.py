# SPDX-License-Identifier: MIT OR Apache-2.0
"""Verify lossless YUV4MPEG2 crop, trim and vertical flip."""

import argparse
from pathlib import Path
from random import Random
from subprocess import PIPE, Popen, run
from tempfile import TemporaryDirectory


def execute(*args, ok=True):
    result = run(args, stdout=PIPE, stderr=PIPE, check=False, timeout=120)
    if ok:
        assert result.returncode == 0, (args, result.returncode, result.stderr)
    return result


def make_video(path, shape, color, formats, size, count, *, tagged=True, interlace="p"):
    width, height = shape
    rng = Random(29 + width)
    header = f"YUV4MPEG2 H{height} W{width} F30000:1001 I{interlace} A8:9 C{color} XCOLORRANGE=LIMITED\n".encode()
    fields = [((width + x - 1) // x, (height + y - 1) // y) for x, y in formats]
    frames = []
    with path.open("wb") as file:
        file.write(header)
        for n in range(count):
            marker = f"FRAME Xsource={n}\n".encode() if tagged else b"FRAME\n"
            planes = [rng.randbytes(cols * rows * size) for cols, rows in fields]
            if size == 2:
                depth = int(color[4:])
                mask = (1 << (depth - 8)) - 1
                planes = [bytes(byte & (mask if i % 2 else 255) for i, byte in enumerate(p)) for p in planes]
            file.write(marker)
            for plane in planes:
                file.write(plane)
            frames.append((marker, planes))
    return header, frames


def crop_oracle(frames, shape, formats, size, crop, flip=False):
    x, y, width, height = crop
    source_width, _ = shape
    for marker, planes in frames:
        chunks = []
        for plane, (sx, sy) in zip(planes, formats):
            row = x // sx * size
            stride = (source_width + sx - 1) // sx * size
            row_bytes = (width + sx - 1) // sx * size
            rows = (height + sy - 1) // sy
            positions = range(rows - 1, -1, -1) if flip else range(rows)
            start = y // sy * stride + row
            chunks.append(b"".join(plane[start + j * stride:start + j * stride + row_bytes] for j in positions))
        yield marker, b"".join(chunks)


def output_bytes(header, frames):
    return header + b"".join(marker + payload for marker, payload in frames)


def expect_failure(dmiv, source, target, options, error):
    result = execute(dmiv, "y4m-edit", source, target, *options, ok=False)
    assert result.returncode == 1 and error in result.stderr, (options, result.returncode, result.stderr)
    assert not target.exists() and not list(target.parent.glob("*.dmiv-tmp-*"))


def cases(dmiv, root, ffmpeg):
    formats420 = [(1, 1), (2, 2), (2, 2)]
    inputs = [
        ("420mpeg2", "yuv420p", (19, 11), (2, 2, 13, 7), formats420, 1, False),
        ("420jpeg", "yuv420p", (24, 15), (4, 2, 17, 10), formats420, 1, True),
        ("420", "yuv420p", (17, 13), (2, 4, 15, 7), formats420, 1, False),
        ("420p9", "yuv420p9le", (20, 10), (4, 2, 12, 8), formats420, 2, True),
        ("420paldv", None, (24, 16), (4, 2, 18, 10), formats420, 1, False),
        ("411", None, (32, 11), (8, 1, 19, 7), [(1, 1), (4, 1), (4, 1)], 1, True),
        ("422p10", "yuv422p10le", (22, 13), (4, 3, 13, 8), [(1, 1), (2, 1), (2, 1)], 2, True),
        ("422p12", "yuv422p12le", (19, 13), (0, 1, 17, 7), [(1, 1), (2, 1), (2, 1)], 2, True),
        ("444p14", "yuv444p14le", (15, 13), (3, 2, 11, 8), [(1, 1)] * 3, 2, True),
        ("444p16", "yuv444p16le", (17, 13), (3, 2, 11, 10), [(1, 1)] * 3, 2, True),
        ("444alpha", None, (13, 7), (1, 2, 8, 3), [(1, 1)] * 4, 1, True),
        ("mono", "gray", (17, 21), (2, 7, 13, 9), [(1, 1)], 1, True),
        ("mono16", "gray16le", (15, 11), (3, 1, 8, 7), [(1, 1)], 2, True),
    ]
    for color, pix_fmt, shape, crop, formats, size, flip in inputs:
        src = root / f"{color}.y4m"
        dst = root / f"result-{color}.y4m"
        header, frames = make_video(src, shape, color, formats, size, 5)
        option = ["--flip-v"] if flip else []
        execute(dmiv, "y4m-edit", src, dst, "--crop", *map(str, crop), *option, "--trim", "1", "3")
        selected = list(crop_oracle(frames[1:4], shape, formats, size, crop, flip))
        width, height = shape
        x, y, new_width, new_height = crop
        output_header = header.replace(f"H{height} W{width} ".encode(), f"H{new_height} W{new_width} ".encode())
        assert dst.read_bytes() == output_bytes(output_header, selected), color
        if ffmpeg and pix_fmt:
            filters = f"trim=start_frame=1:end_frame=4,crop={new_width}:{new_height}:{x}:{y}:exact=1"
            if flip:
                filters += ",vflip"
            raw = execute(ffmpeg, "-nostdin", "-v", "error", "-i", src, "-vf", filters,
                          "-fps_mode", "passthrough", "-threads:v", "1", "-pix_fmt", pix_fmt, "-f", "rawvideo", "-")
            assert raw.stdout == b"".join(payload for _, payload in selected), color


def boundaries(dmiv, root, exclusive):
    shape = (1280, 720)
    formats = [(1, 1), (2, 2), (2, 2)]
    source = root / "blocks.y4m"
    target = root / "flipped.y4m"
    header, frames = make_video(source, shape, "420mpeg2", formats, 1, 2)
    expected = output_bytes(header, crop_oracle(frames, shape, formats, 1, (0, 0, *shape), True))
    execute(dmiv, "y4m-edit", source, target, "--flip-v")
    assert target.read_bytes() == expected and len(expected) > 1048576
    bad = root / "bad.y4m"
    missing = root / "missing.y4m"
    bad.write_bytes(source.read_bytes()[:-5])
    expect_failure(dmiv, bad, missing, ("--flip-v",), b"truncated Y4M")
    execute(dmiv, "y4m-edit", bad, missing, "--trim", "0", "1")
    assert missing.read_bytes() == output_bytes(header, crop_oracle(frames[:1], shape, formats, 1, (0, 0, *shape)))
    missing.unlink()
    for options, error in [
        (("--trim", "1", "2"), b"ended before"),
        (("--trim", "2", "1"), b"ended before"),
        (("--trim", "0", "0"), b"positive frame count"),
        (("--crop", "1", "0", "2", "2"), b"chroma grid"),
        (("--crop", "0", "0", "1290", "720"), b"outside the frame"),
        (("--crop", "0", "0", "8", "3", "--flip-v"), b"symmetric"),
        (("--crop", "0", "0", "0", "0"), b"positive"),
        (("--flip-v", "--flip-v"), b"repeated"),
        (("--flip-v", "--foo"), b"invalid"),
    ]:
        expect_failure(dmiv, source, missing, options, error)
    for payload, error in [
        (b"YUV4MPEG2 W8 H4 W8 Ip\nFRAME\n", b"duplicate"),
        (b"YUV4MPEG2 W8 H4 Cxyz Ip\nFRAME\n", b"chroma format"),
        (b"YUV4MPEG2 W8 H4 It\nFRAME\n", b"interlaced"),
        (b"YUV4MPEG2 W8 H4 F1:0\nFRAME\n", b"ratio"),
        (b"YUV4MPEG2 W8 H4 Ip X" + bytes([49]) * 4096, b"4096"),
        (b"YUV4MPEG2 W8 H4 Ip\nBROKEN\n" + bytes(48), b"frame marker"),
        (b"YUV4MPEG2 W8 H4 Ip\nFRAME I1pp\n" + bytes(48), b"frame tag"),
        (b"YUV4MPEG2 W2147483647 H2147483647 C444p16\nFRAME\n" + bytes(48), b"truncated"),
    ]:
        bad.write_bytes(payload)
        expect_failure(dmiv, bad, missing, (), error)
    for tag in (b"Ip C420paldv", b"I?"):
        bad.write_bytes(b"YUV4MPEG2 W8 H4 " + tag + b" Xvalue\nFRAME\n" + bytes(48))
        expect_failure(dmiv, bad, missing, ("--flip-v",), b"requires progressive")
    # Omitted chroma defaults to 4:2:0. Preserve the stream and frame tags verbatim.
    source_bytes = b"YUV4MPEG2 W8 H4 F0:0 A0:1 Xvalue\nFRAME Xmeta=keep\n" + bytes(range(48))
    bad.write_bytes(source_bytes)
    execute(dmiv, "y4m-edit", bad, missing)
    assert missing.read_bytes() == source_bytes
    missing.unlink()
    previous = execute(dmiv, "y4m-edit", source, target, ok=False)
    assert previous.returncode == 1 and b"already exists" in previous.stderr and target.read_bytes() == expected
    if exclusive:
        command = [dmiv, "y4m-edit", source, missing, "--flip-v"]
        with Popen(command, stdout=PIPE, stderr=PIPE) as first, Popen(command, stdout=PIPE, stderr=PIPE) as second:
            errors = [first.communicate(timeout=30)[1], second.communicate(timeout=30)[1]]
            assert sorted([first.returncode, second.returncode]) == [0, 1], errors
        assert missing.read_bytes() == expected
    assert not list(root.glob("*.dmiv-tmp-*"))


def sparse_clip(dmiv, root):
    """A cropped selected frame beyond 4 GiB, with variable-length frame tags."""
    width, height = 4096, 2304
    frame_bytes = width * height * 3 // 2
    source = root / "sparse.y4m"
    target = root / "sparse-clip.y4m"
    with source.open("wb") as video:
        video.write(f"YUV4MPEG2 W{width} H{height} F25:1 Ip C420mpeg2\n".encode())
        for frame in range(305):
            video.write(f"FRAME Xindex={frame}\n".encode())
            if frame == 304:
                assert video.tell() > 2**32
                video.write(b"\x20")
                video.seek(frame_bytes - 1, 1)
            else:
                video.seek(frame_bytes, 1)
        video.truncate()
    execute(dmiv, "y4m-edit", source, target, "--trim", "304", "1", "--crop", "0", "0", "16", "10")
    expected = b"YUV4MPEG2 W16 H10 F25:1 Ip C420mpeg2\nFRAME Xindex=304\n\x20" + bytes(239)
    assert target.read_bytes() == expected
    print("PASS Y4M sparse frame beyond 4 GiB")


def decode_and_edit(dmiv, root, ffmpeg):
    source = root / "capture.mp4"
    raw = root / "capture.y4m"
    target = root / "capture-clip.y4m"
    execute(ffmpeg, "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=128x96:rate=15",
            "-frames:v", "12", "-c:v", "libx264", "-profile:v", "baseline", "-pix_fmt", "yuv420p",
            "-x264-params", "bframes=0:threads=1", source)
    execute(dmiv, "avc-decode", source, "0", raw, "15", "1")
    execute(dmiv, "y4m-edit", raw, target, "--trim", "3", "5", "--crop", "8", "4", "104", "80", "--flip-v")
    reference = execute(ffmpeg, "-nostdin", "-v", "error", "-i", source, "-vf",
                        "trim=start_frame=3:end_frame=8,crop=104:80:8:4:exact=1,vflip",
                        "-fps_mode", "passthrough", "-threads:v", "1", "-f", "rawvideo", "-").stdout
    header = b"YUV4MPEG2 W104 H80 F15:1 Ip A0:0 C420mpeg2\n"
    frame_size = 104 * 80 * 3 // 2
    assert len(reference) == 5 * frame_size
    expected = header + b"".join(b"FRAME\n" + reference[i:i + frame_size] for i in range(0, len(reference), frame_size))
    assert target.read_bytes() == expected
    print("PASS MP4 AVC decode through the Y4M edit pipeline")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dmiv", type=Path)
    parser.add_argument("--ffmpeg", type=Path)
    parser.add_argument("--exclusive", action="store_true")
    parser.add_argument("--sparse", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="DMIV Y4M ảnh ") as temp:
        root = Path(temp)
        cases(args.dmiv.resolve(), root, args.ffmpeg.resolve() if args.ffmpeg else None)
        boundaries(args.dmiv.resolve(), root, args.exclusive)
        if args.ffmpeg:
            decode_and_edit(args.dmiv.resolve(), root, args.ffmpeg.resolve())
        if args.sparse:
            sparse_clip(args.dmiv.resolve(), root)
    print("PASS lossless Y4M crop, trim, vertical flip, plane formats, metadata and publication")
