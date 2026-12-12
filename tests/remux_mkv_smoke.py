# SPDX-License-Identifier: MIT OR Apache-2.0
"""Exercise the MP4-to-Matroska writer with exact structural fixtures."""

import argparse
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

from matroska_smoke import command as read_json
from mp4_avc_smoke import avc_entry, lengths
from mp4_fragments_smoke import NON_SYNC, VIDEO, moof, tfdt, tfhd, trex, trun
from mp4_packets_smoke import box, movie, u32s


def sample_entry(width=4, kind=b"avc1", aspect=(4, 3)):
    entry = bytearray(avc_entry(width, kind=kind))
    struct.pack_into(">HH", entry, 32, 96, 64)
    if aspect:
        entry.extend(box(b"pasp", u32s(*aspect)))
    entry.extend(box(b"colr", b"nclx" + struct.pack(">HHHB", 1, 13, 6, 128)))
    struct.pack_into(">I", entry, 0, len(entry))
    return bytes(entry)


def tables(samples, offsets, descriptions=None):
    if descriptions is None:
        descriptions = [sample_entry()]
    return {
        b"stsd": u32s(0, len(descriptions)) + b"".join(descriptions),
        b"stsc": u32s(0, 1, 1, 1, 1),
        b"stsz": u32s(0, 0, len(samples), *(len(payload) for payload in samples)),
        b"stts": u32s(0, 1, len(samples), 120),
        b"co64": u32s(0, len(offsets)) + struct.pack(f">{len(offsets)}Q", *offsets),
    }


def fixture(samples, *, overrides=None, descriptions=None, **kwargs):
    positions = []
    at = 8
    for payload in samples:
        positions.append(at)
        at += len(payload)
    entries = tables(samples, positions, descriptions)
    entries.update(overrides or {})
    return box(b"mdat", b"".join(samples)) + movie(entries, **kwargs)


def expect_success(dmiv, source, destination, *options):
    result = subprocess.run([dmiv, "remux-mkv", source, destination, *options], capture_output=True, timeout=30)
    assert result.returncode == 0 and not result.stdout and not result.stderr, result


def elements(data, start=0, end=None):
    end = len(data) if end is None else end
    while start < end:
        at = start
        width = 9 - data[at].bit_length()
        identity = int.from_bytes(data[at:at + width], "big")
        at += width
        width = 9 - data[at].bit_length()
        size = int.from_bytes(data[at:at + width], "big") ^ (1 << (width * 7))
        assert size < (1 << (width * 7)) - 1
        body = at + width
        start = body + size
        assert start <= end
        yield identity, at - (identity.bit_length() + 7) // 8, body, start
    assert start == end


def field(data, body, end, key):
    ((_, at, start, stop),) = [element for element in elements(data, body, end) if element[0] == key]
    return at, start, stop


def read_uint(data, body, end, key):
    _, start, stop = field(data, body, end, key)
    return int.from_bytes(data[start:stop], "big")


def check_seek_tables(data, expected):
    _, segment, end = field(data, 0, len(data), 0x18538067)
    seek_at, seek, seek_end = field(data, segment, end, 0x114D9B74)
    assert seek_at == segment
    indices = {}
    for key, _, body, stop in elements(data, seek, seek_end):
        assert key == 0x4DBB
        indices[read_uint(data, body, stop, 0x53AB)] = read_uint(data, body, stop, 0x53AC)
    for key in (0x1549A966, 0x1654AE6B, 0x1C53BB6B):
        at, _, _ = field(data, segment, end, key)
        assert indices[key] == at - segment
    _, cues, cues_end = field(data, segment, end, 0x1C53BB6B)
    found = []
    for key, _, body, stop in elements(data, cues, cues_end):
        assert key == 0xBB
        found.append(read_uint(data, body, stop, 0xB3))
        _, seek, seek_end = field(data, body, stop, 0xB7)
        assert read_uint(data, seek, seek_end, 0xF7) == 1
        cluster_at = read_uint(data, seek, seek_end, 0xF1) + segment
        cluster, at, cluster_body, cluster_end = next(elements(data, cluster_at, end))
        assert cluster == 0x1F43B675 and at == cluster_at
        kind, _, first_block, _ = list(elements(data, cluster_body, cluster_end))[1]
        assert kind == 0xA3 and data[first_block + 3] & 128
        actual = read_uint(data, cluster_body, cluster_end, 0xE7)
        actual += int.from_bytes(data[first_block + 1:first_block + 3], "big", signed=True)
        assert actual == found[-1]
    assert found == expected

    _, tracks, tracks_end = field(data, segment, end, 0x1654AE6B)
    _, track, track_end = field(data, tracks, tracks_end, 0xAE)
    _, video, video_end = field(data, track, track_end, 0xE0)
    _, color, color_end = field(data, video, video_end, 0x55B0)
    assert [read_uint(data, color, color_end, key) for key in (0x55BB, 0x55BA, 0x55B1, 0x55B9)] == [1, 13, 6, 2]


