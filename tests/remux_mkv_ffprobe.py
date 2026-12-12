# SPDX-License-Identifier: MIT OR Apache-2.0
"""Verify Matroska stream copy against independent packet and decoder outputs."""

import argparse
from fractions import Fraction
import json
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory

from mp4_fragments_ffprobe import CASES, fixture as fragment_fixture


def execute(*args):
    result = run(args, capture_output=True, check=False, timeout=45)
    assert result.returncode == 0, (args, result.stderr)
    return result.stdout


def fixtures(ffmpeg, root):
    base = [
        ffmpeg, "-v", "error", "-nostdin", "-f", "lavfi", "-i", "testsrc2=size=96x64:rate=12",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
    ]
    codecs = [
        "-c:v", "libx264", "-x264-params", "bframes=2:b-adapt=0:keyint=6:scenecut=0",
        "-c:a", "aac", "-threads", "1",
    ]
    edited = root / "edited.mp4"
    execute(*base, "-t", "1.5", *codecs, "-color_primaries", "bt709", "-color_trc", "bt709",
            "-colorspace", "bt709", "-color_range", "tv", "-movflags", "+faststart+write_colr", edited)
    yield edited, False
    yield edited, True

    vfr = root / "vfr-gap.mov"
    execute(ffmpeg, "-v", "error", "-nostdin", "-f", "lavfi", "-i", "testsrc2=size=96x64:rate=25",
            "-itsoffset", "0.15", "-f", "lavfi", "-i", "sine=frequency=660:sample_rate=44100", "-t", "1.7",
            "-vf", "select='not(mod(n,2))+not(mod(n,5))',setsar=4/3", "-fps_mode", "vfr", *codecs, vfr)
    yield vfr, False

    audio = root / "stereo.m4a"
    execute(ffmpeg, "-v", "error", "-nostdin", "-f", "lavfi", "-i", "sine=frequency=880:sample_rate=32000",
            "-t", "1.3", "-c:a", "aac", "-ac", "2", "-threads", "1", "-use_editlist", "0", audio)
    yield audio, False

    short = root / "short-96k.m4a"
    execute(ffmpeg, "-v", "error", "-nostdin", "-f", "lavfi", "-i", "sine=frequency=310:sample_rate=96000",
            "-t", "0.007", "-c:a", "aac", "-threads", "1", "-use_editlist", "1", short)
    yield short, False


def observe(ffprobe, source, media_clock=False):
    flags = ["-ignore_editlist", "1"] if media_clock else []
    return json.loads(execute(ffprobe, "-v", "error", *flags, "-show_packets", "-show_streams",
                              "-show_data_hash", "sha256", "-of", "json", source))


def signed_video_shift(reference):
    video = reference["streams"][0]
    first = next(packet for packet in reference["packets"] if packet["stream_index"] == video["index"])
    # The fixture's first video sample has a stored PTS of zero. FFprobe
    # can add one frame to every PTS when a later composition offset is negative.
    shift = first["pts"] * Fraction(video["time_base"])
    assert shift in (Fraction(0), Fraction(1, 12)), shift
    return shift


