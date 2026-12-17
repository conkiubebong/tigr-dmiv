# SPDX-License-Identifier: MIT OR Apache-2.0
"""Compare the DMIV H.264 decoder's output planes with software FFmpeg."""
import argparse
import re
from pathlib import Path
from subprocess import PIPE, Popen, run
from tempfile import TemporaryDirectory

from h264_b_vectors import cabac_b_skip, cabac_prediction_vectors, prediction_vectors
from h264_cabac_vectors import pcm_pair, skip_pair, vectors as cabac_vectors
from h264_motion_vectors import overlong_golomb, vectors as motion_vectors
from h264_reference_vectors import deblock_vectors, valid_vectors, invalid_vectors
from h264_reorder_vectors import invalid_buffering, vectors as reorder_vectors
from h264_transform8_vectors import invalid_scaling_delta, scaling_vectors, transform8_vectors
from h264_weight_vectors import HEIGHT, WIDTH, vectors

CASES = [
    ("annex.h264", 128, 96, 15, 1, None, 15),
    ("refchange.h264", 128, 96, 15, 1, None, 5),
    ("static-slices.h264", 96, 80, 24, 1, None, 8),
    ("cropped.mp4", 94, 62, 30000, 1001, 1, 14),
    ("fragments.mp4", 144, 96, 12, 1, 0, 15),
    ("inband.mp4", 128, 96, 19, 1, 0, 13),
    ("quicktime.mov", 112, 72, 24, 1, 0, 10),
    ("uhd.mp4", 3840, 2160, 24, 1, 0, 4),
    ("weighted-fade.h264", 94, 62, 24, 1, None, 24),
    ("cabac-flat.h264", 16, 16, 24, 1, None, 4),
    ("cabac-detail.h264", 98, 82, 24, 1, None, 4),
    ("cabac-slices.h264", 192, 112, 24, 1, None, 4),
    ("cabac-cropped.mp4", 94, 62, 24, 1, 0, 4),
    ("cabac-p-weighted.mp4", 94, 62, 24, 1, 0, 24),
    ("cabac-p-slices.h264", 190, 110, 24, 1, None, 24),
    ("cabac-p-small-blocks.h264", 192, 144, 24, 1, None, 24),
]
PAGE = 1048576


_B_MOVIES = (
    ("b-slices", "cabac=0"),
    ("cabac-b-slices", "cabac=1:cabac-idc=0:direct=spatial:b-pyramid=normal"),
    ("cabac-b-idc1", "cabac=1:cabac-idc=1:direct=temporal:b-pyramid=normal"),
    ("cabac-b-idc2", "cabac=1:cabac-idc=2:direct=temporal:b-pyramid=none:slices=2"),
)


def custom_cqm_parameters():
    ascending4 = ",".join(str(12 + i) for i in range(16))
    descending4 = ",".join(str(29 - i) for i in range(16))
    ascending8 = ",".join(str(17 + i % 16) for i in range(64))
    descending8 = ",".join(str(42 - i % 16) for i in range(64))
    return (f"cqm4iy={ascending4}:cqm4ic={descending4}:cqm4py={descending4}:cqm4pc={ascending4}"
            f":cqm8i={ascending8}:cqm8p={descending8}")


_SCALING_MOVIES = (
    ("jvt-scales-cavlc", "cqm=jvt:cabac=0:8x8dct=0"),
    ("jvt-scales-cabac", "cqm=jvt:cabac=1:8x8dct=1:direct=temporal"),
    ("custom-scales", "cabac=1:cabac-idc=2:8x8dct=1:slices=2:" + custom_cqm_parameters()),
)


def execute(*args, check=True):
    result = run(args, stdout=PIPE, stderr=PIPE, check=False, timeout=120)
    if check and result.returncode:
        raise AssertionError((args, result.returncode, result.stderr))
    return result


