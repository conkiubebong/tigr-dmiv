# Audio processing

## AIFF and AIFF-C

`dmiv probe INPUT.aiff` reports the audio codec, channel count, sample depth
and duration in sample frames. `dmiv aiff-decode INPUT.aiff OUTPUT.wav`
converts mono or multichannel integer PCM to interleaved RIFF or RF64 WAVE.
It accepts 1–32 significant bits in AIFF and the integer AIFF-C FourCCs
`NONE`, `twos`, `sowt`, `in24`, `in32` and `raw `. The A-law and μ-law
variants produce signed 16-bit samples. Sampling rates must be positive
integers that fit the WAVE byte rate field.

WAVE preserves the source channel order and the number of significant bits.
The extensible header leaves speaker positions unspecified. The reader
honors the sound data offset and declared frame count, including padding
beyond the last frame.

The Windows and Linux x64 CLI streams through a 64 KiB payload buffer and
publishes the result only after successful conversion. The portable CLI
uses `aiff_to_wave` with a 64 MiB default output limit. AIFF-C floating-point
and other compressed codecs, markers and metadata transfer, and AIFF output
remain outside this implementation. [AIFF specification](https://mmsp.ece.mcgill.ca/Documents/AudioFormats/AIFF/Docs/AIFF-1.3.pdf) · [Apple Sound Manager](https://developer.apple.com/library/archive/documentation/mac/pdf/Sound/Sound_Manager.pdf)

## IMA ADPCM WAVE

```sh
dmiv ima-decode input.wav decoded.wav
dmiv probe input.wav
```

The decoder accepts little-endian RIFF and RF64 WAVE with IMA/DVI ADPCM
format tag 17, including the WAVE extensible subtype. It supports 2, 3, 4
and 5 bits per code, one through eight channels and an explicit samples-per-
block field. Each channel starts with a signed PCM16 sample and an IMA step
index. The following four-byte stripes alternate by channel. A short last
block must contain complete channel groups. The step index must be in
0 through 88.

Output keeps the sample rate and channel order and uses interleaved
signed PCM16 little-endian samples. An extensible input keeps its speaker
mask. A nonzero `fact` or RF64 `ds64` sample count may shorten the
last block to remove encoder padding. When both are present they must
agree. An absent count or zero count uses the block-derived length.
The RIFF or RF64 output container is selected by decoded size.

On Windows and Linux x64 the CLI reads blocks into a fixed-size arena and
publishes the decoded file only after successful validation and decoding.
The destination must be a new path. The portable CLI buffers complete files
and limits the decoded file to 64 MiB.

To decode in an application, call `dmiv.ima_adpcm_to_wave(data, max_output)`
with the complete byte list and a byte budget. It returns a new list with
the decoded WAVE header and PCM. `dmiv.probe_bytes(data)` reports
`adpcm_ima_wav`, coded bit width, channel count, sample rate and the sample
count per channel as duration ticks.