def check_packets(reference, candidate, video_pts_shift=Fraction(0), tolerance=Fraction(51, 1_000_000),
                  *, compare_private=True):
    assert len(reference["streams"]) == len(candidate["streams"])
    total = 0
    priming = 0
    for i, (before, after) in enumerate(zip(reference["streams"], candidate["streams"])):
        common = ["codec_type", "codec_name"]
        if compare_private or before["codec_type"] == "audio":
            common.append("extradata_hash")
        if before["codec_type"] == "video":
            common.extend(("width", "height", "sample_aspect_ratio", "color_space", "color_transfer",
                           "color_primaries", "color_range"))
        else:
            common.extend(("sample_rate", "channels"))
        assert all(before.get(key) == after.get(key) for key in common), (before, after)
        src = [packet for packet in reference["packets"] if packet["stream_index"] == i]
        dst = [packet for packet in candidate["packets"] if packet["stream_index"] == i]
        assert len(src) == len(dst) > 0
        left_clock, right_clock = (Fraction(stream["time_base"]) for stream in (before, after))
        pts_adjustment = video_pts_shift if before["codec_type"] == "video" else 0
        for old, new in zip(src, dst):
            assert (old["size"], old["data_hash"]) == (new["size"], new["data_hash"])
            assert ("K" in old["flags"]) == ("K" in new["flags"])
            left_pts, right_pts = (packet["pts"] * scale
                                   for packet, scale in ((old, left_clock), (new, right_clock)))
            left_pts -= pts_adjustment
            skip_src = sum(int(entry.get("skip_samples", 0)) for entry in old.get("side_data_list", []))
            skip_dst = sum(int(entry.get("skip_samples", 0)) for entry in new.get("side_data_list", []))
            assert skip_src == skip_dst, (old, new)
            if skip_src:
                assert right_pts >= left_pts and right_pts - left_pts <= Fraction(skip_src, int(before["sample_rate"]))
                priming += skip_src
            else:
                assert abs(left_pts - right_pts) <= tolerance, (old, new, left_pts, right_pts)
        total += len(src)
    return total, priming


def decode(ffmpeg, source, media_clock, kind, *options, pixel_format="yuv420p"):
    input_flags = ["-ignore_editlist", "1"] if media_clock else []
    if kind == "video":
        format_flags = ["-map", "0:v:0", "-threads", "1", "-c:v", "rawvideo",
                        "-enc_time_base", "1:10000", "-pix_fmt", pixel_format, "-fps_mode", "passthrough"]
        label = "rawvideo"
    else:
        format_flags = ["-map", "0:a:0", "-threads", "1", "-c:a", "pcm_s16le"]
        label = "s16le"
    return execute(ffmpeg, "-v", "error", "-nostdin", *input_flags, *options, "-i", source,
                   *format_flags, "-f", label, "-")


def check_audio_pcm(reference, candidate, decoded_source, decoded_output, priming, trailing):
    stream = next(stream for stream in reference["streams"] if stream["codec_type"] == "audio")
    count = sum(packet["stream_index"] == stream["index"] for packet in reference["packets"])
    output_stream = next(stream for stream in candidate["streams"] if stream["codec_type"] == "audio")
    padding = [sum(entry.get("discard_padding", 0) for entry in packet.get("side_data_list", []))
               for packet in candidate["packets"] if packet["stream_index"] == output_stream["index"]]
    assert padding == [0] * (count - 1) + [trailing], padding
    frame_bytes = 2 * stream["channels"]
    visible = (count * 1024 - priming - trailing) * frame_bytes
    # The expected tail comes from the exact fixture inputs. Older MOV
    # decoders can return these additional samples for a short final packet.
    assert len(decoded_source) in (visible, visible + trailing * frame_bytes)
    assert len(decoded_output) == visible and decoded_output == decoded_source[:visible]
    return visible


def verify(dmiv, ffmpeg, ffprobe):
    with TemporaryDirectory(prefix="mkv-stream-copy-") as directory:
        root = Path(directory)
        for i, (source, media_clock) in enumerate(fixtures(ffmpeg, root)):
            destination = root / f"stream-copy-{i}.mkv"
            args = ["--media-clock"] if media_clock else []
            execute(dmiv, "remux-mkv", source, destination, *args)
            reference = observe(ffprobe, source, media_clock)
            candidate = observe(ffprobe, destination)
            count, priming = check_packets(reference, candidate)
            kinds = {stream["codec_type"] for stream in reference["streams"]}
            sizes = []
            for kind in sorted(kinds):
                decoded = decode(ffmpeg, source, media_clock, kind)
                actual = decode(ffmpeg, destination, False, kind)
                if kind == "audio":
                    tails = {"edited.mp4": 704, "stereo.m4a": 384, "short-96k.m4a": 352}
                    tail = 0 if media_clock else tails.get(source.name, 0)
                    sizes.append(f"{check_audio_pcm(reference, candidate, decoded, actual, priming, tail)} audio bytes")
                else:
                    assert decoded and decoded == actual, (source, kind)
                    sizes.append(f"{len(decoded)} {kind} bytes")
            if "video" in kinds and not media_clock:
                old = decode(ffmpeg, source, False, "video", "-ss", "0.713")
                new = decode(ffmpeg, destination, False, "video", "-ss", "0.713")
                assert old and old == new, (source, len(old), len(new))
            print(f"{source.name} {'media clock' if media_clock else 'edited clock'}: "
                  f"{count} packet hashes and clocks, {priming} priming samples, {', '.join(sizes)}")


