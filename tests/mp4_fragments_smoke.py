# SPDX-License-Identifier: MIT OR Apache-2.0
"""Check local fragmented MP4 indexes against independent binary fixtures."""

import argparse
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

from mp4_avc_smoke import PPS, SPS, START, avc_entry, lengths
from mp4_packets_smoke import box, command, movie, rows, u32s


VIDEO = 10
AUDIO = 90
NON_SYNC = 0x10000


def trak(track_id, *, audio=False, initial=None):
    entries = [box(b"mp4a", b"\0" * 7 + b"\1")] if audio else [avc_entry(4), avc_entry(2)]
    table = {
        b"stsd": u32s(0, len(entries)) + b"".join(entries),
        b"stco": u32s(0, 0), b"stts": u32s(0, 0), b"stsc": u32s(0, 0), b"stsz": u32s(0, 0, 0),
    }
    if initial is not None:
        offset, length = initial
        table.update({
            b"stco": u32s(0, 1, offset), b"stts": u32s(0, 1, 1, 45),
            b"stsc": u32s(0, 1, 1, 1, 1), b"stsz": u32s(0, length, 1),
        })
    body = movie(table)[16:]
    if audio:
        body = body.replace(b"vide", b"soun", 1)
    tkhd = box(b"tkhd", u32s(1 << 24, 0, 0, 0, 0, track_id, 0) + bytes(72))
    return box(b"trak", tkhd + body)


def trex(track_id, desc=1, duration=40, size=6, flags=NON_SYNC):
    return box(b"trex", u32s(0, track_id, desc, duration, size, flags))


def initialization(*, audio=False, initial=None, extra_defaults=b"", mvex=True, audio_id=AUDIO):
    tracks = trak(VIDEO, initial=initial)
    defaults = trex(VIDEO)
    if audio:
        tracks += trak(audio_id, audio=True)
        defaults += trex(audio_id, duration=23, size=3, flags=0)
    return box(b"moov", tracks + (box(b"mvex", defaults + extra_defaults) if mvex else b""))


def tfhd(track_id=VIDEO, *, base=None, moof=False, desc=None, duration=None, size=None, sample_flags=None, empty=False):
    flags = (0x020000 if moof else 0) | (0x010000 if empty else 0)
    body = b""
    if base is not None:
        flags |= 1
        body += struct.pack(">Q", base)
    for flag, value in [(2, desc), (8, duration), (16, size), (32, sample_flags)]:
        if value is not None:
            flags |= flag
            body += u32s(value)
    return box(b"tfhd", u32s(flags, track_id) + body)


def tfdt(time):
    return box(b"tfdt", u32s(1 << 24) + struct.pack(">Q", time))


def trun(count, *, offset=None, first=None, duration=None, size=None, flags=None, composition=None, signed=False):
    mask = 1 << 24 if signed else 0
    optional = b""
    if offset is not None:
        mask |= 1
        optional += u32s(offset & 0xFFFFFFFF)
    if first is not None:
        mask |= 4
        optional += u32s(first)
    columns = []
    for label, values in [(256, duration), (512, size), (1024, flags), (2048, composition)]:
        if values is not None:
            assert len(values) == count
            mask |= label
            columns.append(values)
    fields = [value & 0xFFFFFFFF for row in zip(*columns) for value in row]
    return box(b"trun", u32s(mask, count) + optional + u32s(*fields))


def moof(*tracks, sequence=1, header=True):
    data = box(b"mfhd", u32s(0, sequence)) if header else b""
    return box(b"moof", data + b"".join(box(b"traf", payload) for payload in tracks))


