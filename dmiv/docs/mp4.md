# MP4 and MOV

All commands here work on local, unfragmented MP4 and MOV files.

## Fast-start

```sh
dmiv faststart sample.mp4 web.mp4
```

`mp4_faststart(data)` returns a new octet list and leaves its input unchanged. It moves `moov` before the first `mdat`, repairs 32-bit and 64-bit chunk offsets to local media, and keeps sample data unchanged. A supported file already in that order is copied byte-for-byte. The CLI requires a new output path.

Unsupported layouts raise `ValueError`: fragmented, encrypted, external-reference and unsupported metadata layouts, and relocation that would promote a 32-bit offset table to 64 bits.

The Windows x64 and Linux x64 builds read the movie metadata and copy media through one 1 MiB I/O buffer, write a temporary sibling and publish without replacing an existing target (Linux needs hard-link support; the source must stay stable). The portable `cli/main.tg` uses whole-file I/O and can leave a partial output after a write error.

## Packet index

```sh
dmiv packets movie.mp4 0
```

Stdout is newline-delimited JSON: a `track` record (`index`, `kind`, `timescale`, `packet_count`), `description` records (`index` starting at 1, `format` as a big-endian FourCC integer, `offset`, `size`), then `packet` records in decode order (`index`, `offset`, `size`, `dts`, `pts`, `duration`, `description`, `sync`). Clocks use native track ticks before edits.

The parser handles `stco` or `co64`, fixed or variable `stsz` and compact `stz2`, checks chunk and timing runs, signed composition offsets and sample spans inside `mdat`. Edit lists are outside this interface. Fragmented layouts, external references and encrypted sample entries are rejected. The CLI caps the index at one million packets. Library: `mp4_track_packets(data, track_index=0, max_packets=1000000)`.

## AVC Annex B extraction

```sh
dmiv avc-extract movie.mp4 0 video.h264
```

Writes Annex B from `avc1` and `avc3` tracks. It converts 1-, 2- and 4-byte NAL lengths and emits configuration parameter sets at the start and when the sample description changes. The output is still compressed AVC. Library: `mp4_avc_annexb(data, track_index=0)`.

The x64 Windows and Linux builds reuse one 1 MiB I/O buffer for extraction and cap `moov` at 64 MiB; the portable build loads the whole input and output in memory.

## AVC frame decode

```sh
dmiv avc-frame movie.mp4 0 12 frame.i420
```

Decodes the zero-based sample `SAMPLE` (decode order) of the track into cropped 8-bit I420 and writes the planes to the output. Stdout is one JSON line with `format`, `width`, `height`, `track`, `sample`, `timescale`, `dts`, `pts` and `duration`. Decoding covers supported progressive 8-bit 4:2:0 CAVLC I/P sequences, including explicit luma and chroma weights in P slices. Malformed or unsupported streams and invalid indices fail. The decoder lives under `dmiv/_vendor/h264/`. The library entry point is `mp4_avc_frame(data, sample_index, track_index=0)`.

References: [QuickTime sample tables](https://developer.apple.com/documentation/quicktime-file-format/sample_atoms), [ISO AVC carriage](https://www.iso.org/standard/89118.html). See also the [capability matrix](capabilities.md).