def verify_spans(dmiv, destination, samples, clocks, durations):
    data = destination.read_bytes()
    probe, = read_json(dmiv, "probe", destination)
    assert probe["container"] == "matroska" and probe["timestamp_scale_ns"] == 100_000
    assert len(probe["tracks"]) == 1 and probe["tracks"][0]["codec"] == "V_MPEG4/ISO/AVC"
    _, config, *packets = read_json(dmiv, "packets", destination, "0")
    assert config["type"] == "codec_private" and data[config["offset"]] == 1
    assert len(packets) == len(samples)
    for packet, sample, pts, duration in zip(packets, samples, clocks, durations):
        assert packet["pts"] == pts and packet["duration"] == duration
        assert packet["size"] == len(sample)
        at = packet["offset"]
        assert data[at:at + packet["size"]] == sample
    return data, packets


def check_sparse(dmiv, source, destination):
    offset = (1 << 32) + 81
    sample = lengths([b"\x65after 4 GiB"], 4)
    end = offset + len(sample)
    with source.open("wb") as file:
        file.write(struct.pack(">I4sQ", 1, b"mdat", end))
        file.seek(offset)
        file.write(sample)
        file.write(movie(tables([sample], [offset])))
    assert source.stat().st_blocks * 512 < 65536
    expect_success(dmiv, source, destination)
    verify_spans(dmiv, destination, [sample], [0], [100_000_000])
    destination.unlink()


def fragment_initialization(initial=None, edit_start=None, second_track=False):
    if initial is None:
        entries = tables([], [])
        entries.update({b"stsc": u32s(0, 0), b"stts": u32s(0, 0)})
    else:
        entries = tables([initial], [8])
    headers = b""
    clock = b""
    if edit_start is not None:
        headers += box(b"edts", box(b"elst", u32s(0, 1, 0, edit_start, 65536)))
        clock = box(b"mvhd", u32s(0, 0, 0, 1000, 0, 0))
    tracks = []
    defaults = []
    for track_id in range(VIDEO, VIDEO + (2 if second_track else 1)):
        track_header = box(b"tkhd", u32s(0, 0, 0, track_id, 0))
        tracks.append(box(b"trak", track_header + headers + movie(entries)[16:]))
        defaults.append(trex(track_id, duration=120, flags=0))
    return box(b"moov", clock + b"".join(tracks) + box(b"mvex", b"".join(defaults)))


