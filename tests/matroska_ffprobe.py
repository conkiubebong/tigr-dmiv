# SPDX-License-Identifier: MIT OR Apache-2.0
"""Compare native Matroska/WebM packet bytes and presentation clocks with FFprobe."""

import argparse
from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from subprocess import PIPE, run
from tempfile import TemporaryDirectory


def produce(ffmpeg, root):
    subtitle = root / "subtitles.srt"
    subtitle.write_text("1\n00:00:00,200 --> 00:00:00,650\nfirst\n\n"
                        "2\n00:00:01,100 --> 00:00:01,450\nsecond\n", encoding="utf-8")
    inputs = [
        ffmpeg, "-v", "error", "-nostdin", "-f", "lavfi", "-i", "testsrc2=size=96x64:rate=12",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
    ]
    webm = ["-t", "1.5", "-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "6",
            "-c:a", "libopus", "-threads", "1", "-cluster_time_limit", "250"]
    output_file = root / "vp9-opus.webm"
    run([*inputs, *webm, output_file], check=True, capture_output=True)
    yield output_file, "webm", ("V_VP9", "A_OPUS")

    output_file = root / "live.webm"
    with output_file.open("wb") as output:
        run([*inputs, *webm, "-live", "1", "-f", "webm", "pipe:1"],
            check=True, stdout=output, stderr=PIPE)
    yield output_file, "webm", ("V_VP9", "A_OPUS")

    output_file = root / "reordered.mkv"
    run([*inputs, "-i", subtitle, "-map", "0:v:0", "-map", "1:a:0", "-map", "2:s:0",
         "-t", "1.5", "-c:v", "libx264", "-x264-params", "bframes=2:b-adapt=0:keyint=12:scenecut=0",
         "-c:a", "aac", "-c:s", "srt", "-threads", "1", output_file], check=True, capture_output=True)
    yield output_file, "matroska", ("V_MPEG4/ISO/AVC", "A_AAC", "S_TEXT/UTF8")


def compare(dmiv, ffprobe, path, container, codecs):
    encoded = path.read_bytes()
    ref = json.loads(run([ffprobe, "-v", "error", "-show_packets", "-show_streams", "-show_format",
                          "-show_data_hash", "sha256", "-of", "json", path],
                         check=True, capture_output=True).stdout)
    probe = json.loads(run([dmiv, "probe", path], check=True, capture_output=True).stdout)
    assert probe["container"] == container and probe["size_bytes"] == len(encoded)
    if "duration" in ref["format"]:
        assert abs(Fraction(ref["format"]["duration"]) * 10**9 - probe["duration_ns"]) <= 1000
    else:
        assert probe["duration_ns"] is None

    group = defaultdict(list)
    for item in ref["packets"]:
        group[item["stream_index"]].append(item)
    assert len(probe["tracks"]) == len(ref["streams"]) == len(codecs)
    clocks = 0
    timings = 0
    verified = 0
    for track_no, (track, ref_track, codec) in enumerate(zip(probe["tracks"], ref["streams"], codecs)):
        assert track["codec"] == codec and track["kind"] == ref_track["codec_type"], track
        if track["kind"] == "video":
            assert (track["width"], track["height"]) == (ref_track["width"], ref_track["height"])
        if track["kind"] == "audio":
            assert (track["channels"], track["sample_rate"]) == (ref_track["channels"], int(ref_track["sample_rate"]))
        result = run([dmiv, "packets", path, str(track_no)], check=True, capture_output=True)
        header, *records = (json.loads(line) for line in result.stdout.splitlines())
        assert header["number"] == track["number"] and header["index"] == track_no
        assert header["codec"] == codec and header["timescale"] == 10**9
        private = [item for item in records if item["type"] == "codec_private"]
        if "extradata_hash" in ref_track:
            config, = private
            offset, size = config["offset"], config["size"]
            assert sha256(encoded[offset:offset + size]).hexdigest() == ref_track["extradata_hash"].split(":", 1)[1]
        packets = [item for item in records if item["type"] == "packet"]
        expected = group[ref_track["index"]]
        assert header["packet_count"] == len(packets) == len(expected)
        clock = Fraction(ref_track["time_base"]) * 10**9
        for i, (packet, counterpart) in enumerate(zip(packets, expected)):
            assert packet["index"] == i and packet["dts"] is None
            assert packet["size"] == int(counterpart["size"])
            offset, size = packet["offset"], packet["size"]
            assert sha256(encoded[offset:offset + size]).hexdigest() == counterpart["data_hash"].split(":", 1)[1]
            if "pts" in counterpart:
                assert packet["pts"] is not None
                assert abs(packet["pts"] - int(counterpart["pts"]) * clock) <= clock / 2, (path.name, packet, counterpart)
                clocks += 1
            if "duration" in counterpart and packet["duration"] is not None:
                assert abs(packet["duration"] - int(counterpart["duration"]) * clock) < clock
                timings += 1
            assert packet["sync"] == ("K" in counterpart["flags"]), (path.name, packet, counterpart)
            verified += 1
    return verified, clocks, timings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dmiv", type=Path)
    parser.add_argument("ffmpeg", type=Path)
    parser.add_argument("ffprobe", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="matroska-ffprobe-") as directory:
        for path, container, codecs in produce(args.ffmpeg.resolve(), Path(directory)):
            packets, clocks, durations = compare(args.dmiv.resolve(), args.ffprobe.resolve(), path, container, codecs)
            print(f"{path.name}: {packets} payload hashes and key flags, {clocks} presentation clocks, {durations} duration comparisons")


if __name__ == "__main__":
    main()
