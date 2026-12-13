# SPDX-License-Identifier: MIT OR Apache-2.0
"""Check PCM joins against exact integer arithmetic and optional FFmpeg."""

import argparse
import json
import random
import struct
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

PCM = bytes.fromhex("0100000000001000800000aa00389b71")
RAW_FORMAT = {1: "u8", 2: "s16le", 3: "s24le", 4: "s32le"}


def chunk(kind, payload):
    return (
        kind + struct.pack("<I", len(payload)) + payload + b"\x00" * (len(payload) & 1)
    )


def riff(body):
    return b"RIFF" + struct.pack("<I", len(body) + 4) + b"WAVE" + body


def pcm_format(width, channels, rate=48000, depth=None, mask=None, tag=1):
    stride = width * channels
    common = struct.pack(
        "<HHIIHH",
        0xFFFE if depth is not None else tag,
        channels,
        rate,
        rate * stride,
        stride,
        width * 8,
    )
    if depth is not None:
        return common + struct.pack("<HHI", 22, depth, mask) + PCM
    return common


def pack_samples(values, width, depth):
    shift = 8 * width - depth
    return b"".join(
        ((v << shift) + (128 if width == 1 else 0)).to_bytes(
            width, "little", signed=width != 1
        )
        for frame in values
        for v in frame
    )


def unpack_samples(payload, width, depth):
    shift = 8 * width - depth
    return [
        (
            int.from_bytes(payload[i : i + width], "little", signed=width != 1)
            - (128 if width == 1 else 0)
        )
        >> shift
        for i in range(0, len(payload), width)
    ]


