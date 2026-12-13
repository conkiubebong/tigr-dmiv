# SPDX-License-Identifier: MIT OR Apache-2.0
"""Check HLS byte ranges, closed segment starts and decoded playback."""

import argparse
import concurrent.futures
import os
import re
import struct
import subprocess
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import quote, unquote, urlsplit

from mp4_avc_smoke import PPS, SPS, START, lengths
from mp4_packets_smoke import movie, u32s
from mpegts_smoke import pes_index, tracks
from remux_mkv_smoke import aac_fixture, fixture, sample_entry, tables
from remux_ts_smoke import adts_frames, transport_layout


def execute(*command, check=True):
    return subprocess.run([str(part) for part in command], timeout=120, check=check,
                          capture_output=True)


def package(executable, source, playlist, millis):
    result = execute(executable, "hls-vod", source, playlist, "--segment-ms", millis)
    assert not result.stdout and not result.stderr, result


def inspect_playlist(playlist):
    data = playlist.read_bytes()
    assert not data.startswith(b"\xef\xbb\xbf")
    lines = data.decode("ascii").splitlines()
    assert lines[0] == "#EXTM3U"
    assert "#EXT-X-VERSION:4" in lines
    assert "#EXT-X-PLAYLIST-TYPE:VOD" in lines
    assert "#EXT-X-INDEPENDENT-SEGMENTS" in lines
    assert lines[-1] == "#EXT-X-ENDLIST"
    target = int(next(line.split(":")[1] for line in lines if line.startswith("#EXT-X-TARGETDURATION:")))
    expected_uri = quote(playlist.name + ".ts", safe="")
    extent = 0
    records = []
    for i, line in enumerate(lines):
        if not line.startswith("#EXTINF:"):
            continue
        duration = Decimal(line[8:-1])
        assert duration > 0 and duration <= target
        assert lines[i + 1].startswith("#EXT-X-BYTERANGE:") and lines[i + 2] == expected_uri
        count, offset = map(int, lines[i + 1][len("#EXT-X-BYTERANGE:"):].split("@"))
        assert count > 0 and count % 188 == 0 and extent == offset
        records.append((count, offset, duration))
        extent += count
    media = playlist.with_name(playlist.name + ".ts")
    assert records and media.stat().st_size == extent
    wire = media.read_bytes()
    for count, offset, _ in records:
        assert wire[offset] == 0x47 and wire[offset + 188] == 0x47 and wire[offset + count - 188] == 0x47
        assert (wire[offset + 1] & 31) == 0 and wire[offset + 2] == 0
        assert ((wire[offset + 189] & 31) << 8) | wire[offset + 190] == 4096
    transport_layout(wire, 256)
    return records, media


def extract(executable, media, output):
    execute(executable, "ts-extract", media, 256, output)
    data = output.read_bytes()
    output.unlink()
    return data


