# SPDX-License-Identifier: MIT OR Apache-2.0
"""Independent PCM-backed output vectors for frame-only B prediction."""

from pathlib import Path
import sys

from h264_reference_vectors import HEIGHT, WIDTH, blocks, image, i420
from h264_reorder_vectors import parameter_sets, picture
from h264_weight_vectors import Bits, slice_start


def _b_pps(weights, *, arithmetic=False, pps_id=0):
    pps = Bits()
    pps.ue(pps_id)
    pps.ue(0)
    pps.u(arithmetic)
    pps.u(1)  # bottom-field POC delta
    for value in (0, 0, 0):
        pps.ue(value)
    pps.u(0)
    pps.u(weights, 2)
    for value in (0, 0, 0):
        pps.se(value)
    pps.u(1)
    pps.u(0, 2)
    return pps.nal(0x68)


def _b_prefix(weights, past, future):
    sps = parameter_sets(0).rsplit(b"\0\0\0\1", 1)[0]
    return sps + _b_pps(weights) + picture(0, past, 0, idr=True) + picture(1, future, 8)


def prediction_vectors():
    """Yield a name, Annex B stream, and expected display-order I420 planes."""
    past = image(WIDTH, HEIGHT, 1)
    future = image(WIDTH, HEIGHT, 2)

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
        yield (name, _b_prefix(weights, past, future) + b_slice(macroblocks, weights=weights, spatial=spatial),
               i420(past, expected, future))


def _cabac_b_picture(init_idc):
    past = image(WIDTH, HEIGHT, 1)
    future = image(WIDTH, HEIGHT, 2)
    mean = tuple(bytes((a + b + 1) >> 1 for a, b in zip(left, right))
                 for left, right in zip(past, future))
    bits = Bits()
    bits.ue(0)
    bits.ue(1)
    bits.ue(1)      # CABAC PPS
    bits.u(2, 4)    # frame_num
    bits.u(2, 4)    # pic_order_cnt_lsb
    bits.se(0)
    bits.u(0, 4)    # temporal direct, inferred active counts, default lists
    bits.ue(init_idc)
    bits.se(0)
    bits.ue(1)
    align = (-bits.used) % 8
    bits.u((1 << align) - 1, align)
    prefix = _b_prefix(0, past, future) + _b_pps(0, arithmetic=True, pps_id=1)
    return prefix, bits, past, future, mean


def cabac_b_skip(init_idc):
    """Two temporal B_Skip macroblocks from intra co-located prediction."""
    prefix, bits, past, future, mean = _cabac_b_picture(init_idc)
    # CABAC context 24 at QP 26 codes two B_Skip flags. The final interval
    # starts at bit offsets 402, 288 and 478 after 9, 9 and 10 bits,
    # respectively, with a terminal interval two units wide.
    bits.u((0xc980, 0x9080, 0x77c0)[min(2, init_idc)], 16)
    return prefix + bits.nal(0x01, trailing=False), i420(past, mean, future)


def cabac_b_pcm_skip():
    """A B-slice I_PCM followed by a temporal skip after restarting CABAC."""
    prefix, bits, past, future, mean = _cabac_b_picture(0)
    pcm = image(WIDTH, HEIGHT, 3)
    # First bin sequence: not skipped, intra prefix in B mb_type, PCM,
    # terminate. The I_PCM payload begins on the next byte.
    bits.u(0x3e2b1, 18)
    bits.align()
    for samples, stride in zip(pcm, (WIDTH, WIDTH // 2, WIDTH // 2)):
        for start in range(0, len(samples), stride):
            bits.data.extend(samples[start:start + stride // 2])
    # Fresh interval, previous end_of_slice_flag = 0, skip, terminate.
    bits.u(0x3f7, 10)
    return prefix + bits.nal(0x01, trailing=False), i420(past, blocks(pcm, mean), future)


def cabac_prediction_vectors():
    for init_idc in range(3):
        yield f"cabac-skip-{init_idc}", *cabac_b_skip(init_idc)
    yield "cabac-pcm-skip", *cabac_b_pcm_skip()


if __name__ == "__main__":
    destination = Path(sys.argv[1])
    header = f"YUV4MPEG2 W{WIDTH} H{HEIGHT} F30:1 Ip A0:0 C420mpeg2\nFRAME\n".encode()
    size = WIDTH * HEIGHT * 3 // 2
    for name, encoded, expected in (*prediction_vectors(), *cabac_prediction_vectors()):
        (destination / f"b-{name}.h264").write_bytes(encoded)
        frames = (expected[i:i + size] for i in range(0, len(expected), size))
        (destination / f"b-{name}.y4m").write_bytes(header + b"FRAME\n".join(frames))
