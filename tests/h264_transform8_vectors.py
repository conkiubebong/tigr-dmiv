# SPDX-License-Identifier: MIT OR Apache-2.0
"""High Profile CAVLC I8x8 vectors with independently calculated samples."""

from pathlib import Path
import sys

from h264_weight_vectors import Bits, slice_start


def _parameter_sets():
    sps = Bits()
    for value in (100, 0, 10):
        sps.u(value, 8)
    for value in (0, 1, 0, 0):  # SPS id, 4:2:0, 8-bit luma and chroma
        sps.ue(value)
    sps.u(0, 2)  # no bypass or scaling lists
    for value in (0, 2, 1):  # four frame_num bits, POC type 2, one reference
        sps.ue(value)
    sps.u(0)
    sps.ue(0)
    sps.ue(0)
    sps.u(12, 4)  # frame-only, direct inference, no crop or VUI
    pps = Bits()
    pps.ue(0)
    pps.ue(0)
    pps.u(0, 2)
    for _ in range(3):
        pps.ue(0)
    pps.u(0, 3)
    pps.se(4)  # QP 30
    pps.se(0)
    pps.se(0)
    pps.u(4, 3)  # deblock fields present
    pps.u(2, 2)  # transform_8x8_mode_flag, no scaling matrix
    pps.se(0)
    return sps.nal(0x67) + pps.nal(0x68)


def _intra8_slice(cbp_code):
    bits = slice_start(0, 2, 0)
    bits.ue(0)
    bits.u(0, 2)
    bits.se(0)
    bits.ue(1)  # no deblocking
    bits.ue(0)  # I_NxN
    bits.u(1)   # 8x8 transform
    bits.u(15, 4)  # use the default DC predictor in each 8x8
    bits.ue(0)
    bits.ue(cbp_code)
    bits.se(0)
    return bits


def _one_coefficient(bits, *, negative=False):
    bits.u(1, 2)  # TotalCoeff = 1, TrailingOnes = 1, nC < 2
    bits.u(negative)
    bits.u(1)     # total_zeros = 0, first scan position in the subsequence


def transform8_vectors():
    prefix = _parameter_sets()
    chroma = bytes((128,)) * 128
    dc = _intra8_slice(2)  # all four luma blocks coded
    for _ in range(4):
        _one_coefficient(dc)
        dc.u(7, 3)  # the other three subsequences have TotalCoeff = 0
    # Flat scaling of the +1 DC level at QP 30 gives 160, which adds 3.
    # Subsequent intra blocks predict from their already reconstructed borders.
    luma = (bytes((131,)) * 8 + bytes((134,)) * 8) * 8
    luma += (bytes((134,)) * 8 + bytes((137,)) * 8) * 8
    yield "tx8-dc", prefix + dc.nal(0x65), luma + chroma

    ac = _intra8_slice(32)  # only the bottom-right luma block is coded
    ac.u(1)  # empty DC subsequence
    _one_coefficient(ac, negative=True)  # scan index 1, first horizontal AC
    ac.u(3, 2)
    # Flat scaling gives -152. The one-dimensional inverse transform,
    # rounded by (x + 32) >> 6, adds -4,-3,-2,-1,+1,+2,+3,+4 on every row.
    luma = bytes((128,)) * 128
    luma += (bytes((128,)) * 8 + bytes((124, 125, 126, 127, 129, 130, 131, 132))) * 8
    yield "tx8-ac", prefix + ac.nal(0x65), luma + chroma


if __name__ == "__main__":
    destination = Path(sys.argv[1])
    for name, encoded, expected in transform8_vectors():
        (destination / f"{name}.h264").write_bytes(encoded)
        header = b"YUV4MPEG2 W16 H16 F30:1 Ip A0:0 C420mpeg2\nFRAME\n"
        (destination / f"{name}.y4m").write_bytes(header + expected)