def fragmented_file():
    init = initialization(audio=True)
    clock = 2**53 + 8
    front = lengths([b"\x65abc"], 2)
    back = lengths([b"\x41def"], 2)
    final = lengths([b"\x65last"], 4)

    def first_fragment(data_offset):
        video = tfhd(moof=True, desc=2) + tfdt(clock) + trun(1, offset=data_offset, first=0)
        video += trun(1, duration=[10], flags=[0x01000000], composition=[-30], signed=True)
        audio = tfhd(AUDIO) + trun(2)
        return moof(video, audio)

    part = first_fragment(0)
    start = len(init) + len(part) + 8
    result = init + first_fragment(len(part) + 8) + box(b"mdat", front + back + b"one" + b"two")

    def second_fragment(base):
        track = tfhd(base=base, size=len(final), duration=30, sample_flags=0)
        return moof(track + trun(1, offset=-5, composition=[21]), sequence=2)

    tail = len(result) + len(second_fragment(0)) + 8
    result += second_fragment(tail + 5) + box(b"mdat", final)
    return init, result, [
        (start, front, clock, clock, 40, 2, True),
        (start + len(front), back, clock + 40, clock + 10, 10, 2, False),
        (tail, final, clock + 50, clock + 71, 30, 1, True),
    ], [
        (start + len(front) + len(back), b"one", 0, 0, 23, 1, True),
        (start + len(front) + len(back) + 3, b"two", 23, 23, 23, 1, True),
    ]


def packets(dmiv, source, track, expected):
    records = rows(command(dmiv, source, str(track)))
    index = [record for record in records if record["type"] == "packet"]
    assert records[0]["packet_count"] == len(index) == len(expected)
    with source.open("rb") as file:
        for i, (packet, (at, data, dts, pts, duration, desc, key)) in enumerate(zip(index, expected)):
            assert packet == {
                "type": "packet", "index": i, "offset": at, "size": len(data), "dts": dts, "pts": pts,
                "duration": duration, "description": desc, "sync": key,
            }
            file.seek(at)
            assert file.read(len(data)) == data


def check_hybrid(dmiv, source):
    sample = lengths([b"\x65static"], 4)
    again = lengths([b"\x41fragment"], 4)
    first = len(initialization(initial=(0, len(sample)))) + 8
    start = initialization(initial=(first, len(sample))) + box(b"mdat", sample)
    plain = tfhd(moof=True, size=len(again))
    empty = moof(tfhd(moof=True, empty=True), sequence=1)
    fragment = moof(plain + trun(1, offset=0), sequence=2)
    at = len(start) + len(empty) + len(fragment) + 8
    part = moof(plain + trun(1, offset=len(fragment) + 8), sequence=2)
    source.write_bytes(start + empty + part + box(b"mdat", again))
    packets(dmiv, source, 0, [(first, sample, 0, 0, 45, 1, True), (at, again, 45, 45, 40, 1, False)])


def check_unsorted_track_ids(dmiv, source):
    audio_id = 1
    init = initialization(audio=True, audio_id=audio_id)
    picture = lengths([b"\x65abc"], 2)
    sound = b"aac"

    def fragment(offset):
        video = tfhd(moof=True, desc=2) + trun(1, offset=offset, first=0)
        return moof(video, tfhd(audio_id) + trun(1))

    part = fragment(len(fragment(0)) + 8)
    start = len(init) + len(part) + 8
    source.write_bytes(init + part + box(b"mdat", picture + sound))
    packets(dmiv, source, 0, [(start, picture, 0, 0, 40, 2, True)])
    packets(dmiv, source, 1, [(start + len(picture), sound, 0, 0, 23, 1, True)])


