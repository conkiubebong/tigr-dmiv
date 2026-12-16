# SPDX-License-Identifier: MIT OR Apache-2.0
"""Build CABAC I_PCM vectors with known Y, Cb and Cr samples."""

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


if __name__ == "__main__":
    destination = Path(sys.argv[1])
    encoded, expected = pcm_pair()
    (destination / "cabac-pcm.h264").write_bytes(encoded)
    header = f"YUV4MPEG2 W{WIDTH} H{HEIGHT} F30:1 Ip A0:0 C420mpeg2\nFRAME\n".encode()
    (destination / "cabac-pcm.y4m").write_bytes(header + expected)