def rf64_header(fmt, payload_size, sample_count, extra=b"", table=b""):
    data = b"data" + b"\xff" * 4
    ds_size = 28 + len(table)
    body = extra + chunk(b"fmt ", fmt) + data
    size = 4 + ds_size + 8 + len(body) + payload_size + (payload_size & 1)
    ds64 = (
        struct.pack("<QQQI", size, payload_size, sample_count, len(table) // 12) + table
    )
    return b"RF64" + b"\xff" * 4 + b"WAVE" + chunk(b"ds64", ds64) + body


def frames(rng, length, channels, depth):
    edge = 1 << (depth - 1)
    limits = (-edge, edge - 1, -1, 0, 1)
    return [
        tuple(
            limits[(i + c) % len(limits)] if i < 5 else rng.randrange(-edge, edge)
            for c in range(channels)
        )
        for i in range(length)
    ]


def expected(left, right, overlap, start):
    start = len(left) - overlap if start is None else start
    joined = list(left[:start])
    for i in range(overlap):
        samples = []
        for a, b in zip(left[start + i], right[i]):
            value = a * (overlap - i - 1) + b * i
            samples.append(-(abs(value) // overlap) if value < 0 else value // overlap)
        joined.append(samples)
    return joined + right[overlap:]


def _parts(result):
    assert result[:4] == b"RIFF" and result[8:12] == b"WAVE"
    assert struct.unpack_from("<I", result, 4)[0] == len(result) - 8
    assert result[12:16] == b"fmt "
    fmt_size = struct.unpack_from("<I", result, 16)[0]
    data_at = 20 + fmt_size
    assert result[data_at : data_at + 4] == b"data"
    length = struct.unpack_from("<I", result, data_at + 4)[0]
    payload = result[data_at + 8 : data_at + 8 + length]
    assert len(payload) == length
    assert result[data_at + 8 + length :] == b"\x00" * (length & 1)
    return result[20:data_at], payload


def command(binary, left, right, output, overlap, start=None):
    args = [binary, "wav-transition", left, right, output, "--samples", str(overlap)]
    if start is not None:
        args.extend(("--start", str(start)))
    return args


def run(cmd, **kwargs):
    return subprocess.run(cmd, capture_output=True, timeout=30, check=True, **kwargs)


def case(
    binary,
    root,
    width,
    channels,
    depth,
    mask,
    overlap,
    start,
    ffmpeg=None,
    rf64=False,
    seed=454,
    left_frames=71,
    right_frames=60,
):
    rng = random.Random(seed)
    a = frames(rng, left_frames, channels, depth)
    b = frames(rng, right_frames, channels, depth)
    fmt = pcm_format(
        width, channels, depth=depth if mask is not None else None, mask=mask
    )
    raw_a = pack_samples(a, width, depth)
    raw_b = pack_samples(b, width, depth)
    left = root / "a.wav"
    right = root / "b.wav"
    target = root / "result.wav"
    if rf64:
        table = b"LIST" + struct.pack("<Q", 3)
        header = rf64_header(
            fmt, len(raw_a), len(a), b"LIST" + b"\xff" * 4 + b"abc\x00", table
        )
        left.write_bytes(header + raw_a + b"\x00" * (len(raw_a) & 1))
        probe = json.loads(run([binary, "probe", left]).stdout)
        assert probe["container"] == "wave" and probe["tracks"][0][
            "duration_ticks"
        ] == len(a)
    else:
        left.write_bytes(
            riff(chunk(b"JUNK", b"odd") + chunk(b"fmt ", fmt) + chunk(b"data", raw_a))
        )
    # RIFF permits unknown chunks within the declared size and validates their padding.
    right.write_bytes(
        riff(chunk(b"fmt ", fmt) + chunk(b"data", raw_b) + chunk(b"JUNK", b"post!"))
    )
    output = run(command(binary, left, right, target, overlap, start))
    assert output.stdout == b"" and output.stderr == b""
    got_fmt, samples = _parts(target.read_bytes())
    assert got_fmt[2:16] == fmt[2:16]
    if mask is not None:
        assert got_fmt == fmt
    value = expected(a, b, overlap, start)
    assert samples == pack_samples(value, width, depth)
    target.unlink()
    if ffmpeg is None or overlap == 0 or rf64:
        return None
    graph = f"[0:a][1:a]acrossfade=ns={overlap}:c1=tri:c2=tri"
    if start is not None:
        graph = f"[0:a]atrim=end_sample={start + overlap}[left];[left][1:a]acrossfade=ns={overlap}:c1=tri:c2=tri"
    form = RAW_FORMAT[width]
    reference = run(
        [
            ffmpeg,
            "-v",
            "error",
            "-i",
            left,
            "-i",
            right,
            "-filter_complex",
            graph,
            "-c:a",
            "pcm_" + form,
            "-f",
            form,
            "pipe:1",
        ]
    ).stdout
    got = unpack_samples(samples, width, depth)
    ref = unpack_samples(reference, width, depth)
    assert len(got) == len(ref)
    diff = max(abs(a - b) for a, b in zip(got, ref))
    assert diff <= 1, (width, channels, depth, diff)
    return diff


def reject(binary, root):
    left = root / "a.wav"
    right = root / "b.wav"
    target = root / "result.wav"
    fmt = pcm_format(2, 2)
    audio = b"\x01" * 24
    good = riff(chunk(b"fmt ", fmt) + chunk(b"data", audio))
    right.write_bytes(good)
    rf = rf64_header(fmt, len(audio), 99) + audio
    bad = [
        good[:-1],
        b"noise",
        good[:4] + b"\x00" * 4 + good[8:],
        riff(chunk(b"data", audio)),
        riff(chunk(b"fmt ", fmt) + chunk(b"data", audio[:3])),
        riff(chunk(b"fmt ", fmt) + chunk(b"fmt ", fmt) + chunk(b"data", audio)),
        riff(chunk(b"fmt ", fmt) + chunk(b"data", audio) + chunk(b"data", audio)),
        riff(chunk(b"fmt ", pcm_format(4, 2, tag=3)) + chunk(b"data", audio)),
        riff(chunk(b"fmt ", pcm_format(2, 2, rate=44100)) + chunk(b"data", audio)),
        riff(
            chunk(b"fmt ", pcm_format(2, 2, depth=16, mask=0xC)) + chunk(b"data", audio)
        ),
        riff(
            chunk(b"fmt ", pcm_format(2, 2, depth=5, mask=0x7)) + chunk(b"data", audio)
        ),
        rf,
        rf[:12] + b"JUNK" + rf[16:],
    ]
    for value in bad:
        left.write_bytes(value)
        result = subprocess.run(
            command(binary, left, right, target, 2),
            check=False,
            capture_output=True,
            timeout=15,
        )
        assert result.returncode != 0 and result.stderr and not target.exists()
    left.write_bytes(good)
    for options in (
        [],
        ["--samples"],
        ["--samples", "7"],
        ["--samples", "2", "--start", "5"],
        ["--samples", "0", "--start", "9223372036854775808"],
        ["--samples", "1", "--samples", "1"],
    ):
        result = subprocess.run(
            [binary, "wav-transition", left, right, target, *options],
            check=False,
            capture_output=True,
            timeout=15,
        )
        assert result.returncode != 0 and not target.exists()
    target.write_bytes(b"keep existing output")
    held = subprocess.run(
        command(binary, left, right, target, 2),
        check=False,
        capture_output=True,
        timeout=15,
    )
    assert held.returncode != 0 and target.read_bytes() == b"keep existing output"
    target.unlink()


def native_boundaries(binary, root):
    # Cross the native blend block, with a different length on each side.
    case(
        binary, root, 2, 2, 16, None, 262147, 2, left_frames=262153, right_frames=262150
    )
    left, right, out = root / "a.wav", root / "b.wav", root / "result.wav"
    args = command(binary, left, right, out, 262147, 2)
    with (
        subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as first,
        subprocess.Popen(
            args, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        ) as second,
    ):
        first.communicate(timeout=15)
        second.communicate(timeout=15)
        assert sorted((first.returncode, second.returncode)) == [0, 1]
    assert out.is_file()
    assert {path.name for path in root.iterdir()} == {"a.wav", "b.wav", "result.wav"}


def sparse_rf64(binary, root):
    fmt = pcm_format(1, 1)
    large = root / "sparse.wav"
    small = root / "small.wav"
    out = root / "sparse-cut.wav"
    samples = (1 << 32) + 17
    header = rf64_header(fmt, samples, samples)
    with large.open("wb") as file:
        file.write(header + b"\x81\x82\x83")
        file.seek(len(header) + samples - 2)
        file.write(b"\x60\x70\x00")
    small.write_bytes(riff(chunk(b"fmt ", fmt) + chunk(b"data", b"\x80\x90\xa0")))
    probe = json.loads(run([binary, "probe", large]).stdout)
    assert (
        probe["container"] == "wave" and probe["tracks"][0]["duration_ticks"] == samples
    )
    # Tail overlap computes a prefix larger than UINT32. An explicit early
    # start can skip that entire sparse region without copying it.
    run(command(binary, large, small, out, 2, 1))
    assert _parts(out.read_bytes())[1] == b"\x81\x81\x88\xa0"
    out.unlink()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("--ffmpeg", type=Path)
    parser.add_argument("--native", action="store_true")
    parser.add_argument("--sparse", action="store_true")
    args = parser.parse_args()
    binary = args.binary.resolve()
    with TemporaryDirectory(prefix="dmiv âm thanh ") as work:
        root = Path(work)
        diffs = []
        for width, channels, depth, mask in (
            (1, 1, 8, None),
            (2, 2, 16, None),
            (3, 1, 24, None),
            (4, 2, 32, None),
            (2, 6, 12, 0x3F),
            (4, 1, 20, 4),
            (1, 1, 5, 4),
        ):
            for overlap, start in ((0, 3), (1, 0), (19, None), (53, 9)):
                ffmpeg = args.ffmpeg if depth == width * 8 else None
                observed = case(
                    binary, root, width, channels, depth, mask, overlap, start, ffmpeg
                )
                if observed is not None:
                    diffs.append(observed)
        case(binary, root, 2, 2, 16, None, 0, None, left_frames=0, right_frames=0)
        case(binary, root, 3, 1, 24, 4, 29, None, rf64=True)
        reject(binary, root)
        if args.native:
            native_boundaries(binary, root)
        if args.sparse:
            sparse_rf64(binary, root)
    message = f" and FFmpeg (maximum difference {max(diffs)} LSB)" if diffs else ""
    print("PASS PCM cuts and fades, valid bits, RIFF/RF64, malformed inputs" + message)


if __name__ == "__main__":
    main()
