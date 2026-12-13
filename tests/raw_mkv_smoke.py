# SPDX-License-Identifier: MIT OR Apache-2.0
"""Check Matroska A/V interleaving, payload identity and indexed seek."""

import argparse
import json
from pathlib import Path
import random
import struct
import subprocess
from tempfile import TemporaryDirectory

from matroska_smoke import command
from remux_mkv_smoke import elements, field, read_uint
from wav_transition_smoke import RAW_FORMAT, chunk, frames, pack_samples, pcm_format, riff


FORMATS = [
    ("mono", "gray", b"Y800", 1, 1, 1, 8),
    ("411", "yuv411p", b"Y41B", 4, 1, 3, 8),
    ("420jpeg", "yuv420p", b"I420", 2, 2, 3, 8),
    ("420mpeg2", "yuv420p", b"I420", 2, 2, 3, 8),
    ("422", "yuv422p", b"Y42B", 2, 1, 3, 8),
    ("444", "yuv444p", b"444P", 1, 1, 3, 8),
    ("444alpha", "yuva444p", b"Y4\x00\x08", 1, 1, 4, 8),
]
for depth in (9, 10, 12, 14, 16):
    FORMATS.append((f"mono{depth}", f"gray{depth}le", bytes((89, 49, 0, depth)), 1, 1, 1, depth))
    for chroma, sx, sy, index in (("420", 2, 2, 11), ("422", 2, 1, 10), ("444", 1, 1, 0)):
        FORMATS.append((f"{chroma}p{depth}", f"yuv{chroma}p{depth}le", bytes((89, 51, index, depth)),
                        sx, sy, 3, depth))


def timestamp(index, rate, scale=1):
    return (index * scale * 1_000_000 * 2 + rate) // (2 * rate)


def execute(*args):
    return subprocess.run(args, capture_output=True, check=True, timeout=60).stdout


