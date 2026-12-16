# SPDX-License-Identifier: MIT OR Apache-2.0
"""PCM-backed fixtures for picture order, reset and end-of-stream drain."""

from pathlib import Path
import sys

from h264_reference_vectors import HEIGHT, WIDTH, i420, image, marking
from h264_weight_vectors import Bits, slice_start


def parameter_sets(poc_type, references=2, *, vui=True, reorder=1, buffers=None,
                   sps_id=0, cycle_offsets=(4, -2, 6)):
    sps = Bits()
    for value in (77, 0, 31):
        sps.u(value, 8)
    for value in (sps_id, 0, poc_type):
        sps.ue(value)
    if poc_type == 0:
        sps.ue(0)  # four-bit POC LSB
    else:
        sps.u(0)
        sps.se(-2)
        sps.se(2)
        sps.ue(len(cycle_offsets))
        for offset in cycle_offsets:
            sps.se(offset)
    sps.ue(references)
    sps.u(0)
    sps.ue(WIDTH // 16 - 1)
    sps.ue(HEIGHT // 16 - 1)
    for flag in (1, 1, 0, vui):
        sps.u(flag)
    if vui:
        sps.u(1)
        sps.u(255, 8)
        sps.u(1, 16)
        sps.u(1, 16)
        sps.u(1)
        sps.u(0)
        sps.u(1)
        sps.u(10, 4)
        sps.u(1)
        sps.u(0x010101, 24)
        sps.u(1)
        sps.ue(0)
        sps.ue(0)
        sps.u(1)
        sps.u(1, 32)
        sps.u(48, 32)
        sps.u(1)
        sps.u(0, 3)  # no HRD or pic_struct
        sps.u(1)
        sps.u(1)
        for value in (0, 0, 10, 10, reorder, references + 1 if buffers is None else buffers):
            sps.ue(value)

    pps = Bits()
    pps.ue(0)
    pps.ue(sps_id)
    pps.u(1, 2)  # CAVLC, bottom-field POC delta present
    for value in (0, 0, 0):
        pps.ue(value)
    pps.u(0, 3)
    for value in (0, 0, 0):
        pps.se(value)
    pps.u(1)
    pps.u(0, 2)
    return sps.nal(0x67) + pps.nal(0x68)


def picture(number, planes, poc, bottom=0, *, poc_type=0, idr=False, reference=True,
            no_output=False, reset=False):
    bits = slice_start(0, 2, number)
    if idr:
        bits.ue(0)
    if poc_type == 0:
        bits.u(poc, 4)
    else:
        bits.se(poc)
    bits.se(bottom)
    if idr:
        bits.u(no_output)
        bits.u(0)
    elif reference:
        marking(bits, ((5,),) if reset else None)
    bits.se(0)
    bits.ue(1)
    for mb in range(WIDTH // 16):
        bits.ue(25)
        bits.align()
        for plane, block in zip(planes, (16, 8, 8)):
            stride = 2 * block
            for y in range(block):
                start = y * stride + mb * block
                bits.data.extend(plane[start:start + block])
    return bits.nal(0x65 if idr else (0x41 if reference else 0x01))


def vectors():
    a, b, c, d, e, f, g = (image(WIDTH, HEIGHT, seed) for seed in range(1, 8))
    base = parameter_sets(0) + picture(0, a, 0, idr=True)
    reordered = base + picture(1, b, 6) + picture(2, c, 12)
    reordered += picture(3, d, 10, reference=False)
    wrapped = reordered + picture(3, e, 2) + picture(4, f, 0, reference=False)
    yield "reorder-poc-wrap", wrapped, i420(a, b, d, c, f, e)
    yield "reorder-poc-inferred", parameter_sets(0, vui=False) + wrapped[len(parameter_sets(0)):], i420(a, b, d, c, f, e)

    # The next SPS changes the number of frame-store slots. The old pending
    # picture has to be emitted while its original plane addresses are valid.
    yield ("reorder-idr-drain", reordered + parameter_sets(0, 1) + picture(0, e, 0, idr=True),
           i420(a, b, d, c, e))
    yield ("reorder-idr-discard", reordered + picture(0, e, 0, idr=True, no_output=True),
           i420(a, b, d, e))

    # The first output stays in the reference list. Bumping a second frame
    # makes room in a full DPB before the next picture begins.
    pressure = parameter_sets(0, reorder=2, buffers=2) + picture(0, a, 0, idr=True)
    pressure += picture(1, b, 6) + picture(2, c, 4, reference=False) + picture(2, d, 8)
    yield "reorder-dpb-pressure", pressure, i420(a, c, b, d)

    reset = base + picture(1, b, 6) + picture(2, c, 8, reset=True)
    reset += picture(1, d, 1, reference=False) + picture(1, e, 2)
    yield "reorder-mmco5", reset, i420(a, b, c, d, e)

    cycle = parameter_sets(1) + picture(0, a, 0, -2, poc_type=1, idr=True)
    cycle += picture(1, b, 2, -4, poc_type=1)
    cycle += picture(2, c, 0, poc_type=1, reference=False)
    cycle += picture(2, d, 4, poc_type=1)
    cycle += picture(3, e, 0, poc_type=1)
    cycle += picture(4, f, 0, poc_type=1)
    cycle += picture(5, g, 0, poc_type=1, reference=False)
    yield "reorder-poc-cycle", cycle, i420(a, c, b, d, e, g, f)

    at_wrap = parameter_sets(1, sps_id=31, cycle_offsets=(2,))
    displayed = []
    for index in range(19):
        planes = image(WIDTH, HEIGHT, index)
        delta = 2 if index == 16 else (-2 if index == 17 else 0)
        at_wrap += picture(index % 16, planes, delta, poc_type=1, idr=index == 0)
        displayed.append((2 * index + delta, planes))
    yield "reorder-frame-num-wrap", at_wrap, i420(*(planes for _, planes in sorted(displayed)))


def invalid_buffering():
    return parameter_sets(0, reorder=3, buffers=2)


if __name__ == "__main__":
    destination = Path(sys.argv[1])
    header = f"YUV4MPEG2 W{WIDTH} H{HEIGHT} F30:1 Ip A0:0 C420mpeg2\nFRAME\n".encode()
    frame = WIDTH * HEIGHT * 3 // 2
    for name, encoded, expected in vectors():
        (destination / f"{name}.h264").write_bytes(encoded)
        frames = (expected[i:i + frame] for i in range(0, len(expected), frame))
        (destination / f"{name}.y4m").write_bytes(header + b"FRAME\n".join(frames))