def verify_fragments(dmiv, ffmpeg, ffprobe):
    with TemporaryDirectory(prefix="mkv-fragment-copy-") as directory:
        root = Path(directory)
        small_fragments = ("many-fragments.mp4", "+empty_moov+default_base_moof+frag_every_frame", False)
        for name, flags, signed in (*CASES, small_fragments):
            source = root / name
            destination = source.with_suffix(".mkv")
            fragment_fixture(ffmpeg, source, flags)
            execute(dmiv, "remux-mkv", source, destination)
            reference = observe(ffprobe, source, True)
            shift = signed_video_shift(reference) if signed else 0
            candidate = observe(ffprobe, destination)
            count, priming = check_packets(reference, candidate, shift)
            assert priming == 0
            decoded_source, ignore_edits = source, True
            if name == small_fragments[0]:
                # FFmpeg's MOV decode path can omit frames with zero
                # container duration, while its stream copy keeps them.
                copied = root / "reference.mkv"
                execute(ffmpeg, "-v", "error", "-nostdin", "-copyts", "-i", source,
                        "-map", "0", "-c", "copy", "-avoid_negative_ts", "disabled", copied)
                check_packets(reference, observe(ffprobe, copied), tolerance=Fraction(1, 2000))
                decoded_source, ignore_edits = copied, False
            pictures = decode(ffmpeg, decoded_source, ignore_edits, "video")
            pcm = decode(ffmpeg, decoded_source, ignore_edits, "audio")
            assert len(pictures) == 18 * 96 * 64 * 3 // 2 and pictures == decode(ffmpeg, destination, False, "video")
            visible_bytes = check_audio_pcm(reference, candidate, pcm, decode(ffmpeg, destination, False, "audio"),
                                            priming, 704)
            source_seek = decode(ffmpeg, decoded_source, ignore_edits, "video", "-ss", "0.713")
            output_seek = f"{float(Fraction('0.713') - shift):.6f}"
            assert source_seek and source_seek == decode(ffmpeg, destination, False, "video", "-ss", output_seek)
            print(f"{name}: {count} packet hashes and clocks, 18 exact I420 frames, {visible_bytes} exact PCM bytes")

