# Command line reference

```text
dmiv probe FILE
dmiv faststart INPUT OUTPUT
dmiv image-decode INPUT OUTPUT
dmiv packets FILE TRACK
dmiv avc-extract FILE TRACK OUTPUT
dmiv avc-decode INPUT TRACK OUTPUT FPS_NUM FPS_DEN
dmiv h264-decode INPUT OUTPUT FPS_NUM FPS_DEN
dmiv ima-decode INPUT.wav OUTPUT.wav
dmiv ms-adpcm-decode INPUT.wav OUTPUT.wav
dmiv ms-adpcm-encode INPUT.wav OUTPUT.wav [--block-size BYTES]
```

Run `dmiv --help` (or `-h`, or no arguments) to print this usage.

| Command | What it does | Details |
| --- | --- | --- |
| `probe` | Inspect a JPEG, PNG, WAVE or ISO BMFF file and write JSON to stdout | [Probing media](probe.md) |
| `faststart` | Move an unfragmented MP4 movie box before its media data | [MP4 and MOV](mp4.md#fast-start) |
| `image-decode` | Decode baseline JPEG or the default PNG raster to PGM, PPM or PAM | [Still images](images.md) |
| `ms-adpcm-decode` | Decode Microsoft ADPCM WAVE to PCM16 WAVE | [Microsoft ADPCM](audio.md#microsoft-adpcm-in-wave) |
| `ms-adpcm-encode` | Encode mono or stereo PCM16 WAVE with an optional block size | [Microsoft ADPCM](audio.md#microsoft-adpcm-in-wave) |
| `ima-decode` | Decode IMA ADPCM WAVE to signed 16-bit PCM WAVE | [IMA ADPCM audio](audio.md#ima-adpcm-wave) |
| `alac-decode` | Decode a selected MP4, M4A or MOV ALAC track to PCM WAVE | [ALAC audio](audio.md#alac-in-mp4-and-mov) |
| `aiff-decode` | Convert AIFF and supported AIFF-C audio to PCM WAVE | [AIFF audio](audio.md#aiff-and-aiff-c) |
| `packets` | List a track's compressed samples as newline-delimited JSON | [MP4 and MOV](mp4.md#packet-index) |
| `avc-extract` | Extract an AVC track as an Annex B elementary stream | [MP4 and MOV](mp4.md#avc-annex-b-extraction) |
| `avc-decode` | Decode an AVC track to progressive YUV4MPEG2 | [MP4 and MOV](mp4.md#avc-video-decode) |
| `h264-decode` | Decode Annex B H.264 to progressive YUV4MPEG2 | [H.264 decode](../../README.md#h264-decoding) |

`TRACK` is the zero-based position of the track in the movie. Video decoding takes a positive frame-rate numerator and denominator.

## Output and exit codes

The probe result and packet records are written to stdout. Diagnostics go to stderr. The CLI returns 0 for success, 1 for rejected media or a missing path, and 2 for an invalid command or arguments. A lower-level I/O failure may exit with the DaoMai runtime status.

Commands that write a file (`faststart`, `image-decode`, `avc-extract`, `avc-decode`, `h264-decode`) require a new output path and fail with "already exists" if it exists.

## Entry points

| Entry point | Targets | I/O |
| --- | --- | --- |
| `cli/main.tg` | Portable: any DaoMai target, including Android and macOS | Whole-file I/O |
| `cli/windows.tg` | Windows x64 | Seekable handles, bounded buffers, exclusive publication |
| `cli/linux.tg` | Linux x64 | Same as Windows; publication needs a filesystem with hard links |

See [Building, testing and packaging](developers/build.md).
