# Ogg Opus

Inspect an Opus recording and move its compressed audio to Matroska.

```sh
dmiv probe recording.opus
dmiv remux-ogg-opus recording.opus recording.mka
```

The probe reports container `ogg`, codec `opus`, the channel count and the
number of audible samples on the 48 kHz clock. Stream copy preserves the
original Opus identification packet, gain and compressed audio, and represents
pre-skip and final trimming with Matroska timing elements. Text comments with
a nonempty name become Matroska tags. Entire packets past the end of playback
are omitted.

## Library use

```python
import fs
from dmiv import OggOpusInfo, ogg_opus_to_matroska, probe_ogg_opus

source: list[int] = fs.read_bytes("recording.opus")
info: OggOpusInfo = probe_ogg_opus(source)
print(info.format.channels, info.clock.sample_count)
matroska: list[int] = ogg_opus_to_matroska(source)
fs.write_bytes("recording.mka", matroska)
```

- `OggOpusInfo` exposes the stream serial number, vendor, text comments and
  two groups of metadata.
- `OggOpusFormat` exposes channels, original input sample rate, pre-skip,
  signed Q8 output gain in decibels, mapping family, coded stream count and
  original `OpusHead` octets.
- `OggOpusClock` exposes packet count, initial and final granule positions,
  coded sample count and audible sample count.
- `ogg_opus_to_matroska(data, max_output=134217728)` borrows the input and
  returns owned output octets. The budget is measured in encoded output bytes.

The parser accepts one complete Ogg Opus logical stream with mapping family
0, 1 or 255. It validates page CRCs, packet continuations, TOC framing and
granule positions. Chained or multiplexed Ogg and other Ogg codecs are outside
this path. A malformed stream, a packet larger than 16 MiB or an exceeded
output budget raises `ValueError`. Stream copy also requires audible samples
and allows up to 1,048,576 packet entries and 1,048,576 payload spans.
Windows and Linux x64 use paged input and output with an in-memory packet
index. The portable CLI and library use whole-file buffers.

Format references are [Ogg v0](https://www.rfc-editor.org/rfc/rfc3533.html),
[Opus framing](https://www.rfc-editor.org/rfc/rfc6716.html) and
[Ogg Opus](https://www.rfc-editor.org/rfc/rfc7845.html).