def video_mapping_fixtures(ffmpeg, root):
    prefix = [ffmpeg, "-v", "error", "-nostdin", "-f", "lavfi", "-i"]
    test_input = "testsrc2=size=128x96:rate=12"
    gop = "pools=none:frame-threads=1:log-level=error:keyint=6:min-keyint=6:scenecut=0:bframes=2"
    hvc1 = root / "hevc-aac.mp4"
    execute(*prefix, test_input, "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
            "-t", "1.5", "-c:v", "libx265", "-preset", "ultrafast", "-x265-params", gop,
            "-tag:v", "hvc1", "-c:a", "aac", "-threads", "1", hvc1)
    yield hvc1, "hevc", b"hvc1", 18

    hev1 = root / "hevc-main10-fragmented.mp4"
    execute(*prefix, test_input, "-frames:v", "12", "-c:v", "libx265", "-preset", "ultrafast",
            "-x265-params", gop + ":repeat-headers=1", "-pix_fmt", "yuv420p10le", "-tag:v", "hev1",
            "-threads", "1", "-movflags", "+empty_moov+frag_keyframe+default_base_moof",
            "-use_editlist", "0", hev1)
    yield hev1, "hevc", b"hev1", 12

    for depth, layout in ((8, []), (10, ["-movflags", "+empty_moov+frag_keyframe+default_base_moof"])):
        vp9 = root / f"vp9-{depth}.mp4"
        pixel_format = "yuv420p" if depth == 8 else "yuv420p10le"
        execute(*prefix, test_input, "-frames:v", "12", "-c:v", "libvpx-vp9", "-cpu-used", "8",
                "-g", "6", "-threads", "1", "-pix_fmt", pixel_format, "-vf", "setsar=4/3",
                "-use_editlist", "0", *layout, vp9)
        yield vp9, "vp9", b"vp09", 12

    for profile, fourcc in enumerate((b"apco", b"apcs", b"apcn", b"apch", b"ap4h", b"ap4x")):
        mov = root / f"prores-{fourcc.decode()}.mov"
        if profile < 4:
            source = test_input
            pixel_format = "yuv422p10le"
        else:
            # Give the source a nonconstant alpha plane.
            source = test_input + r",format=yuva444p10le,geq=lum=p(X\,Y):cb=p(X\,Y):cr=p(X\,Y):a=X/W*1023"
            pixel_format = "yuva444p10le"
        if profile == 3:
            duration = ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
                        "-t", "0.5", "-c:a", "aac"]
        else:
            duration = ["-frames:v", "6"]
        execute(*prefix, source, *duration, "-c:v", "prores_ks", "-profile:v", str(profile),
                "-pix_fmt", pixel_format, "-threads", "1", mov)
        yield mov, "prores", fourcc, 6


def verify_video_mappings(dmiv, ffmpeg, ffprobe):
    with TemporaryDirectory(prefix="mkv-video-mappings-") as directory:
        root = Path(directory)
        for source, codec, fourcc, frame_count in video_mapping_fixtures(ffmpeg, root):
            destination = source.with_suffix(".mkv")
            execute(dmiv, "remux-mkv", source, destination)
            reference = observe(ffprobe, source)
            candidate = observe(ffprobe, destination)
            video = reference["streams"][0]
            output = candidate["streams"][0]
            assert video["codec_name"] == output["codec_name"] == codec
            assert video["codec_tag_string"].encode() == fourcc
            assert video["pix_fmt"] == output["pix_fmt"]
            if codec == "prores":
                assert output["codec_tag_string"].encode() == fourcc
                assert output["extradata_size"] == 4
            count, priming = check_packets(reference, candidate, compare_private=(codec == "hevc"))
            pixel_format = video["pix_fmt"]
            expected = decode(ffmpeg, source, False, "video", pixel_format=pixel_format)
            actual = decode(ffmpeg, destination, False, "video", pixel_format=pixel_format)
            assert expected and expected == actual, (source, pixel_format)
            unit = video["width"] * video["height"]
            if pixel_format.startswith("yuva444p"):
                stride = 8 * unit
                alpha = actual[6 * unit:stride]
                assert alpha[0:2] != alpha[2 * (video["width"] - 1):2 * video["width"]]
            elif pixel_format == "yuv422p10le":
                stride = 4 * unit
            elif pixel_format == "yuv420p10le":
                stride = 3 * unit
            else:
                assert pixel_format == "yuv420p"
                stride = 3 * unit // 2
            assert len(actual) == frame_count * stride
            if len(reference["streams"]) == 2:
                # The HEVC and ProRes sources span 72000 and 24000 PCM frames.
                tail = 704 if codec == "hevc" else 576
                check_audio_pcm(reference, candidate, decode(ffmpeg, source, False, "audio"),
                                decode(ffmpeg, destination, False, "audio"), priming, tail)
            seek = ("-seek_timestamp", "1", "-ss", "0.31")
            source_seek = decode(ffmpeg, source, False, "video", *seek, pixel_format=pixel_format)
            output_seek = decode(ffmpeg, destination, False, "video", *seek, pixel_format=pixel_format)
            assert source_seek and source_seek == output_seek
            print(f"{source.name}: {count} packet hashes and clocks, {frame_count} exact {pixel_format} frames")


