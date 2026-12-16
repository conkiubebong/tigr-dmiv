# SPDX-License-Identifier: MIT OR Apache-2.0
"""Small progressive 4:2:0 vectors for explicit P-slice prediction."""

from pathlib import Path
import sys

WIDTH, HEIGHT = 32, 16
IDENTITY = (None, None, None)


class Bits:
    def __init__(self):
        self.data = bytearray()
        self.value = 0
        self.used = 0

    def u(self, value, width=1):
        for i in range(width - 1, -1, -1):
            self.value = (self.value << 1) | ((value >> i) & 1)
            self.used += 1
            if self.used == 8:
                self.data.append(self.value)
                self.value = 0
                self.used = 0

    def ue(self, value):
        code = value + 1
        size = code.bit_length()
        self.u(code, 2 * size - 1)

    def se(self, value):
        self.ue(2 * abs(value) - int(value > 0))

    def align(self):
        self.u(0, (-self.used) % 8)

    def nal(self, header, *, trailing=True):
        if trailing:
            self.u(1)
        self.align()
        encoded = bytearray(b"\0\0\0\1")
        encoded.append(header)
        zeros = 0
        for value in self.data:
            if zeros == 2 and value <= 3:
                encoded.append(3)
                zeros = 0
            encoded.append(value)
            zeros = zeros + 1 if value == 0 else 0
        return bytes(encoded)


def parameter_sets(*, arithmetic=False):
    sps = Bits()
    for field in (77, 0, 10):
        sps.u(field, 8)
    for value in (0, 0, 2, 2):
        sps.ue(value)
    sps.u(0)
    sps.ue(WIDTH // 16 - 1)
    sps.ue(HEIGHT // 16 - 1)
    for flag in (1, 1, 0, 0):
        sps.u(flag)
    pps = Bits()
    pps.ue(0)
    pps.ue(0)
    pps.u(int(arithmetic))
    pps.u(0)
    for _ in range(3):
        pps.ue(0)
    pps.u(1)
    pps.u(0, 2)
    for _ in range(3):
        pps.se(0)
    pps.u(1)
    pps.u(0, 2)
    return sps.nal(0x67) + pps.nal(0x68)


def slice_start(first, kind, frame_num):
    bits = Bits()
    bits.ue(first)
    bits.ue(kind)
    bits.ue(0)
    bits.u(frame_num, 4)
    return bits


def intra(planes):
    bits = slice_start(0, 2, 0)
    bits.ue(0)
    bits.u(0, 2)
    bits.se(0)
    bits.ue(1)
    for mb in range(2):
        bits.ue(25)
        bits.align()
        for plane, width in zip(planes, (16, 8, 8)):
            for y in range(width):
                start = y * 2 * width + mb * width
                bits.data.extend(plane[start:start + width])
    return bits.nal(0x65)


def inter(frame_num, first, weights, denoms, *, refs=None, skips=0):
    bits = slice_start(first, 0, frame_num)
    bits.u(int(len(weights) > 1))
    if len(weights) > 1:
        bits.ue(len(weights) - 1)
    bits.u(0)
    bits.ue(denoms[0])
    bits.ue(denoms[1])
    for luma, cb, cr in weights:
        bits.u(int(luma is not None))
        if luma is not None:
            for item in luma:
                bits.se(item)
        bits.u(int(cb is not None))
        if cb is not None:
            for item in (*cb, *cr):
                bits.se(item)
    bits.u(0)
    bits.se(0)
    bits.ue(1)
    if refs is None:
        bits.ue(skips)
    else:
        for ref in refs:
            bits.ue(0)
            bits.ue(0)
            if len(weights) == 2:
                bits.u(1 - ref)
            bits.se(0)
            bits.se(0)
            bits.ue(0)
    return bits.nal(0x41)


def predict(references, selected, weights, denoms):
    planes = []
    for plane, width in enumerate((16, 8, 8)):
        denom = denoms[plane > 0]
        rounder = (1 << (denom - 1)) if denom else 0
        result = bytearray()
        for y in range(width):
            for mb, ref in enumerate(selected):
                at = y * 2 * width + mb * width
                samples = references[ref][plane][at:at + width]
                weight = weights[mb][plane]
                if weight is None:
                    result.extend(samples)
                else:
                    factor, offset = weight
                    result.extend(max(0, min(255, ((s * factor + rounder) >> denom) + offset))
                                  for s in samples)
        planes.append(bytes(result))
    return tuple(planes)


def vectors():
    first = tuple(bytes((x * 13 + p * 71 + y * 19) % 256
                        for y in range(w) for x in range(2 * w))
                  for p, w in enumerate((16, 8, 8)))
    start = parameter_sets() + intra(first)
    weights = ((3, 7), (2, -31), (-3, 112))
    second = predict((first,), (0, 0), (weights, weights), (1, 2))
    encoded = start + inter(1, 0, (weights,), (1, 2), skips=2)
    yield "weighted-skip", encoded, b"".join(first + second)

    left = ((-128, 127), None, None)
    right = (None, (4, -128), (1, 127))
    third = predict((second,), (0, 0), (left, right), (0, 0))
    fourth = predict((third,), (0, 0), (IDENTITY, IDENTITY), (7, 7))
    slices = encoded + inter(2, 0, (left,), (0, 0), skips=1)
    slices += inter(2, 1, (right,), (0, 0), skips=1)
    slices += inter(3, 0, (IDENTITY,), (7, 7), skips=2)
    yield "weighted-multislice", slices, b"".join(first + second + third + fourth)

    table = (left, weights)
    third_ref = predict((second, first), (1, 0), (weights, left), (2, 3))
    multiple = encoded + inter(2, 0, table, (2, 3), refs=(1, 0))
    yield "weighted-multiref", multiple, b"".join(first + second + third_ref)

    yield "bad-denominator", start + inter(1, 0, (IDENTITY,), (8, 0), skips=2), None
    yield "bad-weight", start + inter(1, 0, (((128, 0), None, None),), (7, 0), skips=2), None
    yield "bad-offset", start + inter(1, 0, ((None, (1, 0), (1, -129)),), (0, 0), skips=2), None


if __name__ == "__main__":
    root = Path(sys.argv[1])
    name, encoded, expected = next(case for case in vectors() if case[0] == "weighted-multislice")
    (root / f"{name}.h264").write_bytes(encoded)
    frame = WIDTH * HEIGHT * 3 // 2
    header = f"YUV4MPEG2 W{WIDTH} H{HEIGHT} F30:1 Ip A0:0 C420mpeg2\n".encode()
    (root / f"{name}.y4m").write_bytes(header + b"".join(
        b"FRAME\n" + expected[at:at + frame] for at in range(0, len(expected), frame)
    ))
