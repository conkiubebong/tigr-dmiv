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

## ALAC in MP4 and MOV

```sh
dmiv alac-decode input.m4a 0 decoded.wav
```

The command decodes the selected zero-based ALAC track in a local MP4, M4A
or MOV. It supports conventional and fragmented MP4, 16-, 20-, 24- and 32-bit
integer PCM, compressed and verbatim packets, and the standard ALAC speaker
orders for one through eight channels. WAVE uses its standard speaker order
and preserves the number of significant bits in the extensible header.

The decoder consumes media packets before movie edits. The selected track
must use one ALAC sample description with a frame length of at most 65,536
samples and packets of at most 4 MiB. The compressed residual width is at
most 32 bits. Output is RIFF WAVE with a size limit of 4 GiB. ALAC encoding,
custom speaker assignments, CAF and Matroska input, and RF64 output remain
outside the supported path.

The Windows and Linux x64 CLI reuse an input page and PCM frame buffers.
They publish the destination only after a complete decode and require a
new output path. macOS and Android use the buffered CLI and share the
64 MiB output budget of `dmiv.mp4_alac_to_wave`.
[Apple ALAC configuration](https://github.com/macosforge/alac/blob/master/ALACMagicCookieDescription.txt)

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

## Microsoft ADPCM in WAVE

```sh
dmiv ms-adpcm-encode recording.wav compressed.wav --block-size 1024
dmiv ms-adpcm-decode compressed.wav restored.wav
dmiv probe compressed.wav
```

`ms-adpcm-encode` accepts signed 16-bit mono or stereo PCM. The default block
size is 1,024 bytes for all channels, with an inclusive range of 32 to 8,192.
It chooses the predictor and the initial step independently for each channel.
The final block repeats its last sample if padding is needed. WAVE records
the actual frame count so the decoder can remove that padding. The encoding
is lossy.

`ms-adpcm-decode` accepts RIFF and RF64 WAVE with format tag 2 or the
corresponding extensible subtype. It reads the coefficient table, uses the
speaker mask when provided, and emits interleaved PCM16 little-endian.
It supports mono and stereo blocks and planar blocks with three through
six channels. For planar blocks it accepts either a per-channel or a total
block alignment, resolved against the declared samples per block. The
decoder accepts a short final block with complete channel data and honors
a nonzero `fact` or `ds64` sample count inside the final block.

On Windows and Linux x64 these commands reuse a fixed buffer and publish a
new destination after successful conversion. On macOS and Android they
use the buffered API and its default 64 MiB output budget. The library
returns a new WAVE byte list. Its output budget includes headers and
padding. `probe` reports `adpcm_ms` with the coded bit depth of 4 and
the duration in sample frames. AVI input and other ADPCM codec tags require
their own handling.

[Microsoft WAVE format description](https://samples.ffmpeg.org/A-codecs/sf/wavecomp.htm)
