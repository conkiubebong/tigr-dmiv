# SPDX-License-Identifier: MIT OR Apache-2.0
"""High Profile CAVLC transform and scaling vectors with calculated samples."""

from pathlib import Path
import sys

from h264_weight_vectors import Bits, slice_start


def _with_matrices(*entries):
    matrices = [None] * 8
    for index, values in entries:
        matrices[index] = values
    return matrices


def _matrix_fields(bits, matrices):
    bits.u(matrices is not None)
    if matrices is None:
        return
    for index, values in enumerate(matrices):
        bits.u(values is not None)
        if values is None:
            continue
        if not values:
            bits.se(-8)  # UseDefaultScalingMatrixFlag
            continue
        last = 8
        for value in values:
            bits.se(value - last)
            last = value
        if len(values) < (16 if index < 6 else 64):
            bits.se(-last)  # Repeat the last scale; no further deltas follow.


def _parameter_sets(seq_matrices=None, pic_matrices=None, second_chroma_offset=0):
    sps = Bits()
    for value in (100, 0, 10):
        sps.u(value, 8)
    for value in (0, 1, 0, 0):  # SPS id, 4:2:0, 8-bit luma and chroma
        sps.ue(value)
    sps.u(0)  # no transform bypass
    _matrix_fields(sps, seq_matrices)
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
    pps.u(1)  # transform_8x8_mode_flag
    _matrix_fields(pps, pic_matrices)
    pps.se(second_chroma_offset)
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


def _ac_slice():
    ac = _intra8_slice(32)  # only the bottom-right luma block is coded
    ac.u(1)  # empty DC subsequence
    _one_coefficient(ac, negative=True)  # scan index 1, first horizontal AC
    ac.u(3, 2)
    return ac.nal(0x65)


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

    # Flat scaling gives -152. The one-dimensional inverse transform,
    # rounded by (x + 32) >> 6, adds -4,-3,-2,-1,+1,+2,+3,+4 on every row.
    luma = bytes((128,)) * 128
    luma += (bytes((128,)) * 8 + bytes((124, 125, 126, 127, 129, 130, 131, 132))) * 8
    yield "tx8-ac", prefix + _ac_slice(), luma + chroma


def _ac_samples(row):
    return bytes((128,)) * 128 + (bytes((128,)) * 8 + bytes(row)) * 8 + bytes((128,)) * 128


def scaling_vectors():
    ac = _ac_slice()
    sps_double = _with_matrices((6, (32,)))
    double = _ac_samples((121, 122, 124, 126, 130, 132, 134, 135))
    half = _ac_samples((126, 127, 127, 128, 128, 129, 129, 130))
    default = _ac_samples((126, 126, 127, 127, 129, 129, 130, 130))
    first = _parameter_sets(seq_matrices=sps_double) + ac
    yield "scale-sps-tx8", first, double
    yield "scale-pps-tx8", _parameter_sets(pic_matrices=_with_matrices((6, (16, 8)))) + ac, half
    yield "scale-inherit-tx8", _parameter_sets(sps_double, _with_matrices()) + ac, double
    yield "scale-default-tx8", _parameter_sets(seq_matrices=_with_matrices((6, ()))) + ac, default
    yield "scale-default-inferred-tx8", _parameter_sets(seq_matrices=_with_matrices()) + ac, default
    # The same ID is replaced by a parameter set with no scaling matrix.
    flat = _ac_samples((124, 125, 126, 127, 129, 130, 131, 132))
    yield "scale-reset-tx8", first + _parameter_sets() + ac, double + flat

    dc = _intra8_slice(16)  # no luma residual; only Cb and Cr DC
    for _ in range(2):
        dc.u(1)  # TotalCoeff = 1, TrailingOnes = 1, chroma DC table
        dc.u(0)
        dc.u(1)  # total_zeros = 0
    source = dc.nal(0x65)
    sps_chroma = _with_matrices((0, (16,)), (1, (32,)), (2, (8,)))
    luma = bytes((128,)) * 256
    # QPc 29 and level +1 give sample deltas +5, +1, and +2 at
    # matrix weights 32, 8 and 16 respectively after DC reconstruction.
    yield ("scale-chroma-sps", _parameter_sets(sps_chroma) + source,
           luma + bytes((133,)) * 64 + bytes((129,)) * 64)
    yield ("scale-chroma-fallback", _parameter_sets(sps_chroma, _with_matrices()) + source,
           luma + bytes((130,)) * 128)
    override = _with_matrices((1, (32,)))
    yield ("scale-chroma-override", _parameter_sets(sps_chroma, override) + source,
           luma + bytes((133,)) * 128)
    # second_chroma_qp_index_offset is read after the last PPS list.
    different = _with_matrices((1, (32,)), (2, (8,)))
    yield ("scale-chroma-offset", _parameter_sets(sps_chroma, different, 3) + source,
           luma + bytes((133,)) * 64 + bytes((130,)) * 64)


def invalid_scaling_delta(*, in_pps=False):
    invalid = _with_matrices((6, (137,)))
    prefix = _parameter_sets(pic_matrices=invalid) if in_pps else _parameter_sets(seq_matrices=invalid)
    return prefix + _ac_slice()


if __name__ == "__main__":
    destination = Path(sys.argv[1])
    header = b"YUV4MPEG2 W16 H16 F30:1 Ip A0:0 C420mpeg2\n"
    for name, encoded, expected in (*transform8_vectors(), *scaling_vectors()):
        (destination / f"{name}.h264").write_bytes(encoded)
        frames = (b"FRAME\n" + expected[i:i + 384] for i in range(0, len(expected), 384))
        (destination / f"{name}.y4m").write_bytes(header + b"".join(frames))