def check_errors(dmiv, source):
    init = initialization()
    sample = lengths([b"\x65xyz"], 2)

    def with_offset(prefix, post=b"", **fields):
        bogus = moof(prefix + trun(1, offset=0, **fields) + post)
        return moof(prefix + trun(1, offset=len(bogus) + 8, **fields) + post)

    malformed = [
        (initialization(mvex=False), moof(tfhd()), b"no mvex"),
        (initialization(extra_defaults=trex(VIDEO)), moof(tfhd()), b"duplicate"),
        (initialization(audio=True, audio_id=VIDEO), moof(tfhd()), b"duplicate MP4 track ID"),
        (init, moof(tfhd(), header=False), b"required MP4 box"),
        (init, moof(), b"no track fragments"),
        (init, moof(tfhd(AUDIO)), b"track without defaults"),
        (init, moof(tfhd(base=0, moof=True)), b"header flags"),
        (init, moof(tfhd() + tfdt(0) * 2), b"duplicate"),
        (init, moof(tfhd() + box(b"tfdt", u32s(1, 0))), b"invalid MP4 fragment decode-time"),
        (init, moof(tfhd(empty=True) + trun(1)), b"empty MP4 track fragment"),
        (init, moof(tfhd(desc=3) + trun(0)), b"description is out of range"),
        (init, moof(tfhd() + trun(1, first=0, flags=[0])), b"run flags"),
        (init, moof(tfhd() + box(b"trun", u32s(256, 5, 10))), b"run count"),
        (init, moof(tfhd(base=0) + trun(1, offset=-1)), b"offset exceeds"),
        (init, moof(tfhd(moof=True) + trun(1, offset=0)), b"offset does not point"),
        (init, with_offset(tfhd(moof=True, size=7)), b"outside its local mdat"),
        (init, with_offset(tfhd(moof=True) + tfdt(2**63 - 2)), b"timestamp exceeds"),
        (init, with_offset(tfhd(moof=True), box(b"senc")), b"encrypted MP4 track fragment"),
    ]
    large = moof(tfhd(moof=True, size=0) + trun(1_000_001, offset=0))
    large = moof(tfhd(moof=True, size=0) + trun(1_000_001, offset=len(large) + 8))
    malformed.append((init, large, b"packet budget"))
    for first, second, expected in malformed:
        source.write_bytes(first + second + box(b"mdat", sample))
        result = command(dmiv, source)
        assert result.returncode == 1 and not result.stdout and expected in result.stderr, (expected, result)


def check_sparse(dmiv, source, destination):
    start = initialization()
    hole = (1 << 32) + 123
    sample = lengths([b"\x65after 4 GiB"], 4)
    header = tfhd(moof=True, size=len(sample))
    part = moof(header + trun(1, offset=0, first=0))
    data_offset = len(part) + 8
    part = moof(header + trun(1, offset=data_offset, first=0))
    with source.open("wb") as file:
        file.write(start + struct.pack(">I4sQ", 1, b"free", hole))
        file.seek(len(start) + hole)
        file.write(part + box(b"mdat", sample))
    assert source.stat().st_blocks * 512 < 65536
    packets(dmiv, source, 0, [(len(start) + hole + data_offset, sample, 0, 0, 40, 1, True)])
    subprocess.run([dmiv, "avc-extract", source, "0", destination], check=True, capture_output=True, timeout=30)
    assert destination.read_bytes() == START + SPS + START + PPS + START + sample[4:]


def check(dmiv, sparse):
    with TemporaryDirectory(prefix="DMIV fMP4 ") as directory:
        root = Path(directory)
        source, output = root / "phân đoạn.mp4", root / "video.h264"
        init, encoded, video, audio = fragmented_file()
        source.write_bytes(init)
        packets(dmiv, source, 0, [])
        source.write_bytes(encoded)
        packets(dmiv, source, 0, video)
        packets(dmiv, source, 1, audio)
        subprocess.run([dmiv, "avc-extract", source, "0", output], check=True, capture_output=True, timeout=30)
        config = START + SPS + START + PPS
        assert output.read_bytes() == config + START + b"\x65abc" + START + b"\x41def" + config + START + b"\x65last"
        output.unlink()
        check_hybrid(dmiv, source)
        check_unsorted_track_ids(dmiv, source)
        check_errors(dmiv, source)
        if sparse:
            check_sparse(dmiv, source, output)
    print("PASS fragmented MP4 ranges, hybrid clocks, defaults, Annex B, malformed inputs and packet budget")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dmiv", type=Path)
    parser.add_argument("--sparse", action="store_true")
    args = parser.parse_args()
    check(args.dmiv.resolve(), args.sparse)
