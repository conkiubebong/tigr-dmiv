# SPDX-License-Identifier: MIT OR Apache-2.0
"""CAVLC motion vectors that exercise partition edges and reference identity."""
from h264_reference_vectors import WIDTH, HEIGHT, image, intra, parameter_sets
from h264_weight_vectors import Bits, slice_start


def predicted(frame, first, kind, refs, vectors, *, modified=()):
    bits = slice_start(first, 0, frame)
    bits.u(1)
    bits.ue(1)
    bits.u(bool(modified))
    if modified:
        for operation, argument in modified:
            bits.ue(operation)
            bits.ue(argument)
        bits.ue(3)
    bits.u(0)   # sliding-window marking
    bits.se(0)  # slice_qp_delta
    bits.ue(0)  # deblocking enabled, including between slices
    bits.se(0)
    bits.se(0)
    bits.ue(0)  # no skipped macroblocks before this one
    bits.ue(kind)
    if kind in (3, 4):
        for subtype in (0, 1, 2, 3):
            bits.ue(subtype)
    for ref in refs:
        bits.u(1 - ref)
    for x, y in vectors:
        bits.se(x)
        bits.se(y)
    bits.ue(0)  # coded_block_pattern
    return bits.nal(0x41)


def vectors():
    first = image(WIDTH, HEIGHT, 19)
    second = image(WIDTH, HEIGHT, 41)
    start = (parameter_sets(WIDTH, HEIGHT, 2) + intra(0, first, idr=True) + intra(1, second))
    one = [(5, -7)]
    two = [(-8, -1), (17, 13)]
    nine = [(3, -3), (-7, 9), (-16, 4), (32, -8), (-33, 1), (9, 5), (2, -2), (-5, 6), (0, -2)]
    options = [(0, (1,), one), (1, (1, 0), two), (2, (0, 1), two),
               (3, (1, 0, 1, 0), nine), (4, (), nine)]
    stream = start
    for frame, (kind, refs, motion) in enumerate(options, 2):
        stream += predicted(frame, 0, kind, refs, motion)
        reverse_kind, reverse_refs, reverse_motion = options[(frame - 1) % len(options)]
        stream += predicted(frame, 1, reverse_kind, reverse_refs, [(-x, -y) for x, y in reverse_motion])
    yield "motion-partitions", stream, 2 + len(options)

    same_picture = predicted(2, 0, 0, (0,), [(0, 0)])
    same_picture += predicted(2, 1, 0, (1,), [(0, 0)], modified=((0, 1),))
    yield "motion-list-alias", start + same_picture, 3


def overlong_golomb():
    frame = image(WIDTH, HEIGHT, 19)
    bits = Bits()
    bits.ue((1 << 32) - 1)   # first_mb_in_slice has an overlong prefix.
    bits.ue(0)
    bits.ue(0)
    return parameter_sets(WIDTH, HEIGHT, 2) + intra(0, frame, idr=True) + bits.nal(0x41)