def av1_fixtures(ffmpeg, root):
    source = [ffmpeg, "-v", "error", "-nostdin", "-f", "lavfi", "-i", "testsrc2=size=128x96:rate=12"]
    codec = ["-c:v", "libaom-av1", "-cpu-used", "8", "-g", "6", "-threads", "1", "-row-mt", "0"]
    regular = root / "av1-aac.mp4"
    execute(*source, "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
            "-t", "1.5", *codec, "-lag-in-frames", "8", "-c:a", "aac", regular)
    yield regular, 18

    for flags, label in (("+delay_moov", "delayed"), ("+empty_moov", "early")):
        fragments = root / f"av1-main10-{label}.mp4"
        execute(*source, "-frames:v", "12", *codec, "-pix_fmt", "yuv420p10le", "-lag-in-frames", "0",
                "-color_primaries", "bt2020", "-color_trc", "smpte2084", "-colorspace", "bt2020nc",
                "-movflags", "+frag_keyframe+default_base_moof" + flags, "-use_editlist", "0", fragments)
        yield fragments, 12

    high = root / "av1-profile2.mp4"
    execute(*source, "-frames:v", "6", *codec, "-pix_fmt", "yuv444p12le", "-lag-in-frames", "0", high)
    yield high, 6

    still = root / "av1-reduced-still.mp4"
    execute(*source, "-frames:v", "1", *codec, "-still-picture", "1", still)
    yield still, 1


