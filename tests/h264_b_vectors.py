# SPDX-License-Identifier: MIT OR Apache-2.0
"""Independent PCM-backed output vectors for frame-only B prediction."""

from pathlib import Path
import sys

from h264_reference_vectors import HEIGHT, WIDTH, blocks, image, i420
from h264_reorder_vectors import parameter_sets, picture
from h264_weight_vectors import Bits, slice_start


def prediction_vectors():
    """Yield a name, Annex B stream, and expected display-order I420 planes."""
    past = image(WIDTH, HEIGHT, 1)
    future = image(WIDTH, HEIGHT, 2)

    def prefix(weights):
        sps = parameter_sets(0).rsplit(b"\0\0\0\1", 1)[0]
        pps = Bits()
        pps.ue(0)
        pps.ue(0)
        pps.u(1, 2)  # CAVLC and bottom-field POC delta
        for value in (0, 0, 0):
            pps.ue(value)
        pps.u(0)
        pps.u(weights, 2)
        for value in (0, 0, 0):
            pps.se(value)
        pps.u(1)
        pps.u(0, 2)
        return sps + pps.nal(0x68) + picture(0, past, 0, idr=True) + picture(1, future, 8)

    def b_slice(macroblocks, *, weights=0, spatial=True):
        bits = slice_start(0, 1, 2)
        bits.u(2, 4)
        bits.se(0)
        bits.u(spatial)
        bits.u(0, 3)  # default reference counts and two unmodified lists
        if weights == 1:
            bits.ue(1)
            bits.ue(1)
            for weight, offset in ((3, -7), (1, 5)):
                bits.u(1)
                bits.se(weight)
                bits.se(offset)
                bits.u(1)
                for _ in range(2):
                    bits.se(weight)
                    bits.se(offset)
        bits.se(0)
        bits.ue(1)   # deblock disabled
        if macroblocks is None:
            bits.ue(WIDTH // 16)
        else:
            for kind in macroblocks:
                bits.ue(0)
                bits.ue(kind)
                for flag in (1, 2):
                    if kind & flag != 0:
                        bits.se(0)
                        bits.se(0)
                bits.ue(0)
        return bits.nal(0x01)

    def weighted(a, b, left, right, rounding, shift, offset=0):
        return tuple(bytes(max(0, min(255, ((left * p + right * q + rounding) >> shift) + offset))
                           for p, q in zip(plane0, plane1)) for plane0, plane1 in zip(a, b))

    average = weighted(past, future, 1, 1, 1, 1)
    tests = (
        ("list0", (1, 1), 0, True, past),
        ("list1", (2, 2), 0, True, future),
        ("both-lists-in-one-frame", (1, 2), 0, True, blocks(past, future)),
        ("bidirectional", (3, 3), 0, True, average),
        ("implicit", (3, 3), 2, True, weighted(past, future, 48, 16, 32, 6)),
        ("explicit", (3, 3), 1, True, weighted(past, future, 3, 1, 2, 2, -1)),
        ("spatial-direct", (0, 0), 0, True, average),
        ("temporal-intra-colocated", None, 0, False, average),
    )
    for name, macroblocks, weights, spatial, expected in tests:
        yield (name, prefix(weights) + b_slice(macroblocks, weights=weights, spatial=spatial),
               i420(past, expected, future))


if __name__ == "__main__":
    destination = Path(sys.argv[1])
    header = f"YUV4MPEG2 W{WIDTH} H{HEIGHT} F30:1 Ip A0:0 C420mpeg2\nFRAME\n".encode()
    size = WIDTH * HEIGHT * 3 // 2
    for name, encoded, expected in prediction_vectors():
        (destination / f"b-{name}.h264").write_bytes(encoded)
        frames = (expected[i:i + size] for i in range(0, len(expected), size))
        (destination / f"b-{name}.y4m").write_bytes(header + b"FRAME\n".join(frames))
