# SPDX-License-Identifier: MIT OR Apache-2.0
"""Build CABAC I_PCM and P_Skip vectors with known Y, Cb and Cr samples."""

from pathlib import Path
import sys

from h264_weight_vectors import HEIGHT, WIDTH, parameter_sets, slice_start


def pcm_pair(*, bad_alignment=False, terminate=True):
    planes = tuple(bytes((37 * x + 11 * y + 53 * comp) & 255
                         for y in range(width) for x in range(2 * width))
                   for comp, width in enumerate((16, 8, 8)))
    bits = slice_start(0, 2, 0)
    bits.ue(0)
    bits.u(0, 2)
    bits.se(0)
    bits.ue(1)
    assert not bits.used

    # QP 26, first MB unavailable neighbours, second MB left neighbour PCM.
    # States 46 and 6 have LPS ranges 22 and 175 in range column 3.
    # A maximal offset takes the LPS and then the terminating bin (I_PCM).
    # The second segment first consumes the preceding end_of_slice_flag = 0.
    for mb, (offset, renorm) in enumerate(((509, 4), (507, 1))):
        bits.u(offset, 9)
        bits.u((1 << renorm) - 1, renorm)
        if mb == 0 and bad_alignment:
            bits.u(1)
        bits.align()
        for plane, width in zip(planes, (16, 8, 8)):
            for y in range(width):
                start = y * 2 * width + mb * width
                bits.data.extend(plane[start:start + width])

    # Reinitialize after the last PCM block and encode end_of_slice_flag.
    # The arithmetic engine consumes the final one bit of the true flag.
    bits.u(509 if terminate else 1, 9)
    encoded = parameter_sets(arithmetic=True) + bits.nal(0x65, trailing=False)
    return encoded, b"".join(planes)


def skip_pair(init_idc):
    encoded, expected = pcm_pair()
    bits = slice_start(0, 0, 1)
    bits.u(0, 2)  # default active reference count and List0 order
    bits.ue(0)
    bits.ue(0)
    bits.u(0, 2)  # default luma and chroma weights
    bits.u(0)    # no adaptive reference marking
    bits.ue(init_idc)
    bits.se(0)
    bits.ue(1)
    align = (-bits.used) % 8
    bits.u((1 << align) - 1, align)
    # At QP 26, each segment codes skip, continue, skip, terminate.
    # Context 11 adapts between the two skip flags. The three different
    # starting states produce arithmetic segments of 10, 11 and 11 bits.
    segment = (0x6940, 0xFE60, 0xC260)[min(init_idc, 2)]
    bits.u(segment, 16)
    return encoded + bits.nal(0x41, trailing=False), expected * 2


def vectors():
    yield "cabac-pcm", *pcm_pair()
    for init_idc in range(3):
        yield f"cabac-p-skip-{init_idc}", *skip_pair(init_idc)


if __name__ == "__main__":
    destination = Path(sys.argv[1])
    header = f"YUV4MPEG2 W{WIDTH} H{HEIGHT} F30:1 Ip A0:0 C420mpeg2\nFRAME\n".encode()
    frame = WIDTH * HEIGHT * 3 // 2
    for name, encoded, expected in vectors():
        (destination / f"{name}.h264").write_bytes(encoded)
        frames = (expected[i:i + frame] for i in range(0, len(expected), frame))
        (destination / f"{name}.y4m").write_bytes(header + b"FRAME\n".join(frames))
