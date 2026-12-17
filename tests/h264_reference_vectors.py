# SPDX-License-Identifier: MIT OR Apache-2.0
"""Progressive CAVLC fixtures with independently known I420 reference pictures."""
from pathlib import Path
import sys

from h264_weight_vectors import Bits, slice_start


WIDTH, HEIGHT = 32, 16


def parameter_sets(width, height, references):
    bits = Bits()
    for value in (66, 0, 40):
        bits.u(value, 8)
    for value in (0, 0, 2, references):
        bits.ue(value)
    bits.u(0)
    bits.ue(width // 16 - 1)
    bits.ue(height // 16 - 1)
    for flag in (1, 1, 0, 0):
        bits.u(flag)
    sps = bits.nal(0x67)
    bits = Bits()
    for value in (0, 0):
        bits.ue(value)
    bits.u(0, 2)
    for value in (0, 0, 0):
        bits.ue(value)
    bits.u(0, 3)
    for value in (0, 0, 0):
        bits.se(value)
    bits.u(1)
    bits.u(0, 2)
    return sps + bits.nal(0x68)


def marking(bits, operations):
    bits.u(operations is not None)
    if operations is not None:
        for operation, *arguments in operations:
            bits.ue(operation)
            for argument in arguments:
                bits.ue(argument)
        bits.ue(0)


def image(width, height, seed):
    planes = []
    for divisor, shift in ((1, 31), (2, 73), (2, 157)):
        w, h = width // divisor, height // divisor
        ramp = bytes((seed * shift + 3 * x) % 256 for x in range(512))
        repeats = (w + 255) // 256
        starts = ((y * 19) % 256 for y in range(h))
        planes.append(b"".join((ramp[start:start + 256] * repeats)[:w] for start in starts))
    return tuple(planes)


def intra(frame_num, planes, *, width=WIDTH, height=HEIGHT, idr=False, long_idr=False, operations=None):
    bits = slice_start(0, 2, frame_num)
    if idr:
        bits.ue(0)
        bits.u(0)
        bits.u(long_idr)
    else:
        marking(bits, operations)
    bits.se(0)
    bits.ue(1)
    mbs_wide = width // 16
    for mb in range(mbs_wide * height // 16):
        bits.ue(25)
        bits.align()
        for samples, block in zip(planes, (16, 8, 8)):
            stride = mbs_wide * block
            start = mb // mbs_wide * block * stride + mb % mbs_wide * block
            for y in range(block):
                offset = start + y * stride
                bits.data.extend(samples[offset:offset + block])
    return bits.nal(0x65 if idr else 0x41)


def inter(frame_num, *, first=0, count=2, active=1, modified=(), operations=None,
          indices=None, reference=True, deblocking_idc=1):
    bits = slice_start(first, 0, frame_num)
    bits.u(active != 1)
    if active != 1:
        bits.ue(active - 1)
    bits.u(bool(modified))
    if modified:
        for operation, argument in modified:
            bits.ue(operation)
            bits.ue(argument)
        bits.ue(3)
    if reference:
        marking(bits, operations)
    bits.se(0)
    bits.ue(deblocking_idc)
    if deblocking_idc != 1:
        bits.se(0)
        bits.se(0)
    if indices is None:
        bits.ue(count)
    else:
        for index in indices:
            bits.ue(0)
            bits.ue(0)
            if active == 2:
                bits.u(1 - index)
            elif active > 2:
                bits.ue(index)
            bits.se(0)
            bits.se(0)
            bits.ue(0)
    return bits.nal(0x41 if reference else 0x01)


def blocks(left, right):
    return tuple(b"".join(a[y * w:y * w + w // 2] + b[y * w + w // 2:(y + 1) * w]
                          for y in range(len(a) // w))
                 for a, b, w in zip(left, right, (32, 16, 16)))


def i420(*frames):
    return b"".join(plane for frame in frames for plane in frame)


def valid_vectors():
    a, b, c, g, h = (image(WIDTH, HEIGHT, seed) for seed in (1, 2, 3, 4, 5))
    prefix = parameter_sets(WIDTH, HEIGHT, 3)
    stream = prefix + intra(0, a, idr=True)
    stream += intra(1, b, operations=((4, 3), (3, 0, 2)))
    stream += intra(2, c, operations=((6, 0),))
    d = blocks(a, c)
    stream += inter(3, active=3, modified=((2, 2),), operations=((1, 1), (6, 2)), indices=(0, 2))
    e = blocks(c, d)
    stream += inter(4, active=2, operations=((2, 0),), indices=(0, 1))
    f = blocks(e, d)
    stream += inter(5, active=2, modified=((2, 2), (0, 0)), operations=((4, 1),), indices=(1, 0))
    stream += intra(6, g, operations=((3, 0, 0),))
    stream += intra(7, h, operations=((3, 0, 0), (1, 2)))
    stream += inter(8, modified=((2, 0),), operations=((5,),))
    stream += inter(1)  # MMCO 5 reset the previous frame_num and cleared all long-term entries.
    yield "reference-mmco", stream, i420(a, b, c, d, e, f, g, h, g, g)

    stream = prefix + intra(0, a, idr=True, long_idr=True)
    stream += intra(1, b, operations=((4, 2),))
    stream += inter(2, count=1, modified=((2, 0),), operations=((6, 1),))
    stream += inter(2, first=1, count=1, operations=((6, 1),))
    mixed = blocks(a, b)
    stream += inter(3, modified=((2, 1),), reference=False)
    stream += inter(3, modified=((2, 1),))
    yield "reference-multislice", stream, i420(a, b, mixed, mixed, mixed)

    prefix = parameter_sets(WIDTH, HEIGHT, 2)
    stream = prefix + intra(0, a, idr=True, long_idr=True) + intra(1, b)
    expected = [a, b]
    for frame in range(2, 36):
        number = frame % 16
        if frame == 16:
            stream += inter(number, modified=((1, 14),))  # forward modification reaches wrapped picture 15
        elif frame == 32:
            stream += inter(number, modified=((0, 0),))
        elif frame in (19, 35):
            stream += inter(number, modified=((2, 0),))
            b = a
        elif frame in (20, 34):
            b = c
            stream += intra(number, b)
        else:
            stream += inter(number)
        expected.append(b)
    yield "reference-wrap", stream, i420(*expected)


def deblock_vectors():
    """Two P_Skip slices use different reference pictures at their common edge."""
    for name, width, height in (("vertical", 32, 16), ("horizontal", 16, 32)):
        chroma = bytes((128,)) * (width * height // 4)
        left = (bytes((100,)) * (width * height), chroma, chroma)
        right = (bytes((110,)) * (width * height), chroma, chroma)
        prefix = parameter_sets(width, height, 2)
        prefix += intra(0, left, width=width, height=height, idr=True)
        prefix += intra(1, right, width=width, height=height)
        for idc in (0, 2):
            encoded = prefix + inter(2, count=1, modified=((0, 1),), deblocking_idc=idc)
            encoded += inter(2, first=1, count=1, deblocking_idc=idc)
            # QP 26 and strength 1 give tc0=1. Both p2 and q2 allow
            # filtering, so the clipped p0/q0 delta is 3 and p1/q1 move by 1.
            edge = bytes((101, 103, 107, 109)) if idc == 0 else bytes((100, 100, 110, 110))
            row = bytes((100,)) * 14 + edge + bytes((110,)) * 14
            luma = row * height if name == "vertical" else b"".join(bytes((value,)) * width for value in row)
            yield f"deblock-{name}-{idc}", encoded, i420(left, right, (luma, chroma, chroma)), width, height


def invalid_vectors():
    a = image(WIDTH, HEIGHT, 1)
    b = image(WIDTH, HEIGHT, 2)
    prefix = parameter_sets(WIDTH, HEIGHT, 2)
    short = prefix + intra(0, a, idr=True)
    long = prefix + intra(0, a, idr=True, long_idr=True)
    yield "reference-missing-list-entry", short + inter(1, modified=((2, 0),)), b"missing long-term picture"
    yield "reference-invalid-index", short + inter(1, operations=((6, 0),)), b"invalid MMCO long-term index"
    yield "reference-invalid-limit", long + inter(1, operations=((4, 3),)), b"maximum long-term index"
    yield "reference-missing-mark", long + inter(1, operations=((2, 1),)), b"missing long-term picture"
    yield "reference-missing-short-mark", long + inter(1, operations=((3, 0, 0),)), b"missing short-term picture"
    yield "reference-after-max-prune", long + inter(1, operations=((4, 0),)) + inter(2, modified=((2, 0),)), b"missing long-term picture"
    yield "reference-after-idr", long + intra(0, b, idr=True) + inter(1, modified=((2, 0),)), b"missing long-term picture"
    yield "reference-adaptive-overflow", long + inter(1) + inter(2, operations=()), b"exceeds the decoded picture buffer"
    yield "reference-sliding-overflow", long + inter(1, operations=((4, 2), (6, 1))) + inter(2), b"exceeds the decoded picture buffer"
    yield "reference-conflicting-slices", (long + inter(1, count=1, operations=((6, 0),)) +
                                           inter(1, first=1, count=1)), b"marking differs between slices"


if __name__ == "__main__":
    root = Path(sys.argv[1])
    name, encoded, expected = next(valid_vectors())
    (root / f"{name}.h264").write_bytes(encoded)
    size = WIDTH * HEIGHT * 3 // 2
    header = f"YUV4MPEG2 W{WIDTH} H{HEIGHT} F30:1 Ip A0:0 C420mpeg2\n".encode()
    (root / f"{name}.y4m").write_bytes(header + b"".join(
        b"FRAME\n" + expected[at:at + size] for at in range(0, len(expected), size)
    ))