def generate(ffmpeg, root):
    root.mkdir(parents=True, exist_ok=True)
    for name, w, h, num, den, track, frames in CASES:
        path = root / name
        container = ["-f", "h264"] if path.suffix == ".h264" else []
        options = f"size={w}x{h}:rate={num}/{den}"
        generator = f"color=c=0x2255aa:{options}" if name == "static-slices.h264" else f"testsrc2={options}"
        if name == "cabac-flat.h264":
            generator = f"color=c=0x6a34bc:{options}"
        testsrc = ["-f", "lavfi", "-i", generator]
        outputs = ["-map", "0:v:0"]
        values = []
        tags = []
        profile = "baseline"
        if name == "weighted-fade.h264":
            profile = "main"
            values += ["cabac=0", "8x8dct=0", "weightp=2", "slices=2"]
            tags += ["-vf", "fade=t=in:s=0:n=10,fade=t=out:s=14:n=9"]
        if track == 1:
            testsrc += ["-f", "lavfi", "-i", "sine=frequency=550:sample_rate=48000"]
            outputs = ["-map", "1:a:0", "-map", "0:v:0", "-c:a", "aac", "-shortest"]
        if name == "fragments.mp4":
            tags = ["-movflags", "frag_keyframe+empty_moov+default_base_moof"]
        if name == "inband.mp4":
            tags = ["-tag:v", "avc3"]
            values += ["repeat-headers=1"]
        if name in {"cropped.mp4", "uhd.mp4", "static-slices.h264"}:
            values += ["slices=3"]
        refs = "ref=1" if name == "refchange.h264" else "ref=2"
        keyint = "keyint=30" if name == "weighted-fade.h264" else "keyint=7"
        if name.startswith("cabac-"):
            profile = "main"
            keyint = "keyint=1"
            values += ["cabac=1", "8x8dct=0"]
            if name == "cabac-flat.h264":
                values += ["qp=42"]
            elif name == "cabac-slices.h264":
                values += ["slices=3", "qp=37"]
        if name.startswith("cabac-p-"):
            keyint = "keyint=12"
            refs = "ref=4"
            if name == "cabac-p-weighted.mp4":
                values += ["slices=2", "weightp=2"]
                tags += ["-vf", "fade=t=in:s=0:n=10,fade=t=out:s=14:n=9"]
            elif name == "cabac-p-slices.h264":
                values += ["slices=3", "qp=37"]
            else:
                values += ["partitions=i4x4,p8x8,p4x4", "subme=9", "me=umh", "qp=22"]
        x264 = ":".join(["bframes=0", refs, keyint, "scenecut=0", "threads=1", *values])
        execute(ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *testsrc, *outputs,
                "-frames:v", str(frames), "-c:v", "libx264", "-profile:v", profile, "-pix_fmt", "yuv420p",
                "-x264-params", x264, *tags, *container, path)
        yuv = execute(ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-i", path,
                      "-map", "0:v:0", "-fps_mode", "passthrough", "-threads:v", "1",
                      "-pix_fmt", "yuv420p", "-f", "rawvideo", "-").stdout
        assert len(yuv) == frames * (w * h + 2 * ((w + 1) // 2) * ((h + 1) // 2)), name
        path.with_suffix(".yuv").write_bytes(yuv)
    for name, encoded, expected in (*vectors(), *valid_vectors()):
        path = root / f"{name}.h264"
        path.write_bytes(encoded)
        if expected is not None:
            raw = execute(ffmpeg, "-nostdin", "-v", "error", "-threads", "1", "-i", path,
                          "-threads:v", "1", "-pix_fmt", "yuv420p", "-f", "rawvideo", "-").stdout
            assert raw == expected, name
    for name, encoded, _ in invalid_vectors():
        (root / f"{name}.h264").write_bytes(encoded)
    for name, encoded, frames in motion_vectors():
        path = root / f"{name}.h264"
        path.write_bytes(encoded)
        raw = execute(ffmpeg, "-nostdin", "-v", "error", "-threads", "1", "-i", path,
                      "-threads:v", "1", "-pix_fmt", "yuv420p", "-f", "rawvideo", "-").stdout
        assert len(raw) == frames * WIDTH * HEIGHT * 3 // 2, name
        path.with_suffix(".yuv").write_bytes(raw)
    (root / "overlong-golomb.h264").write_bytes(overlong_golomb())
    for name, encoded, expected in cabac_vectors():
        path = root / f"{name}.h264"
        path.write_bytes(encoded)
        raw = execute(ffmpeg, "-nostdin", "-v", "error", "-xerror", "-threads", "1", "-i", path,
                      "-threads:v", "1", "-pix_fmt", "yuv420p", "-f", "rawvideo", "-").stdout
        assert raw == expected, path
    for name, encoded, expected in reorder_vectors():
        path = root / f"{name}.h264"
        path.write_bytes(encoded)
        # This fixture uses the specification's explicit discard flag.
        if name != "reorder-idr-discard":
            raw = execute(ffmpeg, "-nostdin", "-v", "error", "-xerror", "-threads", "1", "-i", path,
                          "-threads:v", "1", "-pix_fmt", "yuv420p", "-f", "rawvideo", "-").stdout
            assert raw == expected, path
    reference = root / "reference-multislice"
    execute(ffmpeg, "-nostdin", "-v", "error", "-y", "-r", "24", "-i", reference.with_suffix(".h264"),
            "-c:v", "copy", "-movflags", "frag_keyframe+empty_moov+default_base_moof", reference.with_suffix(".mp4"))
    execute(ffmpeg, "-nostdin", "-v", "error", "-y", "-r", "24", "-i", root / "weighted-fade.h264",
            "-c:v", "copy", "-movflags", "frag_keyframe+empty_moov+default_base_moof", root / "weighted-fade.mp4")
    execute(ffmpeg, "-nostdin", "-v", "error", "-y", "-r", "24", "-i", root / "reorder-poc-cycle.h264",
            "-c:v", "copy", "-movflags", "frag_keyframe+empty_moov+default_base_moof", root / "reorder-poc-cycle.mp4")
    for name, parameters in _B_MOVIES:
        target = root / f"{name}.mp4"
        execute(ffmpeg, "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",
                "testsrc2=size=128x96:rate=12", "-frames:v", "7", "-c:v", "libx264",
                "-profile:v", "main", "-pix_fmt", "yuv420p",
                "-x264-params", f"{parameters}:8x8dct=0:bframes=2:b-adapt=0:threads=1", target)
        execute(ffmpeg, "-nostdin", "-v", "error", "-y", "-i", target, "-c:v", "copy",
                "-bsf:v", "h264_mp4toannexb", "-f", "h264", target.with_suffix(".h264"))
        execute(ffmpeg, "-nostdin", "-v", "error", "-xerror", "-y", "-threads", "1", "-i", target,
                "-threads:v", "1", "-pix_fmt", "yuv420p", "-f", "rawvideo", target.with_suffix(".yuv"))
    for cabac in (0, 1):
        target = root / f"high-tx8-{cabac}.mp4"
        encoded = execute(ffmpeg, "-nostdin", "-v", "info", "-y", "-f", "lavfi", "-i",
                          "testsrc2=size=190x110:rate=24", "-frames:v", "19", "-c:v", "libx264",
                          "-profile:v", "high", "-pix_fmt", "yuv420p", "-threads", "1", "-x264-params",
                          f"cabac={cabac}:cabac-idc=2:8x8dct=1:bframes=2:b-adapt=0:b-pyramid=normal"
                          ":keyint=9:scenecut=0:ref=3", target)
        percentages = re.search(rb"8x8 transform intra:(\d+(?:\.\d+)?)% inter:(\d+(?:\.\d+)?)%",
                                encoded.stderr)
        assert percentages and all(float(value) > 0 for value in percentages.groups()), target
        execute(ffmpeg, "-nostdin", "-v", "error", "-y", "-i", target, "-c:v", "copy",
                "-bsf:v", "h264_mp4toannexb", "-f", "h264", target.with_suffix(".h264"))
        execute(ffmpeg, "-nostdin", "-v", "error", "-xerror", "-y", "-threads", "1", "-i", target,
                "-threads:v", "1", "-pix_fmt", "yuv420p", "-f", "rawvideo", target.with_suffix(".yuv"))
    for name, parameters in _SCALING_MOVIES:
        target = root / f"{name}.mp4"
        encoded = execute(ffmpeg, "-nostdin", "-v", "warning", "-y", "-f", "lavfi", "-i",
                          "testsrc2=size=128x96:rate=24", "-frames:v", "13", "-c:v", "libx264",
                          "-profile:v", "high", "-pix_fmt", "yuv420p", "-threads", "1",
                          "-x264-params", f"{parameters}:bframes=2:b-adapt=0:keyint=9:scenecut=0:ref=3",
                          target)
        assert b"Error parsing option" not in encoded.stderr, encoded.stderr
        execute(ffmpeg, "-nostdin", "-v", "error", "-y", "-i", target, "-c:v", "copy",
                "-bsf:v", "h264_mp4toannexb", "-f", "h264", target.with_suffix(".h264"))
        execute(ffmpeg, "-nostdin", "-v", "error", "-xerror", "-y", "-threads", "1", "-i", target,
                "-threads:v", "1", "-pix_fmt", "yuv420p", "-f", "rawvideo", target.with_suffix(".yuv"))
    for name, encoded, expected in (*transform8_vectors(), *scaling_vectors()):
        source = root / f"{name}.h264"
        source.write_bytes(encoded)
        raw = execute(ffmpeg, "-nostdin", "-v", "error", "-xerror", "-i", source, "-threads:v", "1",
                      "-pix_fmt", "yuv420p", "-f", "rawvideo", "-").stdout
        assert raw == expected, source
    for name, encoded, expected, _, _ in deblock_vectors():
        source = root / f"{name}.h264"
        source.write_bytes(encoded)
        raw = execute(ffmpeg, "-nostdin", "-v", "error", "-xerror", "-i", source, "-threads:v", "1",
                      "-pix_fmt", "yuv420p", "-f", "rawvideo", "-").stdout
        assert raw == expected, source
    assert b"moof" in (root / "fragments.mp4").read_bytes()
    assert b"avc3" in (root / "inband.mp4").read_bytes()
    execute(ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", root / "uhd.mp4",
            "-map", "0:v:0", "-c:v", "copy", "-bsf:v", "h264_mp4toannexb", "-f", "h264", root / "uhd.h264")


def check_y4m(path, expected, w, h, num, den):
    data = path.read_bytes()
    header = f"YUV4MPEG2 W{w} H{h} F{num}:{den} Ip A0:0 C420mpeg2\n".encode("ascii")
    frame = w * h + 2 * ((w + 1) // 2) * ((h + 1) // 2)
    assert data.startswith(header), path
    at = len(header)
    for i in range(0, len(expected), frame):
        assert data[at:at + 6] == b"FRAME\n", (path, i // frame)
        at += 6
        assert data[at:at + frame] == expected[i:i + frame], (path, i // frame)
        at += frame
    assert at == len(data), path


def expect_failure(dmiv, args, output, phrase):
    result = execute(dmiv, *args, check=False)
    assert result.returncode == 1 and phrase in result.stderr, (args, result.returncode, result.stderr)
    assert not output.exists() and not list(output.parent.glob("*.dmiv-tmp-*"))


def check(dmiv, root, exclusive):
    with TemporaryDirectory(prefix="DMIV H264 ảnh ") as folder:
        work = Path(folder)
        for name, w, h, num, den, track, _ in CASES:
            source = root / name
            output = work / f"{name}.y4m"
            command = ["h264-decode", source] if track is None else ["avc-decode", source, str(track)]
            execute(dmiv, *command, output, str(num), str(den))
            check_y4m(output, source.with_suffix(".yuv").read_bytes(), w, h, num, den)
        for name, _, expected in (*vectors(), *valid_vectors()):
            output = work / f"{name}.y4m"
            command = ["h264-decode", root / f"{name}.h264", output, "24", "1"]
            if expected is None:
                expect_failure(dmiv, command, output, b"prediction weight")
            else:
                execute(dmiv, *command)
                check_y4m(output, expected, WIDTH, HEIGHT, 24, 1)
                if name == "reference-multislice":
                    container = work / "reference-container.y4m"
                    execute(dmiv, "avc-decode", root / f"{name}.mp4", "0", container, "24", "1")
                    check_y4m(container, expected, WIDTH, HEIGHT, 24, 1)
        for name, _, error in invalid_vectors():
            output = work / f"{name}.y4m"
            expect_failure(dmiv, ["h264-decode", root / f"{name}.h264", output, "24", "1"], output, error)
        for name, _, _ in motion_vectors():
            source = root / f"{name}.h264"
            output = work / f"{name}.y4m"
            execute(dmiv, "h264-decode", source, output, "24", "1")
            check_y4m(output, source.with_suffix(".yuv").read_bytes(), WIDTH, HEIGHT, 24, 1)
        overlong = work / "overlong-golomb.y4m"
        expect_failure(dmiv, ["h264-decode", root / "overlong-golomb.h264", overlong, "24", "1"],
                       overlong, b"slice header: bad slice_type or truncated")
        for name, _, expected in cabac_vectors():
            output = work / f"{name}.y4m"
            execute(dmiv, "h264-decode", root / f"{name}.h264", output, "24", "1")
            check_y4m(output, expected, WIDTH, HEIGHT, 24, 1)
        for name, _, expected in reorder_vectors():
            output = work / f"{name}.y4m"
            execute(dmiv, "h264-decode", root / f"{name}.h264", output, "24", "1")
            check_y4m(output, expected, WIDTH, HEIGHT, 24, 1)
            if name == "reorder-poc-cycle":
                container = work / "reorder-container.y4m"
                execute(dmiv, "avc-decode", root / f"{name}.mp4", "0", container, "24", "1")
                check_y4m(container, expected, WIDTH, HEIGHT, 24, 1)
        invalid_poc = work / "invalid-buffering.h264"
        invalid_poc.write_bytes(invalid_buffering())
        failure_poc = work / "invalid-buffering.y4m"
        expect_failure(dmiv, ["h264-decode", invalid_poc, failure_poc, "24", "1"], failure_poc,
                       b"malformed sequence parameter set")
        invalid_cabac = work / "invalid-cabac.h264"
        failed_cabac = work / "invalid-cabac.y4m"
        for encoded, message in (
            (pcm_pair(bad_alignment=True)[0], b"invalid I_PCM byte alignment"),
            (pcm_pair()[0][:150], b"I_PCM macroblock truncated"),
            (pcm_pair(terminate=False)[0], b"CABAC slice has no termination"),
            (skip_pair(3)[0], b"slice header: cabac_init_idc out of range"),
        ):
            invalid_cabac.write_bytes(encoded)
            expect_failure(dmiv, ["h264-decode", invalid_cabac, failed_cabac, "24", "1"], failed_cabac, message)
        weighted = work / "weighted-container.y4m"
        execute(dmiv, "avc-decode", root / "weighted-fade.mp4", "0", weighted, "24", "1")
        check_y4m(weighted, (root / "weighted-fade.yuv").read_bytes(), 94, 62, 24, 1)
        source = root / "annex.h264"
        expected = source.with_suffix(".yuv").read_bytes()
        crossing = work / "crossing.h264"
        crossing.write_bytes(bytes(PAGE - 3) + source.read_bytes())
        output = work / "crossing.y4m"
        execute(dmiv, "h264-decode", crossing, output, "15", "1")
        check_y4m(output, expected, 128, 96, 15, 1)
        repeated = work / "repeated.h264"
        repeated.write_bytes(source.read_bytes() * 4)
        flushed = work / "flushed.y4m"
        execute(dmiv, "h264-decode", repeated, flushed, "15", "1")
        check_y4m(flushed, expected * 4, 128, 96, 15, 1)
        assert flushed.stat().st_size > PAGE
        # Changing the reference-frame count at an IDR replaces the plane allocation.
        alternate = root / "refchange.h264"
        reconfigured = work / "reconfigured.h264"
        reconfigured.write_bytes(source.read_bytes() + alternate.read_bytes() + source.read_bytes())
        reconfigured_output = work / "reconfigured.y4m"
        execute(dmiv, "h264-decode", reconfigured, reconfigured_output, "15", "1")
        alternate_yuv = alternate.with_suffix(".yuv").read_bytes()
        check_y4m(reconfigured_output, expected + alternate_yuv + expected, 128, 96, 15, 1)
        if exclusive:
            # Eight 4K frames exceed the 64 MiB budget of the buffered entry point.
            long_uhd = work / "uhd-large.h264"
            long_uhd.write_bytes((root / "uhd.h264").read_bytes() * 2)
            uhd = work / "uhd-large.y4m"
            execute(dmiv, "h264-decode", long_uhd, uhd, "24", "1")
            check_y4m(uhd, (root / "uhd.yuv").read_bytes() * 2, 3840, 2160, 24, 1)
            assert uhd.stat().st_size > 64 * PAGE
        failed = work / "bad.y4m"
        for name, _ in _B_MOVIES:
            b_expected = (root / f"{name}.yuv").read_bytes()
            assert len(b_expected) == 7 * 128 * 96 * 3 // 2
            b_output = work / f"{name}-annex.y4m"
            execute(dmiv, "h264-decode", root / f"{name}.h264", b_output, "12", "1")
            check_y4m(b_output, b_expected, 128, 96, 12, 1)
            b_output = work / f"{name}-avc.y4m"
            execute(dmiv, "avc-decode", root / f"{name}.mp4", "0", b_output, "12", "1")
            check_y4m(b_output, b_expected, 128, 96, 12, 1)
        for cabac in (0, 1):
            name = f"high-tx8-{cabac}"
            expected8 = (root / f"{name}.yuv").read_bytes()
            assert len(expected8) == 19 * 190 * 110 * 3 // 2
            for command, inputs, suffix in (
                ("h264-decode", (root / f"{name}.h264",), "annex"),
                ("avc-decode", (root / f"{name}.mp4", "0"), "avc"),
            ):
                output8 = work / f"{name}-{suffix}.y4m"
                execute(dmiv, command, *inputs, output8, "24", "1")
                check_y4m(output8, expected8, 190, 110, 24, 1)
        for name, _, expected8 in (*transform8_vectors(), *scaling_vectors()):
            output8 = work / f"{name}.y4m"
            execute(dmiv, "h264-decode", root / f"{name}.h264", output8, "30", "1")
            check_y4m(output8, expected8, 16, 16, 30, 1)
        for name, _ in _SCALING_MOVIES:
            expected_scales = (root / f"{name}.yuv").read_bytes()
            assert len(expected_scales) == 13 * 128 * 96 * 3 // 2
            for command, inputs, suffix in (
                ("h264-decode", (root / f"{name}.h264",), "annex"),
                ("avc-decode", (root / f"{name}.mp4", "0"), "avc"),
            ):
                output_scales = work / f"{name}-{suffix}.y4m"
                execute(dmiv, command, *inputs, output_scales, "24", "1")
                check_y4m(output_scales, expected_scales, 128, 96, 24, 1)
        for in_pps, parameter in ((False, b"sequence"), (True, b"picture")):
            malformed = work / "bad-scale-delta.h264"
            malformed.write_bytes(invalid_scaling_delta(in_pps=in_pps))
            expect_failure(dmiv, ["h264-decode", malformed, failed, "30", "1"], failed,
                           b"malformed " + parameter + b" parameter set")
        for name, _, expected_edge, width, height in deblock_vectors():
            output_edge = work / f"{name}.y4m"
            execute(dmiv, "h264-decode", root / f"{name}.h264", output_edge, "24", "1")
            check_y4m(output_edge, expected_edge, width, height, 24, 1)
        bad_init = work / "b-cabac-invalid-idc.h264"
        bad_init.write_bytes(cabac_b_skip(3)[0])
        expect_failure(dmiv, ["h264-decode", bad_init, failed, "24", "1"], failed,
                       b"slice header: cabac_init_idc out of range")
        for name, encoded, expected in (*prediction_vectors(), *cabac_prediction_vectors()):
            vector = work / f"b-{name}.h264"
            vector.write_bytes(encoded)
            output_vector = vector.with_suffix(".y4m")
            execute(dmiv, "h264-decode", vector, output_vector, "24", "1")
            check_y4m(output_vector, expected, WIDTH, HEIGHT, 24, 1)
        expect_failure(dmiv, ["avc-decode", root / "cropped.mp4", "0", failed, "30", "1"], failed, b"video track")
        expect_failure(dmiv, ["h264-decode", source, failed, "0", "1"], failed, b"frame-rate")
        invalid = work / "invalid.h264"
        invalid.write_bytes(b"not a video stream")
        expect_failure(dmiv, ["h264-decode", invalid, failed, "15", "1"], failed, b"start code")
        invalid.write_bytes(repeated.read_bytes() + b"\0\0\0\1")
        expect_failure(dmiv, ["h264-decode", invalid, failed, "15", "1"], failed, b"empty")
        published = output.read_bytes()
        result = execute(dmiv, "h264-decode", source, output, "15", "1", check=False)
        assert result.returncode == 1 and b"already exists" in result.stderr and output.read_bytes() == published
        if exclusive:
            concurrent = work / "concurrent.y4m"
            command = [dmiv, "h264-decode", source, concurrent, "15", "1"]
            with Popen(command, stdout=PIPE, stderr=PIPE) as first, Popen(command, stdout=PIPE, stderr=PIPE) as second:
                errors = [first.communicate(timeout=60)[1], second.communicate(timeout=60)[1]]
                assert sorted([first.returncode, second.returncode]) == [0, 1], errors
            assert concurrent.read_bytes() == published
        assert not list(work.glob("*.dmiv-tmp-*"))
    print("PASS H.264 Y4M, byte-exact CAVLC and CABAC I/P/B planes, reference marking, crop, fragments and publication")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    gen = actions.add_parser("generate")
    gen.add_argument("ffmpeg", type=Path)
    gen.add_argument("fixtures", type=Path)
    run_check = actions.add_parser("check")
    run_check.add_argument("dmiv", type=Path)
    run_check.add_argument("fixtures", type=Path)
    run_check.add_argument("--exclusive", action="store_true")
    both = actions.add_parser("run")
    both.add_argument("dmiv", type=Path)
    both.add_argument("ffmpeg", type=Path)
    both.add_argument("--exclusive", action="store_true")
    args = parser.parse_args()
    if args.action == "generate":
        generate(args.ffmpeg.resolve(), args.fixtures.resolve())
    elif args.action == "check":
        check(args.dmiv.resolve(), args.fixtures.resolve(), args.exclusive)
    else:
        with TemporaryDirectory(prefix="DMIV H264 reference ") as temp:
            generate(args.ffmpeg.resolve(), Path(temp))
            check(args.dmiv.resolve(), Path(temp), args.exclusive)