def synthetic(executable, directory, exclusive):
    source = directory / "gốc.mp4"
    manifest = directory / "chương 1 #đẹp%.m3u8"
    elementary = directory / "sample.es"
    packets = [b"\x65first", b"\x41second", b"\x41false-sync", b"\x41fourth", b"\x65next-idr", b"\x41last"]
    samples = [lengths([packet], 2) for packet in packets]
    blob = fixture(samples, descriptions=[sample_entry(2)], timescale=1000, duration=1500, overrides={
        b"stts": u32s(0, 1, 6, 250), b"stss": u32s(0, 3, 1, 3, 5),
    })
    source.write_bytes(blob)
    package(executable, source, manifest, 500)
    records, media = inspect_playlist(manifest)
    assert [segment[2] for segment in records] == [Decimal("1.0"), Decimal("0.5")]
    assert source.read_bytes() == blob
    assert tracks(executable, media)[0]["codec"] == "h264"
    expected = b""
    for i, packet in enumerate(packets):
        expected += START + b"\x09\xf0"
        # The transport writer repeats existing out-of-band decoder config at
        # every declared MP4 sync sample. The HLS cut also requires a real IDR.
        if i in (0, 2, 4):
            expected += START + SPS + START + PPS
        expected += START + packet
    assert extract(executable, media, elementary) == expected
    wire = media.read_bytes()
    assert [row["pts_90k"] for row in pes_index(executable, media, 256)] == [
        63000 + index * 22500 for index in range(6)
    ]
    old_manifest = manifest.read_bytes()
    failed = execute(executable, "hls-vod", source, manifest, check=False)
    assert failed.returncode == 1 and b"already exists" in failed.stderr
    assert manifest.read_bytes() == old_manifest and media.read_bytes() == wire
    manifest.unlink()
    failed = execute(executable, "hls-vod", source, manifest, check=False)
    assert failed.returncode == 1 and b"already exists" in failed.stderr
    assert media.read_bytes() == wire and not manifest.exists()
    media.unlink()
    manifest.write_bytes(b"existing")
    failed = execute(executable, "hls-vod", source, manifest, check=False)
    assert failed.returncode == 1 and b"already exists" in failed.stderr
    assert not media.exists() and manifest.read_bytes() == b"existing"
    manifest.unlink()

    audio = [bytes([i + 1]) * (60 + i % 4) for i in range(28)]
    source.write_bytes(aac_fixture(audio, [1024] * len(audio), bytes.fromhex("1190"), 48000))
    package(executable, source, manifest, 100)
    records, media = inspect_playlist(manifest)
    assert len(records) == 6
    assert abs(sum(row[2] for row in records) - Decimal(28 * 1024) / 48000) < Decimal("0.000005")
    assert [frame for _, _, frame in adts_frames(extract(executable, media, elementary))] == audio
    manifest.unlink()
    media.unlink()

    # A non-IDR presented as the first keyframe cannot bootstrap a segment.
    source.write_bytes(fixture([lengths([b"\x41not-idr"], 4)]))
    failed = execute(executable, "hls-vod", source, manifest, check=False)
    assert failed.returncode == 1 and b"IDR" in failed.stderr
    assert not media.exists() and not manifest.exists()
    source.write_bytes(blob)
    for options in (("--segment-ms", 0), ("--bogus", 90)):
        failed = execute(executable, "hls-vod", source, manifest, *options, check=False)
        assert failed.returncode != 0 and not media.exists() and not manifest.exists()
    if os.name != "nt":
        invalid = directory / "bad\\segment.m3u8"
        failed = execute(executable, "hls-vod", source, invalid, check=False)
        assert failed.returncode == 1 and b"relative filename" in failed.stderr
        assert not invalid.exists() and not invalid.with_name(invalid.name + ".ts").exists()

    if exclusive:
        big = lengths([b"\x65" + b"j" * (1048576 + 500)], 4)
        late_error = fixture([big, b"\0\0\0\x60\x41"], overrides={b"stss": u32s(0, 1, 1)})
        source.write_bytes(late_error)
        failed = execute(executable, "hls-vod", source, manifest, check=False)
        assert failed.returncode == 1 and not media.exists() and not manifest.exists()
        assert not list(directory.glob("*.dmiv-tmp-*"))
        source.write_bytes(blob)

        def writer(_):
            return execute(executable, "hls-vod", source, manifest, "--segment-ms", 500, check=False).returncode

        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(writer, range(2))) == [0, 1]
        assert inspect_playlist(manifest)[1].read_bytes() == wire
        assert not list(directory.glob("*.dmiv-tmp-*"))


def framehash(ffmpeg, source):
    output = execute(ffmpeg, "-nostdin", "-v", "error", "-threads", 1, "-i", source,
                     "-map", "0:v:0", "-fps_mode", "passthrough", "-pix_fmt", "yuv420p",
                     "-c:v", "rawvideo", "-threads", 1, "-f", "framehash", "pipe:1").stdout
    return [line.split(b",")[-1].strip() for line in output.splitlines() if line and not line.startswith(b"#")]


def check_sparse(executable, directory):
    source = directory / "sparse.mp4"
    manifest = directory / "sparse.m3u8"
    offset = (1 << 32) + 128
    payload = b"\x65high-offset"
    sample = lengths([payload], 4)
    with source.open("wb") as stream:
        stream.write(struct.pack(">I4sQ", 1, b"free", offset))
        stream.seek(offset)
        stream.write(struct.pack(">I4s", len(sample) + 8, b"mdat") + sample)
        stream.write(movie(tables([sample], [offset + 8])))
    package(executable, source, manifest, 250)
    records, media = inspect_playlist(manifest)
    assert len(records) == 1
    assert extract(executable, media, directory / "sparse.h264") == START + b"\x09\xf0" + START + SPS + START + PPS + START + payload


