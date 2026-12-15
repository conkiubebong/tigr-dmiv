# Audio processing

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