def check_fragmented(dmiv, source, destination):
    samples = [lengths([nal], 4) for nal in (b"\x65first", b"\x41middle", b"\x65third")]
    start = fragment_initialization(edit_start=120)
    header = tfhd(moof=True) + tfdt(120)

    def fragment(offset):
        return moof(header + trun(3, offset=offset, size=[len(sample) for sample in samples],
                                  flags=[0, NON_SYNC, 0], composition=[0, 120, -60], signed=True))

    part = fragment(len(fragment(0)) + 8)
    source.write_bytes(start + part + box(b"mdat", b"".join(samples)))
    expect_success(dmiv, source, destination)
    data, records = verify_spans(dmiv, destination, samples, [0, 200_000_000, 150_000_000], [100_000_000] * 3)
    assert [packet["sync"] for packet in records] == [True, False, True]
    check_seek_tables(data, [0, 1500])
    destination.unlink()
    expect_success(dmiv, source, destination, "--media-clock")
    verify_spans(dmiv, destination, samples, [100_000_000, 300_000_000, 250_000_000], [100_000_000] * 3)
    destination.unlink()

    # The first fragment resumes the static sample's decode clock without tfdt.
    start = box(b"mdat", samples[0]) + fragment_initialization(initial=samples[0])
    header = tfhd(moof=True, size=len(samples[1]), sample_flags=NON_SYNC)
    empty = moof(tfhd(moof=True, empty=True), sequence=1)
    part = moof(header + trun(1, offset=len(moof(header + trun(1, offset=0))) + 8), sequence=2)
    source.write_bytes(start + empty + part + box(b"mdat", samples[1]))
    expect_success(dmiv, source, destination)
    verify_spans(dmiv, destination, samples[:2], [0, 100_000_000], [100_000_000] * 2)
    destination.unlink()


def check_sparse_fragment(dmiv, source, destination):
    start = fragment_initialization()
    sample = lengths([b"\x65fragment past 4 GiB"], 4)
    fragment_at = (1 << 32) + 81
    skip = fragment_at - len(start)
    header = tfhd(moof=True, size=len(sample))
    part = moof(header + trun(1, offset=len(moof(header + trun(1, offset=0))) + 8))
    with source.open("wb") as file:
        file.write(start + struct.pack(">I4sQ", 1, b"free", skip))
        file.seek(fragment_at)
        file.write(part + box(b"mdat", sample))
    assert source.stat().st_blocks * 512 < 65536
    expect_success(dmiv, source, destination)
    verify_spans(dmiv, destination, [sample], [0], [100_000_000])
    destination.unlink()


def check_missing_durations(dmiv, source, destination):
    samples = [lengths([nal], 4) for nal in (b"\x65first", b"\x41middle", b"\x41last")]
    encoded = fragment_initialization()
    for i, (clock, sample) in enumerate(zip([0, 120, 360], samples)):
        header = tfhd(moof=True, duration=0, size=len(sample), sample_flags=0 if i == 0 else NON_SYNC)
        header += tfdt(clock)
        part = moof(header + trun(1, offset=len(moof(header + trun(1, offset=0))) + 8), sequence=i + 1)
        encoded += part + box(b"mdat", sample)
    source.write_bytes(encoded)
    expect_success(dmiv, source, destination)
    verify_spans(dmiv, destination, samples, [0, 100_000_000, 300_000_000],
                 [100_000_000, 200_000_000, 100_000_000])
    destination.unlink()


def aac_fixture(packets, durations, asc, timescale, edit=None):
    def descriptor(tag, body):
        return bytes([tag, len(body)]) + body

    codec = descriptor(4, b"\x40\x15" + bytes(11) + descriptor(5, asc))
    config = box(b"esds", u32s(0) + descriptor(3, b"\0\1\0" + codec))
    return audio_fixture(b"mp4a", config, packets, durations, timescale, edit)


def audio_fixture(kind, config, packets, durations, timescale=48000, edit=None):
    audio = bytearray(28)
    audio[7] = 1  # local data reference
    audio.extend(config)
    offsets = [8 + sum(map(len, packets[:i])) for i in range(len(packets))]
    entries = tables(packets, offsets, [box(kind, audio)])
    entries[b"stts"] = u32s(0, len(durations), *(n for length in durations for n in (1, length)))
    track = movie(entries, timescale=timescale, duration=sum(durations), handler=b"soun")[16:]
    extra = b""
    if edit:
        start, length = edit
        track = box(b"edts", box(b"elst", u32s(0, 1, length, start, 65536))) + track
        extra = box(b"mvhd", u32s(0, 0, 0, timescale, length, 0))
    return box(b"mdat", b"".join(packets)) + box(b"moov", extra + box(b"trak", track))


