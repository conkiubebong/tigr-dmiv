# SPDX-License-Identifier: MIT OR Apache-2.0
"""Check Ogg Opus page, packet and gapless Matroska behavior with FFmpeg."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory


def command(*args):
    result = subprocess.run([str(arg) for arg in args], capture_output=True, timeout=45)
    if result.returncode:
        raise AssertionError((args, result.returncode, result.stderr.decode(errors="replace")))
    return result.stdout


def page_crc(page):
    crc = 0
    for byte in page:
        crc ^= byte << 24
        for _ in range(8):
            crc = ((crc << 1) & 0xFFFFFFFF) ^ (0x04C11DB7 if crc & 0x80000000 else 0)
    return crc


def pages(data):
    at = 0
    while at < len(data):
        assert data[at:at + 4] == b"OggS"
        size = data[at + 26]
        body = at + 27 + size
        laces = data[at + 27:body]
        end = body + sum(laces)
        assert end <= len(data)
        yield data[at + 5], *struct.unpack_from("<qII", data, at + 6), laces, data[body:end]
        at = end


def page_bytes(flags, granule, serial, seq, laces, body):
    assert len(laces) <= 255 and sum(laces) == len(body)
    payload = bytearray(struct.pack("<4sBBqIIIB", b"OggS", 0, flags, granule, serial, seq & 0xFFFFFFFF, 0, len(laces)))
    payload.extend(laces)
    payload.extend(body)
    struct.pack_into("<I", payload, 22, page_crc(payload))
    return payload


def split_audio(data):
    original = list(pages(data))
    output = bytearray()
    split = False
    for i, (flags, granule, serial, seq, laces, body) in enumerate(original):
        if not split and i >= 2 and len(laces) > 1 and laces[0] == 255:
            output += page_bytes(flags & ~4, -1, serial, seq, laces[:1], body[:255])
            output += page_bytes(flags | 1, granule, serial, seq + 1, laces[1:], body[255:])
            split = True
        else:
            output += page_bytes(flags, granule, serial, seq + split, laces, body)
    assert split
    return output


def edit_page(data, i, edit):
    return b"".join(page_bytes(*(edit(*page) if j == i else page)) for j, page in enumerate(pages(data)))


def split_tags(data):
    original = list(pages(data))
    f, g, serial, seq, _, body = original[1]
    assert f == g == 0 and body.startswith(b"OpusTags")
    body += bytes(700)
    result = bytearray(page_bytes(*original[0]))
    result += page_bytes(0, -1, serial, seq, bytes([255]), body[:255])
    rest = body[255:]
    result += page_bytes(1, 0, serial, seq + 1, bytes([255] * (len(rest) // 255) + [len(rest) % 255]), rest)
    for flags, granule, serial, seq, laces, payload in original[2:]:
        result += page_bytes(flags, granule, serial, seq + 1, laces, payload)
    return result


def encode(ffmpeg, output, channels, length, frame_duration, vbr):
    tones = "|".join(f"0.12*sin(2*PI*{411 + 82*i}*t)" for i in range(channels))
    layouts = {1: "mono", 2: "stereo", 6: "5.1"}
    generator = f"aevalsrc={tones}:s=48000:d={length}:c={layouts[channels]}"
    command(ffmpeg, "-nostdin", "-v", "error", "-f", "lavfi", "-i", generator,
            "-c:a", "libopus", "-frame_duration", frame_duration, "-vbr", vbr,
            "-b:a", 112000 if channels == 1 else 192000 if channels == 2 else 320000,
            "-mapping_family", 1 if channels > 2 else 0, "-page_duration", 100000,
            "-metadata", "title=Giọng thử Γ", "-metadata", "artist=DaoMai test", output)


def audio(ffmpeg, path):
    return command(ffmpeg, "-nostdin", "-v", "error", "-i", path, "-map", "0:a:0", "-c:a", "pcm_f32le", "-f", "f32le", "-")


def probe(ffprobe, path):
    return json.loads(command(ffprobe, "-v", "error", "-select_streams", "a:0", "-show_streams",
                              "-show_packets", "-show_format", "-show_data_hash", "sha256", "-of", "json", path))


def elements(data):
    def vint(at, size):
        first = data[at]
        width = 9 - first.bit_length()
        assert first and at + width <= len(data)
        value = int.from_bytes(data[at:at + width], "big")
        return (value ^ (1 << (7 * width)) if size else value), at + width

    at = 0
    while at < len(data):
        kind, at = vint(at, False)
        length, at = vint(at, True)
        assert length <= len(data) - at
        yield kind, data[at:at + length]
        at += length


def padding_ns(path):
    for kind, segment in elements(path.read_bytes()):
        if kind == 0x18538067:
            for child, cluster in elements(segment):
                if child == 0x1F43B675:
                    for block, group in elements(cluster):
                        if block == 0xA0:
                            for field, data in elements(group):
                                if field == 0x75A2:
                                    return int.from_bytes(data, "big", signed=True)
    return 0


def compare(dmiv, ffmpeg, ffprobe, incoming, output):
    original = probe(ffprobe, incoming)
    pcm = audio(ffmpeg, incoming)
    channels = original["streams"][0]["channels"]
    samples = len(pcm) // (4 * channels)
    metadata = json.loads(command(dmiv, "probe", incoming))
    assert metadata["container"] == "ogg"
    track, = metadata["tracks"]
    assert (track["codec"], track["channels"], track["sample_rate"], track["timescale"], track["duration_ticks"]) == (
        "opus", channels, 48000, 48000, samples), track
    command(dmiv, "remux-ogg-opus", incoming, output)
    result = probe(ffprobe, output)
    assert result["streams"][0]["codec_name"] == "opus"
    assert result["streams"][0]["channels"] == channels
    assert result["streams"][0]["extradata_hash"] == original["streams"][0]["extradata_hash"]
    actual_hashes = [packet["data_hash"] for packet in result["packets"]]
    original_hashes = [packet["data_hash"] for packet in original["packets"]]
    assert actual_hashes == original_hashes, (len(actual_hashes), len(original_hashes))
    actual = audio(ffmpeg, output)
    if actual != pcm and len(original_hashes) == 1:
        # FFmpeg's Matroska path can overwrite the only packet's discard padding
        # when it also assigns codec delay. Verify the element and decode prefix.
        side = original["packets"][0]["side_data_list"]
        trim = next(item["discard_padding"] for item in side if item["side_data_type"] == "Skip Samples")
        assert trim > 0 and padding_ns(output) == (trim * 1000000000 + 24000) // 48000
        assert len(actual) == len(pcm) + trim * channels * 4
        actual = actual[:len(pcm)]
    assert actual == pcm, (incoming.name, len(actual), len(pcm))
    tags = dict((key.lower(), value) for key, value in result["format"].get("tags", {}).items())
    assert tags.get("title") == "Giọng thử Γ" and tags.get("artist") == "DaoMai test", tags


def rejection_cases(dmiv, root, valid):
    data = valid.read_bytes()
    original = list(pages(data))
    first_audio = 2
    assert len(original) > first_audio + 1
    bad_crc = bytearray(data)
    bad_crc[-1] ^= 1
    cases = {
        "crc": bad_crc,
        "truncated": data[:-1],
        "no-eos": data[:-len(page_bytes(*original[-1]))],
        "sequence": edit_page(data, first_audio, lambda f, g, s, q, l, b: (f, g, s, q + 2, l, b)),
        "serial": edit_page(data, first_audio, lambda f, g, s, q, l, b: (f, g, s + 1, q, l, b)),
        "continuation": edit_page(data, first_audio, lambda f, g, s, q, l, b: (f | 1, g, s, q, l, b)),
        "initial-granule": edit_page(data, first_audio, lambda f, g, s, q, l, b: (f, 1, s, q, l, b)),
        "unknown-codec": edit_page(data, 0, lambda f, g, s, q, l, b: (f, g, s, q, l, b"NotOpus!" + b[8:])),
        "channel-count": edit_page(data, 0, lambda f, g, s, q, l, b: (f, g, s, q, l, b[:9] + b"\0" + b[10:])),
        "invalid-tags": edit_page(data, 1, lambda f, g, s, q, l, b: (f, g, s, q, l, b[:8] + b"\xff" * 4 + b[12:])),
        "zero-frames": edit_page(data, first_audio, lambda f, g, s, q, l, b: (f, g, s, q, l, bytes((b[0] | 3, 0)) + b[2:])),
        "chained": data + data,
    }
    for name, damaged in cases.items():
        source, target = root / (name + ".opus"), root / (name + ".mka")
        source.write_bytes(damaged)
        for args in (("probe", source), ("remux-ogg-opus", source, target)):
            result = subprocess.run([dmiv, *args], capture_output=True, timeout=20)
            assert result.returncode == 1 and result.stderr, (name, args, result.returncode, result.stderr)
        assert not target.exists()
    return len(cases)


def run(dmiv, ffmpeg, ffprobe, root, portable):
    fixtures = []
    for channels, length, frame_duration, vbr in ((1, "0.011", 20, "off"), (2, "1.17225", 40, "off"),
                                                   (6, "0.716", 20, "off"), (2, "0.964", 60, "on")):
        source = root / f"encoded-{channels}-{vbr}.opus"
        encode(ffmpeg, source, channels, length, frame_duration, vbr)
        fixtures.append(source)
    split = root / "continued.opus"
    stereo = fixtures[1].read_bytes()
    split.write_bytes(split_audio(stereo))
    fixtures.append(split)
    tags = root / "continued-tags.opus"
    tags.write_bytes(split_tags(stereo))
    fixtures.append(tags)
    offset = root / "offset.opus"
    offset.write_bytes(b"".join(page_bytes(f, g + 18000 if i >= 2 and g >= 0 else g, s, q, l, b)
                                for i, (f, g, s, q, l, b) in enumerate(pages(stereo))))
    fixtures.append(offset)
    for source in fixtures:
        compare(dmiv, ffmpeg, ffprobe, source, source.with_suffix(".mka"))

    original_pages = list(pages(stereo))
    count_to_keep = original_pages[-2][1] + 997
    assert count_to_keep < original_pages[-1][1] - 1920
    clipped = root / "trim-whole-packet.opus"
    clipped.write_bytes(edit_page(stereo, len(original_pages) - 1,
                                  lambda f, g, s, q, l, b: (f, count_to_keep, s, q, l, b)))
    clipped_mkv = clipped.with_suffix(".mka")
    command(dmiv, "remux-ogg-opus", clipped, clipped_mkv)
    pre_skip = int.from_bytes(original_pages[0][-1][10:12], "little")
    expected = audio(ffmpeg, fixtures[1])[: (count_to_keep - pre_skip) * 2 * 4]
    assert audio(ffmpeg, clipped_mkv) == expected

    ready = fixtures[1].with_suffix(".mka")
    original = ready.read_bytes()
    result = subprocess.run([dmiv, "remux-ogg-opus", fixtures[1], ready], capture_output=True, timeout=20)
    assert result.returncode == 1 and ready.read_bytes() == original
    if not portable:
        race = root / "concurrent.mka"
        args = [dmiv, "remux-ogg-opus", fixtures[1], race]
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(subprocess.run, args, capture_output=True, timeout=20) for _ in range(2)]
        assert sorted(job.result().returncode for job in futures) == [0, 1]
        assert race.read_bytes() == original
    invalid = rejection_cases(dmiv, root, fixtures[1])
    print(f"PASS {len(fixtures)} Ogg Opus packet and PCM matches, {invalid} malformed inputs, and exclusive output")


def standalone(dmiv, root):
    serial = 0x70a137e2
    head = struct.pack("<8sBBHIhB", b"OpusHead", 1, 1, 312, 48000, 0, 0)
    tags = b"OpusTags" + struct.pack("<I4sI", 4, b"DMIV", 0)
    packet = bytes((248, 255, 254))
    incoming = root / "âm.opus"
    output = root / "âm.mka"
    incoming.write_bytes(
        page_bytes(2, 0, serial, 0, bytes([len(head)]), head)
        + page_bytes(0, 0, serial, 1, bytes([len(tags)]), tags)
        + page_bytes(4, 840, serial, 2, bytes([len(packet)]), packet)
    )
    result = json.loads(command(dmiv, "probe", incoming))
    track, = result["tracks"]
    assert result["container"] == "ogg" and track["codec"] == "opus"
    assert track["channels"] == 1 and track["timescale"] == 48000 and track["duration_ticks"] == 528
    command(dmiv, "remux-ogg-opus", incoming, output)
    assert padding_ns(output) == 2500000
    assert packet in output.read_bytes()
    print("PASS Ogg Opus CLI probe, stream copy and final trim")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dmiv", type=Path)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    parser.add_argument("--standalone", action="store_true")
    parser.add_argument("--portable", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="dmiv-ogg-opus-") as folder:
        if args.standalone:
            standalone(args.dmiv.resolve(), Path(folder))
        else:
            run(args.dmiv.resolve(), args.ffmpeg, args.ffprobe, Path(folder), args.portable)