def verify_av1(dmiv, ffmpeg, ffprobe):
    with TemporaryDirectory(prefix="mkv-av1-") as directory:
        for source, frames in av1_fixtures(ffmpeg, Path(directory)):
            destination = source.with_suffix(".mkv")
            reference = observe(ffprobe, source)
            execute(dmiv, "remux-mkv", source, destination)
            candidate = observe(ffprobe, destination)
            old, new = reference["streams"][0], candidate["streams"][0]
            assert old["codec_name"] == new["codec_name"] == "av1"
            assert (old["width"], old["height"]) == (new["width"], new["height"]) == (128, 96)
            assert old["pix_fmt"] == new["pix_fmt"]
            # Some FFmpeg versions reconstruct decoder data for an empty on-disk av1C.
            mp4 = source.read_bytes()
            box_type = mp4.index(b"av1C")
            config_present = int.from_bytes(mp4[box_type - 4:box_type], "big") > 8
            if not config_present:
                assert new["extradata_size"] == 4
            count, priming = check_packets(reference, candidate, compare_private=config_present)
            pixel = old["pix_fmt"]
            frame_span = {"yuv420p": 128 * 96 * 3 // 2, "yuv420p10le": 128 * 96 * 3, "yuv444p12le": 128 * 96 * 6}
            pictures = decode(ffmpeg, source, False, "video", pixel_format=pixel)
            decoded = decode(ffmpeg, destination, False, "video", pixel_format=pixel)
            assert len(decoded) == frames * frame_span[pixel] and decoded == pictures
            if len(reference["streams"]) == 2:
                check_audio_pcm(reference, candidate, decode(ffmpeg, source, False, "audio"),
                                decode(ffmpeg, destination, False, "audio"), priming, 704)
            if frames > 1:
                seek = ("-seek_timestamp", "1", "-ss", "0.27")
                old_seek = decode(ffmpeg, source, False, "video", *seek, pixel_format=pixel)
                new_seek = decode(ffmpeg, destination, False, "video", *seek, pixel_format=pixel)
                assert old_seek and old_seek == new_seek, (source.name, len(old_seek), len(new_seek))
            print(f"{source.name}: {count} AV1/AAC packet hashes and clocks, {frames} exact {pixel} frames")


def opus_fixtures(ffmpeg, root):
    source = [ffmpeg, "-v", "error", "-nostdin", "-f", "lavfi", "-i", "sine=1100:sample_rate=48000"]
    codec = ["-t", "0.707", "-c:a", "libopus", "-threads", "1"]
    cases = [
        ("opus-edited", [], 1, 20, 312),
        ("opus-noedit", ["-use_editlist", "0"], 1, 20, 0),
        ("opus-delayed", ["-movflags", "+delay_moov+default_base_moof+frag_keyframe"], 1, 20, 312),
        ("opus-early", ["-movflags", "+empty_moov+default_base_moof+frag_every_frame"], 1, 20, 0),
        ("opus-surround", ["-ac", "6", "-mapping_family", "1"], 6, 10, 312),
    ]
    for label, flags, channels, frame_ms, skip in cases:
        path = root / f"{label}.mp4"
        execute(*source, *codec, "-frame_duration", str(frame_ms), *flags, path)
        yield path, channels, frame_ms * 48, skip


def audio_pcm32(ffmpeg, path):
    return execute(ffmpeg, "-v", "error", "-nostdin", "-i", path, "-map", "0:a:0",
                   "-threads", "1", "-c:a", "pcm_s32le", "-f", "s32le", "-")


def verify_audio_mappings(dmiv, ffmpeg, ffprobe):
    with TemporaryDirectory(prefix="mkv-audio-") as directory:
        root = Path(directory)
        pcm_samples = 33936  # 707 ms of source audio at the Opus decoder clock
        for source, channels, frame, skip in opus_fixtures(ffmpeg, root):
            src = observe(ffprobe, source, media_clock=True)
            payloads = [p["data_hash"] for p in src["packets"]]
            width = channels * 4
            for raw in (False, True):
                output = source.with_suffix(".raw.mkv" if raw else ".mkv")
                execute(dmiv, "remux-mkv", source, output, *(("--media-clock",) if raw else ()))
                observed = observe(ffprobe, output)
                assert [p["data_hash"] for p in observed["packets"]] == payloads
                stream = observed["streams"][0]
                assert (stream["codec_name"], stream["sample_rate"], stream["channels"]) == ("opus", "48000", channels)
                clock = Fraction(stream["time_base"])
                delay = 0 if raw else skip
                for i, packet in enumerate(observed["packets"]):
                    assert abs(packet["pts"] * clock - Fraction(i * frame - delay, 48000)) <= clock / 2
            coded = audio_pcm32(ffmpeg, source.with_suffix(".raw.mkv"))
            playable = audio_pcm32(ffmpeg, source.with_suffix(".mkv"))
            assert len(coded) == len(payloads) * frame * width
            assert playable == coded[skip * width:(pcm_samples + 312) * width]
            print(f"{source.name}: {len(payloads)} Opus packet hashes, {len(playable) // width} exact PCM frames")

        for rate, depth in ((44100, 16), (96000, 24)):
            source = root / f"flac-{rate}-{depth}.mp4"
            output = source.with_suffix(".mkv")
            execute(ffmpeg, "-v", "error", "-nostdin", "-f", "lavfi", "-i",
                    f"aevalsrc=0.5*sin(2*PI*617*t)|0.25*sin(2*PI*1231*t):s={rate}:d=0.707",
                    "-c:a", "flac", "-sample_fmt", "s16" if depth == 16 else "s32",
                    "-bits_per_raw_sample", str(depth), "-strict", "experimental", "-threads", "1", source)
            execute(dmiv, "remux-mkv", source, output)
            original, copied = (observe(ffprobe, path) for path in (source, output))
            count, _ = check_packets(original, copied)
            assert copied["streams"][0]["codec_name"] == "flac"
            assert int(copied["streams"][0]["bits_per_raw_sample"]) == depth
            reference, playback = (audio_pcm32(ffmpeg, path) for path in (source, output))
            assert playback == reference and len(playback) == (rate * 707 + 999) // 1000 * 8
            print(f"{source.name}: {count} FLAC packet hashes, {len(playback) // 8} exact stereo PCM frames")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("dmiv", "ffmpeg", "ffprobe"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    tools = args.dmiv.resolve(), args.ffmpeg.resolve(), args.ffprobe.resolve()
    verify(*tools)
    verify_fragments(*tools)
    verify_video_mappings(*tools)
    verify_av1(*tools)
    verify_audio_mappings(*tools)