def make_video(path, fmt, width, height, fps, count, rng, metadata=""):
    tag, _, _, sx, sy, planes, depth = fmt
    count_pixels = width * height
    if planes > 1:
        count_pixels += 2 * ((width + sx - 1) // sx) * ((height + sy - 1) // sy)
    if planes == 4:
        count_pixels += width * height
    video = []
    with path.open("wb") as handle:
        handle.write(f"YUV4MPEG2 W{width} H{height} F{fps[0]}:{fps[1]} Ip A4:3 C{tag}{metadata}\n".encode())
        for i in range(count):
            if depth == 8:
                payload = rng.randbytes(count_pixels)
            else:
                payload = struct.pack(f"<{count_pixels}H",
                                      *(rng.randrange(1 << depth) for _ in range(count_pixels)))
            marker = b"FRAME Xfixture=1\n" if i % 7 == 3 else b"FRAME\n"
            handle.write(marker + payload)
            video.append(payload)
    return video


def make_wave(path, channels, width, depth, mask, rate, count, rng):
    samples = pack_samples(frames(rng, count, channels, depth), width, depth)
    fmt = pcm_format(width, channels, rate, depth if mask is not None else None, mask)
    path.write_bytes(riff(chunk(b"JUNK", b"fixture") + chunk(b"fmt ", fmt) + chunk(b"data", samples)))
    return samples, fmt


def block(data, kind, start, stop):
    duration = None
    if kind == 0xA0:
        duration = read_uint(data, start, stop, 0x9B)
        _, start, stop = field(data, start, stop, 0xA1)
    assert data[start] in (0x81, 0x82) and not (data[start + 3] & 6)
    track = data[start] & 127
    if track == 1:
        assert kind == 0xA3 and data[start + 3] & 128
    elif track == 2:
        assert kind == 0xA0 and duration is not None
    relative = int.from_bytes(data[start + 1:start + 3], "big", signed=True)
    assert 0 <= relative < 30000
    return track, relative, duration, data[start + 4:stop]


def verify_container(data, video, audio, fps, rate, stride, fmt, wave_format, extensible, wide_bits=None):
    _, segment, end = field(data, 0, len(data), 0x18538067)
    _, seek, seek_end = field(data, segment, end, 0x114D9B74)
    for key, _, body, stop in elements(data, seek, seek_end):
        assert key == 0x4DBB
        _, kind, kind_end = field(data, body, stop, 0x53AB)
        at, _, _ = field(data, segment, end, int.from_bytes(data[kind:kind_end], "big"))
        assert read_uint(data, body, stop, 0x53AC) + segment == at

    _, info, info_end = field(data, segment, end, 0x1549A966)
    assert read_uint(data, info, info_end, 0x2AD7B1) == 1000
    _, duration_at, duration_end = field(data, info, info_end, 0x4489)
    duration, = struct.unpack(">d", data[duration_at:duration_end])
    assert duration == max(timestamp(len(video), *fps), timestamp(len(audio) // stride, rate))
    _, tracks, tracks_end = field(data, segment, end, 0x1654AE6B)
    (_, _, picture, picture_end), (_, _, sound, sound_end) = elements(data, tracks, tracks_end)
    _, video_settings, video_settings_end = field(data, picture, picture_end, 0xE0)
    _, codec, codec_end = field(data, video_settings, video_settings_end, 0x2EB524)
    assert data[codec:codec_end] == fmt[2]
    _, codec_id, codec_end = field(data, sound, sound_end, 0x86)
    assert data[codec_id:codec_end] == (b"A_MS/ACM" if extensible else b"A_PCM/INT/LIT")
    if extensible:
        _, private, private_end = field(data, sound, sound_end, 0x63A2)
        assert data[private:private_end] == wave_format
    if wide_bits is not None:
        _, tags, tags_end = field(data, segment, end, 0x1254C367)
        _, tag, tag_end = field(data, tags, tags_end, 0x7373)
        _, target, target_end = field(data, tag, tag_end, 0x63C0)
        assert read_uint(data, target, target_end, 0x63C5) == 2
        _, simple, simple_end = field(data, tag, tag_end, 0x67C8)
        _, name, name_end = field(data, simple, simple_end, 0x45A3)
        _, value, value_end = field(data, simple, simple_end, 0x4487)
        assert data[name:name_end] == b"DMIV_PCM_VALID_BITS"
        assert data[value:value_end] == str(wide_bits).encode()

    previous = (-1, 0)
    actual_cues = []
    expected_cues = []
    video_ticks = []
    audio_ticks = []
    video_index = 0
    audio_index = 0
    nonfirst_cues = 0
    last_cue = -1_000_000
    for kind, at, body, stop in elements(data, segment, end):
        if kind == 0x1F43B675:
            base = read_uint(data, body, stop, 0xE7)
            first_video = True
            packet_index = 0
            for item, position, start, stop_item in elements(data, body, stop):
                if item == 0xE7:
                    continue
                track, relative, duration, payload = block(data, item, start, stop_item)
                tick = base + relative
                assert (tick, track) >= previous
                previous = (tick, track)
                if track == 1:
                    assert tick == timestamp(video_index, *fps)
                    assert payload == video[video_index]
                    video_ticks.append(tick)
                    video_index += 1
                    if first_video and tick >= last_cue + 1_000_000:
                        expected_cues.append((tick, at - segment, position - body))
                        nonfirst_cues += packet_index > 0
                        last_cue = tick
                    first_video = False
                else:
                    assert len(payload) <= 65536 and len(payload) % stride == 0
                    assert payload == audio[audio_index:audio_index + len(payload)]
                    assert tick == timestamp(audio_index // stride, rate)
                    audio_index += len(payload)
                    assert tick + duration == timestamp(audio_index // stride, rate)
                    audio_ticks.append(tick)
                packet_index += 1
        if kind == 0x1C53BB6B:
            for key, _, point, stop_point in elements(data, body, stop):
                assert key == 0xBB
                _, track_position, track_end = field(data, point, stop_point, 0xB7)
                assert read_uint(data, track_position, track_end, 0xF7) == 1
                actual_cues.append((
                    read_uint(data, point, stop_point, 0xB3),
                    read_uint(data, track_position, track_end, 0xF1),
                    read_uint(data, track_position, track_end, 0xF0),
                ))
    assert video_index == len(video) and audio_index == len(audio)
    assert actual_cues == expected_cues
    return video_ticks, audio_ticks, nonfirst_cues


def verify_ffmpeg(ffmpeg, ffprobe, output, video, audio, ticks, rate, channels, width, fmt, seek):
    result = json.loads(execute(ffprobe, "-v", "error", "-show_streams", "-show_packets",
                                "-of", "json", output))
    picture, sound = result["streams"]
    assert picture["pix_fmt"] == fmt[1], picture
    assert picture["sample_aspect_ratio"] == "4:3", picture
    assert int(sound["channels"]) == channels and int(sound["sample_rate"]) == rate
    for index, expected in enumerate(ticks[:2]):
        assert result["streams"][index]["time_base"] == "1/1000000"
        assert [p["pts"] for p in result["packets"] if p["stream_index"] == index] == expected
    picture_raw = ["-map", "0:v:0", "-fps_mode", "passthrough", "-c:v", "rawvideo",
                   "-threads:v", "1", "-f", "rawvideo", "-"]
    assert execute(ffmpeg, "-v", "error", "-i", output, *picture_raw) == b"".join(video)
    assert execute(ffmpeg, "-v", "error", "-i", output, "-map", "0:a:0", "-c:a", f"pcm_{RAW_FORMAT[width]}",
                   "-f", RAW_FORMAT[width], "-") == audio
    if seek:
        # Seek past the second video cue to exercise the cluster-relative offset.
        for index in (29, 43):
            at = f"{ticks[0][index] / 1_000_000:.6f}"
            seek_args = [*picture_raw[:-1], "-frames:v", "1", "-"]
            assert execute(ffmpeg, "-v", "error", "-ss", at, "-i", output, *seek_args) == video[index]


def check_case(dmiv, root, options, fmt, index, *, long=False):
    rng = random.Random(410 + index)
    source, wave_path, output = root / "video.y4m", root / "audio.wav", root / "joined.mkv"
    fps = (24000, 1001) if long or index % 2 == 0 else (60000, 1001)
    count = 53 if long else 3
    channels, width, depth, mask = (
        (1, 1, 8, None), (2, 2, 16, None), (1, 3, 24, None),
        (2, 4, 20, 3), (6, 3, 24, 0x3F), (2, 4, 32, None),
    )[index % 6]
    rate = 44100 if long else 48000
    samples = (rate * 2 + (20000 if index % 2 else 101)) if long else 101
    # Large frames cross the 1 MiB native copy boundary.
    dimensions = (96, 62) if long else ((1536, 800) if index == 0 else (64, 38))
    metadata = " XCOLORRANGE=LIMITED" if fmt[0] in ("420jpeg", "420mpeg2") else ""
    video = make_video(source, fmt, *dimensions, fps, count, rng, metadata)
    audio, wave_format = make_wave(wave_path, channels, width, depth, mask, rate, samples, rng)
    command(dmiv, "mux-mkv", source, wave_path, output)
    data = output.read_bytes()
    ext = width * 8 != depth or (mask is not None and channels > 2)
    wide_bits = depth if (depth + 7) // 8 < width else None
    if wide_bits is not None:
        wave_format = pcm_format(width, channels, rate, width * 8, mask)
    ticks = verify_container(data, video, audio, fps, rate, width * channels,
                             fmt, wave_format, ext, wide_bits)
    if long:
        assert ticks[2] >= 1
    if options.ffmpeg:
        verify_ffmpeg(options.ffmpeg, options.ffprobe, output, video, audio, ticks, rate, channels, width, fmt, long)
    output.unlink()


def check_rejections(dmiv, root, native):
    video, wave_path, output = root / "video.y4m", root / "audio.wav", root / "joined.mkv"
    rng = random.Random(414)
    make_video(video, FORMATS[2], 16, 16, (24, 1), 2, rng)
    make_wave(wave_path, 1, 2, 16, None, 48000, 1601, rng)
    original = video.read_bytes()
    wave = wave_path.read_bytes()
    for bad in (original[:-1], original.replace(b" Ip ", b" It "), original.replace(b"C420jpeg", b"C420paldv")):
        video.write_bytes(bad)
        command(dmiv, "mux-mkv", video, wave_path, output, success=False)
        assert not output.exists()
    video.write_bytes(original)
    wave_path.write_bytes(wave[:-1])
    command(dmiv, "mux-mkv", video, wave_path, output, success=False)
    assert not output.exists()
    wave_path.write_bytes(wave)
    output.write_bytes(b"existing destination")
    command(dmiv, "mux-mkv", video, wave_path, output, success=False)
    assert output.read_bytes() == b"existing destination"
    output.unlink()
    if native:
        argv = [dmiv, "mux-mkv", video, wave_path, output]
        workers = [subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(2)]
        for worker in workers:
            worker.communicate(timeout=30)
        assert sorted(worker.returncode for worker in workers) == [0, 1]
        assert output.stat().st_size > len(original)
        assert sorted(p.name for p in root.iterdir()) == ["audio.wav", "joined.mkv", "video.y4m"]


def check_sparse(dmiv, root):
    video_path, wave_path, output = root / "sparse.y4m", root / "sparse.wav", root / "sparse.mkv"
    rng = random.Random(412)
    fmt = FORMATS[2]
    fps = (24, 1)
    video = make_video(video_path, fmt, 16, 16, fps, 2, rng)
    layout = pcm_format(2, 1)
    samples = pack_samples(frames(rng, 41, 1, 16), 2, 16)
    skip = (1 << 32) + 8192
    table = b"JUNK" + struct.pack("<Q", skip)
    tail = chunk(b"fmt ", layout) + b"data" + b"\xff" * 4 + samples
    whole = 12 + 8 + 28 + len(table) + 8 + skip + len(tail)
    sizes = struct.pack("<QQQI", whole - 8, len(samples), 41, 1) + table
    with wave_path.open("wb") as file:
        file.write(b"RF64" + b"\xff" * 4 + b"WAVE" + chunk(b"ds64", sizes))
        file.write(b"JUNK" + b"\xff" * 4)
        file.seek(skip, 1)
        file.write(tail)
    assert wave_path.stat().st_size == whole
    command(dmiv, "mux-mkv", video_path, wave_path, output)
    verify_container(output.read_bytes(), video, samples, fps, 48000, 2, fmt, layout, False)
    print("PASS RF64 sample payload located past 4 GiB")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dmiv", type=Path)
    parser.add_argument("--ffmpeg", type=Path)
    parser.add_argument("--ffprobe", type=Path)
    parser.add_argument("--portable", action="store_true")
    parser.add_argument("--sparse", action="store_true")
    parser.add_argument("--scratch", type=Path)
    opts = parser.parse_args()
    if opts.portable and opts.sparse:
        parser.error("the sparse fixture requires seekable native I/O")
    if bool(opts.ffmpeg) != bool(opts.ffprobe):
        parser.error("FFmpeg and FFprobe must be supplied together")
    with TemporaryDirectory(prefix="raw-mkv-", dir=opts.scratch) as folder:
        root = Path(folder)
        for i, fmt in enumerate(FORMATS):
            check_case(opts.dmiv, root, opts, fmt, i)
        check_case(opts.dmiv, root, opts, FORMATS[2], 0, long=True)
        check_case(opts.dmiv, root, opts, FORMATS[3], 1, long=True)
        check_rejections(opts.dmiv, root, not opts.portable)
        if opts.sparse:
            check_sparse(opts.dmiv, root)
    print("PASS raw Matroska mux, PCM timelines, cue offsets, format coverage and rejection checks")


if __name__ == "__main__":
    main()