def check_audio_padding(dmiv, source, destination):
    def rounded_ns(ticks, scale):
        return ((ticks * 20_000 + scale) // (2 * scale)) * 100_000

    packets = (b"compressed 1", b"compressed 2")
    aac32 = bytes.fromhex("1290")  # AAC-LC, 32 kHz, two channels, 1024 PCM samples
    aac48 = bytes.fromhex("1190")
    short48 = ((2 << 35) | (15 << 31) | (48000 << 7) | (2 << 3) | 4).to_bytes(5, "big")
    cases = [
        (aac32, 32000, (1024, 640), None, [0, 12_000_000], 32_000_000),
        (short48, 48000, (960, 721), None, [0, 4_979_167], 20_000_000),
        (short48, 48000, (960, 960), None, [0, 0], 20_000_000),
        (aac32, 1000, (32, 20), None, [0, 12_000_000], 32_000_000),
        (aac32, 128000, (4096, 4095), None, [0, 0], 32_000_000),
        (aac32, 32000, (1024, 0), None, [0, 0], 32_000_000),
        (aac48, 48000, (1024, 640), (1024, 480), [-21_333_333, 11_333_333], 21_300_000),
    ]
    for asc, scale, durations, edit, padding, last_duration in cases:
        source.write_bytes(aac_fixture(packets, durations, asc, scale, edit))
        expect_success(dmiv, source, destination)
        data = destination.read_bytes()
        _, config, *records = read_json(dmiv, "packets", destination, "0")
        assert data[config["offset"]:config["offset"] + config["size"]] == asc
        assert len(records) == len(packets)
        for payload, record in zip(packets, records):
            assert data[record["offset"]:record["offset"] + record["size"]] == payload
        assert [record["discard_padding_ns"] for record in records] == padding, records
        assert records[-1]["duration"] == last_duration
        end = edit[1] if edit else sum(durations) + (durations[0] if not durations[-1] else 0)
        last_pts = max(0, durations[0] - edit[0]) if edit else durations[0]
        assert [record["pts"] for record in records] == [0, rounded_ns(last_pts, scale)]
        probe, = read_json(dmiv, "probe", destination)
        assert probe["duration_ns"] == rounded_ns(end, scale)
        destination.unlink()

    source.write_bytes(aac_fixture(packets, (1024, 640), aac32, 32000))
    expect_success(dmiv, source, destination, "--media-clock")
    _, _, *records = read_json(dmiv, "packets", destination, "0")
    assert [record["discard_padding_ns"] for record in records] == [0, 0]
    assert records[-1]["duration"] == 20_000_000
    destination.unlink()

    source.write_bytes(aac_fixture((packets[0],), (640,), aac32, 32000, (64, 500)))
    rejected = subprocess.run([dmiv, "remux-mkv", source, destination], capture_output=True, timeout=30)
    assert rejected.returncode == 1 and b"trims both sides" in rejected.stderr and not destination.exists(), rejected


def check_opus_edit(dmiv, source, destination):
    dops = box(b"dOps", bytes.fromhex("000101380000bb80000000"))
    packets = [bytes((0xf8, i + 1)) for i in range(75)]  # 20 ms TOC
    source.write_bytes(audio_fixture(b"Opus", dops, packets, [960] * len(packets), edit=(69480, 1000)))
    expect_success(dmiv, source, destination)
    data = destination.read_bytes()
    _, config, *frames = read_json(dmiv, "packets", destination, "0")
    header = data[config["offset"]:config["offset"] + config["size"]]
    assert header == b"OpusHead" + bytes.fromhex("0101681080bb0000000000")
    assert [data[f["offset"]:f["offset"] + f["size"]] for f in frames] == packets[68:74]
    assert [f["discard_padding_ns"] for f in frames] == [0, 0, 0, 0, 0, 11_666_667]
    probe, = read_json(dmiv, "probe", destination)
    assert probe["duration_ns"] == 20_800_000
    _, seg, end = field(data, 0, len(data), 0x18538067)
    _, tracks, tracks_end = field(data, seg, end, 0x1654AE6B)
    _, entry, entry_end = field(data, tracks, tracks_end, 0xAE)
    assert read_uint(data, entry, entry_end, 0x56AA) == 87_500_000
    assert read_uint(data, entry, entry_end, 0x56BB) == 80_000_000
    destination.unlink()

    return [
        (audio_fixture(b"Opus", dops, [b"\x83"], [120]), b"truncated Opus frame count"),
        (audio_fixture(b"Opus", dops, [b"\xfb\x07"], [120]), b"invalid Opus packet duration"),
        (audio_fixture(b"Opus", box(b"dOps", bytes.fromhex("000301380000bb80000000")),
                       packets[:1], [960]), b"invalid Opus family zero channel mapping"),
        (audio_fixture(b"fLaC", box(b"dfLa", bytes.fromhex("0000000000000022") + bytes(34)),
                       packets[:1], [960]), b"invalid FLAC metadata block bounds or last flag"),
    ]


def exceeds_combined_budget():
    def part(offset):
        return moof(tfhd(moof=True, size=1) + trun(1, offset=offset),
                    tfhd(VIDEO + 1, size=1) + trun(1_000_000))

    return fragment_initialization(second_track=True) + part(len(part(0)) + 8) + box(b"mdat", b"xx")



def visual_entry(kind, children=b""):
    entry = bytearray(78)
    struct.pack_into(">H", entry, 6, 1)
    struct.pack_into(">HH", entry, 24, 96, 64)
    return box(kind, entry + children)


def hevc_config(arrays):
    header = bytearray(23)
    header[0], header[13] = 1, 0xf0
    header[15:19] = bytes.fromhex("fcfdf8f8")
    header[21] = 3
    header[22] = len(arrays)
    records = b"".join(bytes((entry, 0, 1)) + lengths([nal], 2) for entry, nal in arrays)
    return header + records


def prores_frame(payload):
    return u32s(len(payload) + 8) + b"icpf" + payload


def check_video_copy(dmiv, source, destination, entry, samples, codec, private, stored=None):
    source.write_bytes(fixture(samples, descriptions=[entry]))
    expect_success(dmiv, source, destination)
    probe, = read_json(dmiv, "probe", destination)
    video, = probe["tracks"]
    assert (video["codec"], video["width"], video["height"]) == (codec, 96, 64)
    _, config, *packets = read_json(dmiv, "packets", destination, "0")
    data = destination.read_bytes()
    assert config["type"] == "codec_private"
    assert data[config["offset"]:config["offset"] + config["size"]] == private
    expected = samples if stored is None else stored
    assert len(packets) == len(expected)
    for i, (packet, payload) in enumerate(zip(packets, expected)):
        assert packet["pts"] == i * 100_000_000 and packet["sync"]
        assert packet["size"] == len(payload)
        assert data[packet["offset"]:packet["offset"] + packet["size"]] == payload
    destination.unlink()
    return data, packets


def check_video_mappings(dmiv, source, destination, exclusive):
    sets = [(128 | kind, bytes((kind << 1, 1, 128))) for kind in (32, 33, 34)]
    complete, in_band = hevc_config(sets), hevc_config([])
    coded = lengths([b"\x26\x01\x80"], 4)
    for kind, config in ((b"hvc1", complete), (b"hev1", in_band)):
        sample = visual_entry(kind, box(b"hvcC", config))
        check_video_copy(dmiv, source, destination, sample, [coded], "V_MPEGH/ISO/HEVC", config)
    vp9 = bytes.fromhex("01000000 023ea2 091009 0000")
    entry = visual_entry(b"vp09", box(b"vpcC", vp9))
    private = bytes((1, 1, 2, 2, 1, 62, 3, 1, 10, 4, 1, 1))
    data, _ = check_video_copy(dmiv, source, destination, entry, [b"vp9 data"], "V_VP9", private)
    _, segment, end = field(data, 0, len(data), 0x18538067)
    _, tracks, end = field(data, segment, end, 0x1654ae6b)
    _, track, end = field(data, tracks, end, 0xae)
    _, video, end = field(data, track, end, 0xe0)
    _, color, end = field(data, video, end, 0x55b0)
    assert [read_uint(data, color, end, key) for key in (0x55bb, 0x55ba, 0x55b1, 0x55b9)] == [9, 16, 9, 1]

    prores = visual_entry(b"ap4h")
    second = b"second frame data"
    n = 1048576 - 512
    for i in range(2 if exclusive else 1):
        first = b"\xef" * n
        frames = [prores_frame(first), prores_frame(second)]
        _, spans = check_video_copy(dmiv, source, destination, prores, frames, "V_PRORES", b"ap4h", [first, second])
        if exclusive and i == 0:
            # Make the next wrapper start with zero byte headroom in the native I/O batch.
            n += 1048576 - spans[1]["offset"]
        if exclusive and i == 1:
            assert spans[1]["offset"] == 1048576
    if exclusive:
        corrupt = frames[1][:4] + b"junk" + second
        source.write_bytes(fixture([frames[0], corrupt], descriptions=[prores]))
        rejected = subprocess.run([dmiv, "remux-mkv", source, destination], capture_output=True, timeout=30)
        assert rejected.returncode == 1 and b"invalid MP4 ProRes frame header" in rejected.stderr
        assert not destination.exists() and not list(destination.parent.glob("*.dmiv-tmp-*"))
    return [
        (visual_entry(b"hvc1", box(b"hvcC", in_band)), coded, b"requires out-of-band"),
        (visual_entry(b"hvc1", box(b"hvcC", complete[:-1])), coded, b"configuration NAL"),
        (visual_entry(b"hvc1", box(b"hvcC", hevc_config([sets[0], *sets]))), coded, b"parameter set array"),
        (visual_entry(b"hev1", box(b"hvcC", complete + b"\0")), coded, b"bytes after HEVC"),
        (visual_entry(b"vp09", box(b"vpcC", vp9[:-1])), b"data", b"invalid vpcC"),
        (visual_entry(b"vp09", box(b"vpcC", vp9[:6] + b"\x82" + vp9[7:])), b"data", b"inconsistent VP9"),
        (prores, b"short", b"truncated MP4 ProRes frame"),
        (prores, u32s(12) + b"junk" + b"text", b"invalid MP4 ProRes frame header"),
        (prores, u32s(13) + b"icpf" + b"text", b"invalid MP4 ProRes frame header"),
    ]



def av1_obu(kind, payload, explicit=True):
    if not explicit:
        return bytes((kind << 3,)) + payload
    count = len(payload)
    length = bytearray()
    while count >= 128:
        length.append((count & 127) | 128)
        count >>= 7
    length.append(count)
    return bytes(((kind << 3) | 2,)) + length + payload


def av1_sequence(width=96, reduced=False, delay=0):
    # Profile 0, one operating point and 4:2:0. The regular header carries
    # an optional decoder model with differently permitted buffer delays.
    fields = [(0, 3), (int(reduced), 1), (int(reduced), 1)]
    if reduced:
        fields += [(0, 5)]
    elif delay:
        fields += [(1, 1), (1, 32), (12, 32), (0, 1), (1, 1),
                   (3, 5), (1, 32), (3, 5), (3, 5), (0, 1), (0, 5),
                   (0, 12), (0, 5), (1, 1), (delay, 4), (1, 4), (0, 1)]
    else:
        fields += [(0, 1), (0, 1), (0, 5), (0, 12), (0, 5)]
    fields += [(6, 4), (5, 4), (width - 1, 7), (63, 6)]
    if not reduced:
        fields += [(0, 1)]
    fields += [(0, 3)]
    if not reduced:
        fields += [(0, 5), (0, 2)]
    # No optional coding tools, 8-bit CICP defaults, limited range, and trailing bits.
    fields += [(0, 3), (0, 1), (0, 1), (0, 1), (0, 1), (0, 2), (0, 1), (0, 1), (1, 1)]
    bits = "".join(f"{value:0{width}b}" for value, width in fields)
    bits += "0" * (-len(bits) % 8)
    return av1_obu(1, int(bits, 2).to_bytes(len(bits) // 8, "big"))


def check_av1_mapping(dmiv, source, destination):
    base = bytes.fromhex("81000c00")
    header = av1_sequence(delay=1)
    repeated = av1_sequence(delay=2)
    frame = av1_obu(6, b"\x10coded")
    inter = av1_obu(6, b"\x30inter", explicit=False)
    split = repeated + av1_obu(3, b"\x10header") + av1_obu(4, b"tiles")
    intra = av1_obu(3, b"\x50header") + av1_obu(4, b"tiles")
    payloads = [header + frame, inter, split, intra]
    entry = visual_entry(b"av01", box(b"av1C", base + header))
    source.write_bytes(fixture(payloads, descriptions=[entry]))
    expect_success(dmiv, source, destination)
    probe, = read_json(dmiv, "probe", destination)
    video, = probe["tracks"]
    assert (video["codec"], video["width"], video["height"]) == ("V_AV1", 96, 64)
    _, config, *packets = read_json(dmiv, "packets", destination, "0")
    data = destination.read_bytes()
    offset = config["offset"]
    assert data[offset:offset + config["size"]] == base + header
    assert [packet["sync"] for packet in packets] == [True, False, True, False]
    assert [packet["pts"] for packet in packets] == [0, 100_000_000, 200_000_000, 300_000_000]
    for packet, payload in zip(packets, payloads, strict=True):
        start = packet["offset"]
        assert data[start:start + packet["size"]] == payload
    _, segment, segment_end = field(data, 0, len(data), 0x18538067)
    groups = [(start, stop) for kind, _, body, end in elements(data, segment, segment_end) if kind == 0x1f43b675
              for nested, _, start, stop in elements(data, body, end) if nested == 0xa0]
    assert len(groups) == 2
    key, dependent = groups
    assert [item[0] for item in elements(data, *key)] == [0x9b, 0xa1]
    assert read_uint(data, *dependent, 0xfb) == 0
    destination.unlink()

    still = av1_sequence(reduced=True)
    missing = visual_entry(b"av01", box(b"av1C"))
    check_video_copy(dmiv, source, destination, missing, [still + frame], "V_AV1", base)
    wrong = visual_entry(b"av01", box(b"av1C", base[:2] + b"\x4c\0" + header))
    return [
        (fixture([frame], descriptions=[missing]), b"requires a sequence header"),
        (fixture([header + frame], descriptions=[wrong]), b"av1C does not agree"),
        (fixture([av1_sequence(width=95) + frame], descriptions=[missing]), b"coded dimensions do not agree"),
        (fixture([header + frame, av1_sequence(width=95, delay=1) + frame], descriptions=[entry]),
         b"AV1 sequence changes"),
        (fixture([header + frame, b"\x32\x80"], descriptions=[entry]), b"truncated AV1 OBU size"),
        (fixture([header + frame, b"\x32\x04\xff"], descriptions=[entry]), b"AV1 OBU exceeds"),
        (fixture([header + frame], descriptions=[visual_entry(b"av01", box(b"av1C", base + header + header))]),
         b"AV1 sequence header must be first"),
        (fixture([header + frame], descriptions=[visual_entry(b"av01", box(b"av1C", base + b"\x28\x80"))]),
         b"av1C OBUs require explicit sizes"),
    ]


def check(dmiv, sparse, exclusive):
    with TemporaryDirectory(prefix="DMIV remux ") as folder:
        root = Path(folder)
        source, destination = root / "nguồn.mp4", root / "đích.mkv"
        units = [b"\x65one", b"\x41" + b"X" * (1048576 + 19), b"\x41three", b"\x65four"]
        samples = [lengths([nal], 4) for nal in units]
        encoded = fixture(samples, overrides={
            b"stts": u32s(0, 3, 1, 120, 1, 240, 2, 120),
            b"ctts": u32s(1 << 24, 4, 1, (-12) & 0xFFFFFFFF, 1, 240, 1, (-120) & 0xFFFFFFFF, 1, 0),
            b"stss": u32s(0, 2, 1, 4),
        })
        source.write_bytes(encoded)
        expect_success(dmiv, source, destination)
        data, packets = verify_spans(dmiv, destination, samples, [0, 310_000_000, 210_000_000, 410_000_000],
                                     [100_000_000, 200_000_000, 100_000_000, 100_000_000])
        assert [packet["sync"] for packet in packets] == [True, False, False, True]
        check_seek_tables(data, [0, 4100])
        existing = subprocess.run([dmiv, "remux-mkv", source, destination], capture_output=True, timeout=30)
        assert existing.returncode == 1 and b"already exists" in existing.stderr
        assert source.read_bytes() == encoded and destination.read_bytes() == data
        destination.unlink()
        if exclusive:
            workers = [subprocess.Popen([dmiv, "remux-mkv", source, destination], stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE) for _ in range(4)]
            for worker in workers:
                stdout, _ = worker.communicate(timeout=30)
                assert not stdout
            assert sorted(worker.returncode for worker in workers) == [0, 1, 1, 1]
            assert destination.read_bytes() == data and not list(root.glob("*.dmiv-tmp-*"))
            destination.unlink()

        check_fragmented(dmiv, source, destination)
        check_missing_durations(dmiv, source, destination)
        check_audio_padding(dmiv, source, destination)
        audio_errors = check_opus_edit(dmiv, source, destination)
        video_errors = check_video_mappings(dmiv, source, destination, exclusive)
        av1_errors = check_av1_mapping(dmiv, source, destination)
        invalid = [
            (fixture(samples[:1], descriptions=[visual_entry(b"mp4v")]), b"unsupported MP4 video sample entry"),
            (fixture(samples[:1], descriptions=[sample_entry(), sample_entry()]), b"one sample description"),
            (fixture(samples[:1], descriptions=[sample_entry(aspect=(0, 1))]), b"aspect ratio"),
            (fragment_initialization(), b"nonempty tracks"),
            (fragment_initialization() + moof(tfhd() + box(b"senc")), b"encrypted MP4 track fragment"),
            (fragment_initialization() + moof(tfhd() + trun(1)), b"does not point into local mdat"),
            (exceeds_combined_budget(), b"MP4 packet budget exceeded"),
            (fixture(samples[:1], external=True), b"data reference"),
            (fixture([b""]), b"nonempty, timed"),
            (fixture(samples[:1])[:-2], b"invalid ISO BMFF box size"),
        ]
        invalid.extend((fixture([sample], descriptions=[entry]), diagnostic)
                       for entry, sample, diagnostic in video_errors)
        invalid.extend(av1_errors)
        invalid.extend(audio_errors)
        for bad, expected in invalid:
            source.write_bytes(bad)
            check = subprocess.run([dmiv, "remux-mkv", source, destination], capture_output=True, timeout=30)
            assert check.returncode == 1 and not check.stdout and expected in check.stderr, (check, expected)
            assert not destination.exists() and not list(root.glob("*.dmiv-tmp-*"))
        if sparse:
            check_sparse(dmiv, source, destination)
            check_sparse_fragment(dmiv, source, destination)
    print("PASS Matroska remux packet bytes, signed/VFR clocks, fragments, cue offsets, limits and destination checks")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dmiv", type=Path)
    parser.add_argument("--sparse", action="store_true")
    parser.add_argument("--exclusive", action="store_true")
    args = parser.parse_args()
    check(args.dmiv.resolve(), args.sparse, args.exclusive)