def audiohash(ffmpeg, source):
    return execute(ffmpeg, "-nostdin", "-v", "error", "-i", source,
                   "-map", "0:a:0", "-c:a", "pcm_s16le", "-f", "hash", "-hash", "sha256", "pipe:1").stdout


def http_playback(ffmpeg, manifest, media, video, audio):
    requests = []
    files = {
        "/" + manifest.name: (manifest.read_bytes(), "application/vnd.apple.mpegurl"),
        "/" + media.name: (media.read_bytes(), "video/mp2t"),
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            path = unquote(urlsplit(self.path).path)
            if path not in files:
                self.send_error(404)
                return
            payload, mime = files[path]
            first, last = 0, len(payload) - 1
            byte_range = self.headers.get("Range")
            if byte_range is not None:
                match = re.fullmatch(r"bytes=(\d+)-(\d*)", byte_range)
                if match is None:
                    self.send_error(416)
                    return
                first = int(match[1])
                last = min(last, int(match[2])) if match[2] else last
                if first > last:
                    self.send_error(416)
                    return
                requests.append((path, first, last))
            self.send_response(206 if byte_range else 200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(last - first + 1))
            self.send_header("Accept-Ranges", "bytes")
            if byte_range:
                self.send_header("Content-Range", f"bytes {first}-{last}/{len(payload)}")
            self.end_headers()
            try:
                self.wfile.write(payload[first:last + 1])
            except (BrokenPipeError, ConnectionResetError):
                pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/{quote(manifest.name, safe='')}"
            assert framehash(ffmpeg, url) == video
            assert audiohash(ffmpeg, url) == audio
            assert any(path == "/" + media.name and first > 0 for path, first, _ in requests)
        finally:
            server.shutdown()
            worker.join()


def compare(executable, ffmpeg, directory):
    base = [ffmpeg, "-nostdin", "-hide_banner", "-v", "error", "-y"]
    fixtures = [
        ("avc", "libx264", ["-preset", "veryfast", "-g", "12", "-sc_threshold", "0", "-bf", "2"], []),
        ("hevc", "libx265", ["-preset", "ultrafast", "-g", "12", "-bf", "2",
                             "-x265-params", "open-gop=0:scenecut=0:pools=none:frame-threads=1:log-level=error",
                             "-tag:v", "hvc1"], ["-movflags", "empty_moov+default_base_moof+frag_keyframe"]),
    ]
    for name, encoder, controls, fragment in fixtures:
        source = directory / f"{name}.mp4"
        playlist = directory / f"danh sách {name} #%.m3u8"
        reference = directory / f"{name}-reference.ts"
        execute(*base, "-f", "lavfi", "-i", "testsrc2=size=192x112:rate=25",
                "-f", "lavfi", "-i", "sine=frequency=997:sample_rate=48000", "-t", "2.28",
                "-map", "0:v", "-map", "1:a", "-c:v", encoder, "-threads:v", 1, *controls,
                "-c:a", "aac", *fragment, source)
        package(executable, source, playlist, 480)
        records, media = inspect_playlist(playlist)
        assert len(records) >= 4, (name, records)
        execute(*base, "-i", source, "-map", "0", "-c", "copy", "-f", "mpegts", reference)
        video = framehash(ffmpeg, source)
        assert video and framehash(ffmpeg, media) == video
        audio = audiohash(ffmpeg, reference)
        assert audiohash(ffmpeg, media) == audio
        observed = []
        raw = media.read_bytes()
        for i, (size, offset, _) in enumerate(records):
            segment = directory / f"{name}-segment-{i}.ts"
            segment.write_bytes(raw[offset:offset + size])
            decoded = framehash(ffmpeg, segment)
            assert decoded, (name, i)
            observed.extend(decoded)
        assert observed == video
        http_playback(ffmpeg, playlist, media, video, audio)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--exclusive", action="store_true")
    parser.add_argument("--sparse", action="store_true")
    parser.add_argument("--ffmpeg", type=Path)
    args = parser.parse_args()
    executable = args.binary.resolve()
    with TemporaryDirectory() as directory:
        root = Path(directory)
        synthetic(executable, root, args.exclusive)
        if args.sparse:
            check_sparse(executable, root)
        if args.ffmpeg:
            compare(executable, args.ffmpeg.resolve(), root)
    print("PASS HLS byte ranges, closed boundaries, transport clocks and publication")


if __name__ == "__main__":
    main()
