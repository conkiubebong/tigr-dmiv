# Tigr DMIV

DaoMai Image & Video is an independently developed multimedia toolkit written in Tigr. The CLI and library share ALAC, AIFF and AIFF-C audio import, IMA ADPCM, Microsoft ADPCM and G.711 WAVE conversion, PNG, JPEG, GIF, TIFF and BMP decoding, JPEG, PNG, GIF and BMP encoding, media inspection, Ogg Opus probing and Matroska stream copy, MP4 and Matroska/WebM packet indexing, MP4 AVC extraction, and MP4-to-Matroska stream copy from regular and fragmented files.

## Install the module

On Windows x64 and Linux x64, install the package in a project with DaoMai.

```sh
daomai install tigr_dmiv
```

This program reads the media clock from a two-sample PCM WAVE file.

```python
from dmiv import MediaInfo, probe_bytes

wave: list[int] = [
    82, 73, 70, 70, 40, 0, 0, 0, 87, 65, 86, 69,
    102, 109, 116, 32, 16, 0, 0, 0, 1, 0, 1, 0, 64, 31, 0, 0,
    128, 62, 0, 0, 2, 0, 16, 0, 100, 97, 116, 97, 4, 0, 0, 0, 0, 0, 1, 0
]
info: MediaInfo = probe_bytes(wave)
print(info.container, info.tracks[0].timescale, info.tracks[0].duration_ticks)
```

The output is `wave 8000 2`. With a portable DaoMai toolchain, add
`--path /path/to/tigr` when building and point it to the directory that
contains DaoMai and its `rt/` companion. For macOS or Android, extract the
source ZIP into the consumer's `modules/` directory before building.

## Run the portable CLI

Download the archive for your operating system and CPU from
[GitHub Releases](https://github.com/conkiubebong/tigr_dmiv/releases).
Check the archive against `SHA256SUMS`, extract it and run `./dmiv --help`
from a terminal. Use `.\dmiv.exe --help` from PowerShell. See the
[portable guide](packaging/PORTABLE.md) for examples.

## Build and use

The native build workflow verifies the released DaoMai v0.2.23 seed and
self-hosts the pinned DaoMai revision with its matching runtime sources.
Build from the checkout with the following commands.

```sh
daomai run --path . cli/main.tg -- probe sample.mp4
mkdir -p out
daomai build --release --strict --path . cli/linux.tg -o out/dmiv
./out/dmiv faststart sample.mp4 web.mp4
./out/dmiv probe photo.jpg
./out/dmiv image-decode photo.jpg photo.ppm
./out/dmiv image-encode photo.ppm 90 420 output.jpg
./out/dmiv image-decode transparent.png transparent.pam
./out/dmiv gif-frame animation.gif 2 frame.pam
./out/dmiv gif-encode 10 0 animation.gif first.ppm second.pam
./out/dmiv tiff-page document.tif 1 page.pgm
./out/dmiv bmp-encode photo.ppm photo.bmp
./out/dmiv packets movie.mp4 0
./out/dmiv packets video.webm 0
./out/dmiv remux-mkv movie.mp4 movie.mkv
./out/dmiv mux-mkv clip.y4m audio.wav joined.mkv
./out/dmiv avc-extract movie.mp4 0 video.h264
./out/dmiv ts-tracks broadcast.ts
./out/dmiv ts-pes broadcast.ts 512
./out/dmiv ts-extract broadcast.ts 512 video.h264
./out/dmiv remux-ts movie.mp4 broadcast.ts
./out/dmiv remux-mp4 broadcast.ts restored.mp4
./out/dmiv hls-vod movie.mp4 movie.m3u8 --segment-ms 2000
./out/dmiv avc-decode movie.mp4 0 video.y4m 30000 1001
./out/dmiv flac-decode recording.flac recording.wav
./out/dmiv flac-encode recording.wav archive.flac
./out/dmiv aiff-decode master.aiff master.wav
./out/dmiv alac-decode master.m4a 0 master.wav
./out/dmiv remux-ogg-opus recording.opus recording.mka
./out/dmiv g711-encode recording.wav call.wav --law mulaw
./out/dmiv g711-decode call.wav decoded.wav
./out/dmiv wav-transition first.wav second.wav joined.wav --samples 48000
./out/dmiv wav-resample original.wav converted.wav --rate 48000
./out/dmiv y4m-edit video.y4m clip.y4m --trim 24 48 --crop 32 16 640 360 --flip-v
./out/dmiv y4m-transition first.y4m second.y4m joined.y4m --frames 24
./out/dmiv h264-encode clip.y4m clip.h264 --keyint 60
./out/dmiv h264-decode video.h264 video-30fps.y4m 30 1
daomai run --path . tests/probe.tg
python3 tests/cli_smoke.py out/dmiv
python3 tests/jpeg_smoke.py out/dmiv --exclusive
python3 tests/jpeg_encode_smoke.py out/dmiv --exclusive
python3 tests/png_smoke.py out/dmiv
python3 tests/gif_smoke.py out/dmiv --exclusive
python3 tests/gif_encode_smoke.py out/dmiv --exclusive
python3 tests/tiff_smoke.py out/dmiv --exclusive
python3 tests/bmp_smoke.py out/dmiv --exclusive
python3 tests/mp4_packets_smoke.py out/dmiv --sparse
python3 tests/mp4_fragments_smoke.py out/dmiv --sparse
python3 tests/mp4_fragments_ffprobe.py out/dmiv /path/to/ffmpeg /path/to/ffprobe
python3 tests/matroska_smoke.py out/dmiv --sparse
python3 tests/matroska_ffprobe.py out/dmiv /path/to/ffmpeg /path/to/ffprobe
python3 tests/remux_mkv_smoke.py out/dmiv --exclusive --sparse
python3 tests/remux_mkv_ffprobe.py out/dmiv /path/to/ffmpeg /path/to/ffprobe
python3 tests/raw_mkv_smoke.py out/dmiv --ffmpeg /path/to/ffmpeg --ffprobe /path/to/ffprobe --sparse
python3 tests/h264_decode_ffmpeg.py run out/dmiv /path/to/ffmpeg --exclusive
python3 tests/h264_encode_smoke.py out/dmiv --ffmpeg /path/to/ffmpeg --streaming
python3 tests/mp4_avc_smoke.py out/dmiv
python3 tests/faststart_smoke.py out/dmiv --streaming
python3 tests/faststart_ffmpeg.py out/dmiv /path/to/ffmpeg
```

For Windows x64, create `out/` and build `cli/windows.tg` with `-o out/dmiv.exe`. Run the smoke tests with that executable. The probe command writes JSON to stdout. Diagnostics go to stderr. The CLI returns 0 for success, 1 for rejected media or a missing path, and 2 for an invalid command. A lower-level I/O failure may exit with the DaoMai runtime status.

Build `cli/android_arm64.tg` with `--target android-arm64`, `cli/android_armv7.tg` with `--target android-armv7`, or `cli/macos.tg` with `--target macos-arm64` or `--target macos-x64`. Use `--release --strict --path .` and the workflow's pinned DaoMai revision or a compatible later compiler.

The [Native CLI workflow](.github/workflows/release.yml) packages all six targets from a pinned Tigr revision. It builds a Windows ZIP and tar.gz archives for Linux, both macOS targets and both Android targets. Tagged releases publish these archives alongside the source ZIP. The bundle set includes SHA-256 checksums, and each archive includes build identity and license notices. The desktop jobs run the CLI, JPEG, PNG and fast-start smoke tests using the verified, extracted executable.

## Public API

Build with the checkout on the import path or place the complete `dmiv/` directory in the consumer's `modules/` directory. Import public symbols from `dmiv`.

- `probe_bytes(data)` inspects a borrowed list of octets. Invalid or unsupported container structure raises `ValueError`.
- `probe_ogg_opus(data)` validates an Ogg Opus stream and reports its format, playback clock and comments in `OggOpusInfo`. `ogg_opus_to_matroska(data, max_output=134217728)` returns an owned Matroska byte list and preserves the compressed audio. See [Ogg Opus](dmiv/docs/ogg-opus.md).
- `probe_file(path)` loads a local file and calls the same parser. The Windows and Linux x64 CLI can probe Matroska or WebM from a seekable handle.
- `MediaInfo` contains `container`, `size_bytes` and `tracks`. For images, `tracks` is empty. JPEG contributes its width, height, component count, precision and frame marker. PNG contributes its IHDR width, height, encoded channel count and bit depth. An indexed PNG has one encoded channel and `sample_depth` represents the palette index width. A zero JPEG height means the height is deferred in the bitstream.
- `MediaTrack` contains `kind`, `timescale` and `duration_ticks`. A duration of -1 represents an unknown duration and is reported as JSON null.
- `decode_image(data, max_pixels=16777216)` decodes an 8-bit baseline or progressive Huffman JPEG into a `JpegImage`. Its `pixels` are tightly packed Gray8 or RGB8 octets in row order. A malformed image, unsupported coding mode or exceeded pixel budget raises `ValueError`.
- `decode_png_image(data, max_pixels=16777216)` decodes the default PNG raster into a `PngImage`. Its `pixels` are tightly packed Gray, Gray+Alpha, RGB or RGBA octets in row order. `bpp` is bytes per pixel. `sample_depth` is 8 or 16, with big-endian bytes for each 16-bit sample. Invalid data or a nonpositive or exceeded pixel budget raises `ValueError`.
- `probe_gif(data)` reads the GIF logical screen. `GifDecoder(data, max_pixels)` supports frame-by-frame decoding into a reusable RGBA8 buffer using `read_frame(data, buffer)` and advances without copying via `skip_frame(data)`. `decode_gif(data, max_output_pixels)` collects full canvases up to an aggregate pixel limit. [GIF source snapshot](dmiv/_vendor/gif/README.md)
- `encode_pnm_gif(data, alpha_threshold=128, max_pixels=16777216)` encodes one binary PGM, PPM or supported PAM raster with maxval 255. Use `GifEncoder` for frame-by-frame encoding from native rasters or indexed rectangles.
- `composite_image_over(background, foreground, x, y, max_pixels=16777216)` returns an RGBA raster the size of the background. Signed coordinates position the foreground, and the overlap clips at the canvas edge. Either 16-bit input selects 16-bit output. Colors are composited in their stored sample space.
- `crop_image(data, x, y, width, height, max_pixels=16777216)` copies a rectangle from the stored raster. `resize_image_area(data, width, height, max_pixels=16777216)` shrinks it with exact area averaging. Both return `ImageRaster` with tightly packed pixels and retain the input channel count and sample depth.
- `encode_pnm_png(data, stored=False, adam7=False, max_pixels=16777216)` encodes binary PGM, PPM or PAM with 8-bit or 16-bit samples. It returns PNG bytes and raises `ValueError` for invalid input.
- `probe_bmp(data)` returns `BmpInfo`, including source bit count and row order. `decode_bmp(data, max_pixels=16777216)` returns top-to-bottom RGB8 or RGBA8. `encode_pnm_bmp(data, max_pixels=16777216)` converts PGM, PPM or PAM with maxval 255 to BMP. `encode_bmp(data, width, height, channels, stride, max_pixels=16777216)` accepts a packed or padded Gray8, GrayAlpha8, RGB8 or RGBA8 byte buffer.
- `probe_tiff(data, page_index=0)` reads classic TIFF or BigTIFF page metadata. `decode_tiff(data, page_index=0, max_pixels=16777216)` returns stored-order grayscale, RGB or alpha-bearing samples with a bound on the page and tile sizes. Sixteen-bit samples are big-endian. [TIFF source snapshot](dmiv/_vendor/tiff/README.md)
- `encode_pnm_jpeg(data, quality=85, subsample_420=False, max_pixels=16777216)` accepts the octets of a single binary P5 or P6 raster with maxval 255. It returns baseline JPEG in an independently owned `bytearray`. Quality is 1 through 100, and 4:2:0 is available for P6. Invalid options, a malformed header, truncated or extra raster data, and a nonpositive or exceeded budget raise `ValueError`.
- `y4m_h264_annexb(data, keyint=60, max_output=67108864)` encodes progressive 8-bit YUV420 Y4M into an owned list of Annex B octets. It borrows the input, retains all visible sample values and raises `ValueError` for invalid input, unsupported layouts or an exceeded byte budget.
- `mp4_track_packets(data, track_index=0, max_packets=1000000)` returns an `Mp4PacketIndex` with time base, `Mp4SampleDescription` records and `Mp4Packet` records in decode order. The file offsets refer to the input octets. Each packet's `description` is a one-based index into the descriptions table. Invalid layouts and exceeded budgets raise `ValueError`.
- `mp4_avc_annexb(data, track_index=0)` returns an AVC elementary stream in a new list of octets. It preserves the NAL units in decode order. Invalid tracks and malformed NAL lengths raise `ValueError`.
- `probe_matroska(data)` returns `MatroskaInfo` and its `MatroskaTrack` entries in container order. Track metadata includes the EBML track number, codec ID, codec private byte span, coded width and height, audio sample rate rounded to Hz, channel count, codec delay and default frame duration.
- `matroska_track_packets(data, track_index, max_packets=2000000)` returns a `MatroskaPacketIndex` with byte spans and presentation metadata in storage order. Each `MatroskaPacket` has `has_pts`, `pts_ns`, `duration_ns` and `discard_padding_ns`; a missing frame duration is −1. Malformed selected blocks and exceeded budgets raise `ValueError`.
- `mpegts_tracks(data, program=0)` returns a `MpegTsProgram` with the initial program map. Use its `track_count()` and `track(index)` methods to read PID, stream type and codec label in map order.
- `mpegts_pes_packets(data, pid, max_packets=1048576)` returns a `MpegTsPesIndex` with `packet_count()` and `packet(index)`. Each `MpegTsPesPacket` records the packet's transport sync offset, elementary byte count and raw 33-bit PTS and DTS at 90 kHz. Absent timestamps are −1.
- `mpegts_extract(data, pid, max_output=67108864)` returns compressed elementary bytes for one PID. The three MPEG-TS readers accept 188-, 192- and 204-byte packets and reject malformed selected structures or exceeded budgets with `ValueError`.
- `mp4_to_mpegts(data, max_output=67108864)` remuxes local MP4/MOV bytes into a single program with 188-byte packets. It returns a new byte list and accepts conventional, fragmented and hybrid input with supported AVC, HEVC and AAC-LC tracks.
- `mpegts_to_mp4(data, program=0, max_output=67108864)` returns a new MP4 byte list with the selected program's supported video and AAC-LC samples. Program zero selects the first program. Invalid framing, clocks or output budgets raise `ValueError`.
- `mp4_to_hls_vod(data, media_name, segment_ms=6000, max_media=67108864)` returns an owned `HlsVod` with byte lists `playlist` and `media`. Supply the filename of the MPEG-TS resource through `media_name`. The API encodes it as a relative URI and raises `ValueError` for unsupported sources, invalid names or exceeded output budgets.
- `mp4_to_matroska(data, media_clock=False, max_output=134217728)` returns a new Matroska byte list from supported video, AAC-LC, Opus and FLAC tracks. It borrows the MP4/MOV input and raises `ValueError` on unsupported structures or exhausted budgets.

WAVE duration is derived for basic PCM, extensible integer PCM and IEEE float. RF64 probes report integer PCM tracks and use 64-bit data sizes and sample counts. Native FLAC probing reads sample rate, channels, bit depth and the declared sample count. ISO BMFF reports media-clock duration from track headers. Reported track duration omits edit-list effects and fragment durations. JPEG and PNG probe output contains an `image` object with the fields above. PNG probing validates the signature and IHDR without decoding pixels. See the [capability matrix](CAPABILITIES.md) for supported operations and verification.

The parser follows the public [RIFF description](https://learn.microsoft.com/en-us/windows/win32/xaudio2/resource-interchange-file-format--riff-) and [QuickTime file format documentation](https://developer.apple.com/documentation/quicktime-file-format/quicktime_movie_files). DMIV does not include or link FFmpeg code.

## Still-image export

`dmiv image-decode photo.jpg photo.ppm` writes binary PGM for grayscale and PPM for color, preserving decoded sample values. It accepts 8-bit baseline and progressive Huffman JPEG with a default pixel budget of 16,777,216. Progressive input produces a single raster after all scans. The decoder is a pinned source snapshot from [Tigr JPEG](dmiv/_vendor/README.md).

`dmiv image-decode transparent.png transparent.pam` writes PAM for PNG rasters with alpha. Opaque gray and RGB rasters produce binary PGM and PPM. Export retains decoded 8-bit and 16-bit values, expands indexed color and sub-byte grayscale, and handles Adam7 interlace. For APNG, this command exports the default PNG image. It preserves sample values without applying color profiles or transferring metadata. [Tigr Image snapshot](dmiv/_vendor/png/README.md) · [PNG specification](https://www.w3.org/TR/2025/REC-png-3-20250624/) · [Netpbm PAM](https://netpbm.sourceforge.net/doc/pam.html)

`dmiv image-decode animation.gif first.pam` exports the first displayed GIF frame. Use `dmiv gif-frame animation.gif 2 frame.pam` to extract the third displayed frame as RGBA8 PAM. The command composites earlier frames and prints JSON with `frame_index`, `delay_cs` in centiseconds and `repeat_count` as known at that frame. A repeat count of −1 means no loop extension has been read, 0 means indefinite looping and positive values count repeats after the first play. `probe` reports the logical screen dimensions and the RGBA8 output shape. [GIF source snapshot](dmiv/_vendor/gif/README.md)

`dmiv gif-encode 10 0 animation.gif first.ppm second.pam` writes a GIF with 100 ms per frame and indefinite looping. Use `-1` for a single play. Input files are binary PGM, PPM or PAM with maxval 255 and equal dimensions. PAM supports grayscale, RGB and their straight-alpha variants. Alpha below 128 becomes transparent. Multi-frame output reserves a transparent palette entry to preserve transitions between opaque and transparent canvases. The encoder preserves exact colors that fit the palette and reduces other rasters to representative RGB colors. [Netpbm PAM](https://netpbm.sourceforge.net/doc/pam.html)

`dmiv png-encode input.pam output.png` writes a lossless PNG from binary PGM, PPM or PAM with maxval 255 or 65535. It preserves grayscale, RGB or alpha samples. Adaptive row filters and Deflate are the default. Add `--stored` for uncompressed PNG blocks or `--adam7` for interlaced output.

`dmiv image-crop INPUT X Y WIDTH HEIGHT OUTPUT` copies a rectangle within the image. `dmiv image-resize INPUT WIDTH HEIGHT OUTPUT` shrinks it by exact area averaging. Both accept JPEG, PNG, GIF, TIFF and binary PGM, PPM or PAM, and write PGM, PPM or PAM. Coordinates use stored pixel order. With GIF or TIFF the operations select the first display frame or page. Resize weights color by alpha when present.

For a local Gray8 or Gray16 PGM or grayscale PAM with the target at half the width and height, the Windows and Linux x64 CLI processes blocks of row pairs through one 1 MiB buffer. It averages each 2×2 block with one rounding step and writes PGM at the input depth. The Gray16 output stores samples most significant byte first. [Netpbm PGM](https://netpbm.sourceforge.net/doc/pgm.html)

`dmiv image-over BACKGROUND FOREGROUND X Y OUTPUT` composites the foreground using straight-alpha source-over and writes RGBA PAM. It accepts the same inputs as crop and resize. Windows and Linux x64 stream same-depth RGBA PAM by row for headers the prefix reader supports.

`dmiv tiff-page document.tif 1 page.pgm` exports the second TIFF page as binary PGM, PPM or PAM. It reports `page_index`, stored `orientation` and output `sample_depth` in JSON. Use `image-decode` to export the first page. TIFF supports classic and BigTIFF files using strips or tiles with uncompressed, PackBits, LZW or Deflate data. The CLI reads the TIFF file into memory and keeps the stored orientation in the exported raster. [TIFF source snapshot](dmiv/_vendor/tiff/README.md)

`dmiv image-encode photo.ppm 90 420 output.jpg` writes a single baseline JFIF JPEG. Pass `444` for full-resolution RGB chroma or grayscale, and `420` for subsampled RGB. Input is one binary PGM or PPM raster with maxval 255 and at most 16,777,216 pixels. The encoder uses numeric sample values directly. On Windows and Linux x64, the CLI publishes the result exclusively through a temporary sibling file. [Tigr JPEG](dmiv/_vendor/README.md) · [Netpbm PGM](https://netpbm.sourceforge.net/doc/pgm.html) · [Netpbm PPM](https://netpbm.sourceforge.net/doc/ppm.html)

The Windows x64 and Linux x64 entry points publish the finished file from a temporary sibling without replacing an existing destination. Linux publication requires a filesystem that supports hard links. The portable entry point checks the destination before writing with the DaoMai file writer. An I/O failure can leave a partial file, and concurrent writers need separate destinations.

## MP4 fast-start

`mp4_faststart(data)` returns a new octet list and leaves its input unchanged. It moves `moov` before the first `mdat`, repairs 32-bit and 64-bit chunk offsets to local media, and keeps sample data unchanged. A supported file already in that order is copied byte-for-byte. The CLI command requires a new output path.

The implementation handles unfragmented MP4 with local URL data references and supported sample-table boxes. Fragmented, encrypted, external-reference and unsupported metadata layouts raise `ValueError`. Relocation that requires promoting a 32-bit offset table to 64 bits also raises `ValueError`. The Windows x64 and Linux x64 CLI entry points read the movie metadata and copy media through one 1 MiB I/O buffer. They write a temporary sibling and publish the result without replacing an existing target. Linux publication requires a destination filesystem that supports hard links. The source must stay stable during processing. The portable `cli/main.tg` uses whole-file I/O and the DaoMai file writer, which can leave a partial output after a write error.

## MP4 and MOV packets

`dmiv packets movie.mp4 0` selects the first track by its position in the movie. Stdout contains a newline-delimited JSON track record, followed by description records and decode-order packet records. Each description reports the sample entry's byte span and its FourCC as a big-endian integer. Each packet reports its zero-based index, offset, size, description number, DTS, PTS, duration and sync-sample flag. Clocks use native track ticks before edits, with seconds represented by ticks divided by the track timescale.

The parser handles local MP4 and MOV with `stco` or `co64`, fixed or variable `stsz` and compact `stz2`. It checks chunk and timing runs, signed composition offsets and sample spans inside `mdat`. Edit lists are outside this media-clock interface. External references, encrypted sample entries and encrypted selected fragments raise an error. The CLI caps the index at one million packets. [QuickTime sample tables](https://developer.apple.com/documentation/quicktime-file-format/sample_atoms)

Fragmented input may contain an initialization movie and multiple `moof` boxes, including a movie with ordinary samples before the first fragment. The reader handles `trex` defaults, `tfhd` overrides, explicit and fragment-relative data bases, consecutive runs and optional `tfdt` decode times. An absent `tfdt` continues that track's decode clock from the previous sample. Signed version-1 composition offsets are used as stored. An initialization-only file reports zero packets for an empty track. Supply the initialization and media fragments in the same local file. [ISO BMFF byte stream format](https://www.w3.org/TR/mse-byte-stream-format-isobmff/)

`dmiv avc-extract movie.mp4 0 video.h264` writes Annex B from `avc1` and `avc3` tracks. It converts 1-, 2- and 4-byte NAL lengths and emits configuration parameter sets at the start and when the sample description changes. The output is still compressed AVC and can be passed into [Tigr H.264](https://github.com/conkiubebong/tigr_h264). [ISO AVC carriage specification](https://www.iso.org/standard/89118.html)

### H.264 decoding

`dmiv h264-decode INPUT OUTPUT FPS_NUM FPS_DEN` reads Annex B. `dmiv avc-decode INPUT TRACK OUTPUT FPS_NUM FPS_DEN` reads an `avc1` or `avc3` track from conventional or fragmented MP4/MOV directly. Both write progressive YUV4MPEG2 with cropped 8-bit I420 planes. The caller specifies a constant output rate. The Y4M header uses MPEG-2 chroma siting and leaves the sample aspect ratio unspecified. Container edits, presentation clocks and color metadata are outside this output path. [H.264 specification](https://www.itu.int/rec/T-REC-H.264)

The Tigr decoder accepts progressive 8-bit 4:2:0 I/P/B slices with CAVLC or CABAC through UHD and DCI 4K, with short- and long-term references, explicit luma and chroma prediction weights, and pictures split across slices. Intra macroblocks support I4×4, I8×8, I16×16 and I_PCM. High Profile luma supports 4×4 and 8×8 transforms with flat scaling. P slices support skip and List0 prediction partitions from 16×16 down through 4×4. B slices support spatial and temporal direct prediction, both reference lists, and explicit and implicit biprediction weights. Annex B and AVC output follow picture order count, including types 0, 1 and 2. Delayed pictures use the same frame store as reference pictures and drain at end of input. The decoder returns an unsupported-feature error for custom scaling matrices and interlacing. Y4M requires consistent cropped dimensions. Reference pictures store one byte per sample. The six packaged CLI binaries use 1 MiB input and output buffers, then publish the completed result without replacing an existing destination. The output filesystem must support exclusive rename or hard links on macOS and Android. The buffered `cli/main.tg` entry caps Y4M at 64 MiB. The public `h264_annexb_y4m` and `mp4_avc_y4m` APIs accept a caller-selected byte budget for their owned result. [Source snapshot](dmiv/_vendor/h264/README.md)

### G.711 A-law and μ-law audio

`dmiv g711-encode INPUT.wav OUTPUT.wav --law alaw|mulaw` accepts full-depth
signed 16-bit PCM in RIFF or RF64 WAVE and writes G.711 WAVE.
`dmiv g711-decode INPUT.wav OUTPUT.wav` selects the law from the source
format tag and writes PCM16LE WAVE. Both commands preserve the sample rate,
channel count, interleaved channel order and an extensible speaker mask.
G.711 output includes a per-channel sample count in the fact chunk.
The decoder also accepts legacy 16-byte format chunks and input without a
fact chunk. The Windows and Linux x64 commands convert in bounded blocks and
publish output exclusively. Portable hosts use a 64 MiB output budget.

Import `wave_to_g711(data, law, max_output=67108864)` and
`g711_to_wave(data, max_output=67108864)` from `dmiv` for owned WAVE byte
lists. Use `G711Codec("alaw")` or `G711Codec("mulaw")` for raw packed
buffers. `encode_into(pcm, out)` takes a bytearray with two bytes per
sample, and `decode_into(codes, out)` writes two little-endian PCM bytes
per codeword. Both methods reuse the codec tables and preserve the unused
output suffix. Buffer validation precedes writes. The PCM16 decision grid
matches the pinned FFmpeg encoder on all 65,536 signed samples.
[ITU-T G.711](https://www.itu.int/ITU-T/recommendations/rec.aspx?rec=g.711) ·
[WAVEFORMATEX](https://learn.microsoft.com/windows/win32/api/mmreg/ns-mmreg-waveformatex)

### Lossless FLAC audio

`dmiv flac-decode INPUT OUTPUT` decodes native FLAC to integer PCM RIFF WAVE. It handles 4–32 bits and one to eight channels, including fixed and variable block sizes, constant and verbatim subframes, fixed and linear predictors, both Rice methods, wasted bits and the three stereo decorrelation modes. WAVEFORMATEXTENSIBLE output preserves valid-bit depth and speaker masks when required. Frame headers and payloads are checked with CRC-8 and CRC-16 and the declared sample count is checked when present. [FLAC specification](https://www.rfc-editor.org/rfc/rfc9639.html)

Windows and Linux x64 read from a 1 MiB input page and reuse one output PCM block. They finalize the WAVE header after decoding and publish the completed file exclusively. The portable CLI buffers output with a 64 MiB budget. `flac_to_wave(data, max_output=67108864)` takes a byte list and returns an owned byte list. `probe_flac(data)` reads metadata into `FlacInfo`, with `sample_count == 0` representing an unknown count. Invalid input and outputs beyond the RIFF or buffered size limits raise `ValueError`. The input format starts with the native `fLaC` marker. Whole-stream validation uses the frame checks and the sample count. The pinned compiler retains allocations when a long-running caller repeatedly catches decode errors.

### PCM WAVE to native FLAC

`dmiv flac-encode INPUT OUTPUT` encodes integer PCM from RIFF or RF64 WAVE.
It accepts 8-, 16-, 24- and 32-bit containers with 4–32 valid bits and up to
eight channels. Extensible WAVE channel masks are recorded as FLAC Vorbis
comments. Samples with nonzero padding below their valid bits raise
`ValueError`. Each frame has a CRC-8 header checksum and a CRC-16 frame
checksum. The encoder selects constant, verbatim or fixed-order prediction
with partitioned Rice residuals, and can choose left-side or right-side
coding for correlated stereo. STREAMINFO MD5 and general linear prediction
remain outside this encoder's current coverage. [FLAC specification](https://www.rfc-editor.org/rfc/rfc9639.html)

Windows and Linux x64 use bounded file buffers and publish the finished file
exclusively. The portable command uses `wave_to_flac(data, block_frames=4096,
max_output=67108864)`, which returns an owned octet list. The API accepts
block lengths from 16 to 4,608 PCM frames, with a shorter last block as needed.
Use a new destination. Run `tests/flac_encode_smoke.py DMIV --ffmpeg FFMPEG` for
lossless PCM checks and `tests/flac_encode_api.tg` for the byte budget.

### PCM WAVE sample-rate conversion

`dmiv wav-resample INPUT OUTPUT --rate HZ` converts integer PCM in RIFF or
RF64 WAVE. It keeps channel order, speaker mask, sample container width and
valid-bit depth. It emits a new PCM header and the audio data. The sample-rate
range is 1–768,000 Hz with conversion ratios between 1:16 and 16:1 and up to
eight channels. Output contains the ceiling of input frames times the rate
ratio. Keeping the same rate copies the PCM bytes exactly.

The converter uses a unity-gain Blackman-windowed sinc bank with Q30
coefficients and exact rational sample positions. The bank uses exact
phases when the reduced output denominator is at most 1,024 and a nearest
phase on a 1,024-interval grid otherwise. The cutoff is 90% of the smaller
Nyquist frequency. It extends the first and last sample at the boundaries,
rounds to the nearest integer with half ties away from zero, and clips to valid
PCM range. Output dithering, float PCM and dynamic clock correction are
outside this interface.

Mono resampling uses wrapping 64-bit dot products internally. The bundled
x64 builds check each span before processing its taps in groups of eight.
At an exact 2× rate, the two output phases use the same input window.
These paths preserve the Q30 sample results.

Windows and Linux x64 stream fixed blocks, switch to RF64 when needed and
publish to a new destination exclusively. The public
`wav_resample(data, rate, max_output_bytes=67108864)` returns an owned WAVE
byte list within the caller's budget. The portable CLI uses this buffered
path. Run `tests/wav_resample_smoke.py DMIV --ffmpeg FFMPEG` for signal
comparison and `tests/wav_resample_api.tg` for the budget and RF64 layout.
[FFmpeg resampler](https://ffmpeg.org/ffmpeg-resampler.html) · [RF64 specification](https://tech.ebu.ch/docs/tech/tech3306.pdf)

### PCM WAVE cuts and crossfades

`dmiv wav-transition FIRST SECOND OUTPUT --samples COUNT [--start SAMPLE]`
joins two integer PCM WAVE clips. One sample frame includes the sample for
each channel. By default the overlap starts `COUNT` sample frames before the
end of the first clip. An explicit zero-based `--start` selects the position
in the first clip and discards its audio beyond the overlap. The second clip
starts at its first sample frame. Use zero overlap for a hard cut.

PCM inputs use 8-, 16-, 24- or 32-bit containers in RIFF or RF64. They must
share sample rate, channels, container width, valid-bit depth and speaker
layout. Standard mono and stereo imply center and left/right speaker layouts
respectively. WAVEFORMATEXTENSIBLE can declare a speaker mask and narrower
valid bits. The output preserves the PCM format and leaves the samples on
either side of the overlap unchanged. It writes a new header with the joined
duration. Auxiliary chunks such as cue points are omitted.

The blend follows the linear triangular curve used by FFmpeg `acrossfade`.
At zero-based step `i` in an overlap of `N` sample frames, the gains are
`(N - 1 - i) / N` and `i / N`. The result is truncated toward zero at its
valid-bit depth. An overlap of one frame inserts digital silence at the
join. Use `--samples 48000` at 48 kHz for a one-second overlap, corresponding
to `--frames 24` at 24 fps when editing the matching video separately.
[RIFF structure](https://learn.microsoft.com/en-us/windows/win32/xaudio2/resource-interchange-file-format--riff-) · [RF64 specification](https://tech.ebu.ch/docs/tech/tech3306.pdf) · [FFmpeg acrossfade](https://ffmpeg.org/ffmpeg-filters.html#acrossfade)

Windows and Linux x64 use two 1 MiB buffers and publish the completed output
exclusively. A file that would exceed the RIFF size field is written as RF64.
The portable CLI buffers output up to 64 MiB. The public
`wav_transition(left, right, WavTransition(samples, start=-1), max_output=67108864)`
returns an owned byte list. Invalid inputs, ranges and output budgets raise
`ValueError`.

### Lossless H.264 encode

`dmiv h264-encode INPUT.y4m OUTPUT.h264 [--keyint FRAMES]` reads progressive 8-bit YUV420 frames with even dimensions and a positive frame rate. The encoder writes H.264 High 4:4:4 Predictive profile with 4:2:0 samples. It writes PCM for changed macroblocks and uses zero-motion skips for equal macroblocks between keyframes. This preserves the exact stored samples. Repeated and locally changing frames compress well. Full-motion frames can produce a larger file than a general-purpose lossless encoder. [ITU-T H.264](https://www.itu.int/rec/T-REC-H.264/)

The keyframe interval is 1 through 256 frames and defaults to 60. Use 1 for independent frames. Parameter sets repeat at keyframes and carry the source rate, display dimensions and representable aspect, chroma-location and color-range metadata. The level is chosen for worst-case PCM throughput for the declared geometry and rate. The Windows and Linux x64 CLI use bounded paged input and publish the output exclusively after successful encoding. The portable CLI uses the buffered API.

### Lossless YUV4MPEG2 edits

`dmiv y4m-edit INPUT OUTPUT [--crop X Y WIDTH HEIGHT] [--trim START COUNT] [--flip-v]` combines a crop, a frame range and a vertical flip in one pass. Frame indices are zero-based and a requested range must contain all `COUNT` frames. Trimming finishes at the end of the requested range. Crop origins align to the chroma grid and odd extents use ceiling division for chroma planes. Vertical flip requires explicit progressive framing, a crop height aligned to the chroma grid and symmetric vertical chroma siting.

The editor handles 8-bit 4:2:0, 4:1:1, 4:2:2, 4:4:4, 4:4:4 with alpha and monochrome planes. The 4:2:0, 4:2:2, 4:4:4 and monochrome modes also accept the 9-, 10-, 12-, 14- and 16-bit Y4M tags. The editor preserves stored samples, frame-rate and aspect tags, chroma tags and stream and frame `X` metadata. It preserves `420paldv` when cropping or trimming. Local inputs with interlaced tags or malformed headers raise `ValueError`. [YUV4MPEG2 format](https://manpages.debian.org/unstable/mjpegtools/yuv4mpeg.5.en.html)

Windows and Linux x64 use 1 MiB input and output spans and a 4 KiB header page. They skip image planes outside the requested range and publish the completed output exclusively. The portable CLI and public `y4m_edit(data, Y4mEdit(...), max_output=67108864)` buffer the output. All-zero crop coordinates and dimensions in the API keep the full frame. An API frame count of zero keeps every frame from `first_frame` through end of input.

The x64 Windows and Linux builds index movie and fragment metadata and reuse one 1 MiB I/O buffer for extraction. They publish the output without replacing existing files. These builds cap `moov` and each `moof` at 64 MiB. The portable build on macOS and Android loads the whole input and output in memory. Use separate destinations for concurrent portable writers.

### Y4M cuts, dissolves and directional wipes

`dmiv y4m-transition FIRST SECOND OUTPUT --frames COUNT [--start FRAME] [--type EFFECT]`
joins two progressive clips. The default `fade` starts at the last
`COUNT` frames of the first clip. Use `--start` to pick a zero-based
position in the first clip and discard its tail after the overlap.
Zero overlap frames makes a hard cut. The first frame in an overlap is
the original first-clip frame. The first untouched second-clip frame
follows the overlap when it exists.

Available wipes are `wipe-left`, `wipe-right`, `wipe-up` and
`wipe-down`. Their names give the direction of the moving boundary.
Wipes copy existing samples and place the boundary on each plane's
sample grid. Dissolve weights are rounded to increments of 1/256 for
8-bit samples and 1/65,536 for higher depths. Samples are blended in the
stored color space and rounded down. Straight-alpha 4:4:4 input uses
alpha-weighted colors so fully transparent pixels contribute no color.
Frame tags on copied frames are preserved. Newly blended or wiped frames
use a plain frame marker. [YUV4MPEG2 format](https://manpages.debian.org/trixie/mjpegtools/yuv4mpeg.5.en.html)

Inputs require matching dimensions, subsampling, chroma siting, bit depth,
color range and pixel aspect ratio, plus an explicit matching frame rate.
Windows and Linux x64 use bounded block I/O and publish the destination
exclusively. The portable CLI buffers its output up to 64 MiB. The public
function `y4m_transition(left, right, Y4mTransition(frames, start=-1, effect="fade"), max_output=67108864)`
returns an owned Y4M byte list. Invalid inputs, ranges and output budgets
raise `ValueError`.

## Matroska and WebM packets

`dmiv probe video.webm` reports the document type, segment clock scale, stored segment duration, and video, audio or subtitle track metadata. `dmiv packets video.webm 0` selects a track by zero-based entry position. It emits newline-delimited JSON with a track record, an optional `codec_private` span, and one packet per stored frame. Packet offsets address the original compressed payload. Presentation timestamps and durations are integer nanoseconds, with `timescale` set to 1,000,000,000. DTS is null. A laced frame after the first has a timestamp when the track declares a default frame duration. Unknown clocks use null. The index includes keyframe, invisible, discardable and signed discard padding fields.

The reader handles the first Segment, including unknown-size Segments and Clusters, SimpleBlock and BlockGroup, and unlaced, Xiph, fixed-size and EBML lacing. TrackTimestampScale and CodecDelay contribute to the presentation clock. A BlockGroup supplies explicit duration for a single-frame block. The parser caps the index at two million packets and rejects packet indexing for tracks with content compression or encryption. The Windows and Linux x64 CLI reads metadata and headers using a 16 KiB page and seeks across payloads. The portable entry loads the file into memory. Cue-based seeking, muxing and codec-specific side data are outside this packet interface. [EBML specification](https://www.rfc-editor.org/rfc/rfc8794.html) · [Matroska specification](https://www.rfc-editor.org/rfc/rfc9559.html)

## MPEG transport streams

`dmiv ts-tracks broadcast.ts [PROGRAM]` lists the initial current PAT/PMT
mapping as newline-delimited JSON. A program of zero or an omitted argument
selects the first signaled program. Use the decimal PID from that output with
`ts-pes` to inspect its PES units or with `ts-extract` to copy its compressed
payload. The same commands accept M2TS framing and 204-byte packets with a
parity trailer. The parser strips M2TS arrival stamps and parity trailers
while preserving the elementary bitstream.

`ts-pes` reports the sync-byte position of the packet that starts each PES
unit, the byte count and raw `pts_90k` and `dts_90k` fields. Missing clocks
are null and signaled values wrap at 2³³. Each record describes a PES unit,
which can contain several compressed frames. The output index is capped at
1,048,576 records.

Windows and Linux x64 scan buffered packet pages and write elementary output
in blocks with exclusive publication. The portable CLI reads the local file
into memory and caps extracted output at 64 MiB. The supported inputs are
aligned, unscrambled local files. The parser rejects unexplained continuity
gaps on the selected PID and honors signaled restarts at PES boundaries.
Network ingest, forward-error correction and program-map changes over time
are outside this path. [MPEG-2 Systems](https://www.itu.int/rec/T-REC-H.222.0/)

### Remux MP4 or MOV to MPEG-TS

`dmiv remux-ts movie.mp4 broadcast.ts` writes a variable-rate transport
stream with a program map and periodic PCR. It copies one AVC or HEVC
video track and any AAC-LC tracks up to 32 tracks total. Audio-only and
video-only files are supported. Video samples become Annex B access units.
The writer repeats out-of-band parameter sets at sync samples and preserves
in-band parameters. AAC-LC must use a standard ADTS frequency index and
1,024-sample frames. Adjacent AAC frames with continuous sample clocks can
share a PES unit. Run `ts-tracks` to discover the output PIDs.

The writer applies the time offsets of simple normal-speed edit lists and
shifts presentation clocks together. It advances video decode timestamps
when signed composition offsets would place DTS after PTS. Complete coded
access units are copied, including AAC priming and tail padding. Container
rotation, arbitrary edits and gapless audio trim metadata are outside the
conversion. Windows and Linux x64 index the source and write bounded
blocks with exclusive publication. The other targets use full-file I/O
with a 64 MiB output budget. [MPEG-2 Systems](https://www.itu.int/rec/T-REC-H.222.0/)

### Remux MPEG-TS to MP4

`dmiv remux-mp4 capture.ts restored.mp4 [--program NUMBER]` reads a
selected program from a local 188-, 192- or 204-byte transport stream.
It writes one progressive AVC or single-layer HEVC video track and
AAC-LC audio tracks, including audio-only or video-only programs.
Video uses four-byte NAL lengths with `avcC` or `hvcC` configuration.
AAC loses its ADTS framing and uses the original raw frames.
MP4 sample tables retain decode order and presentation offsets. The
writer unwraps 33-bit clocks and aligns track starts on the same movie
timeline. `faststart` can move the completed movie box before the media.
[ISO BMFF sample timing](https://developer.apple.com/documentation/quicktime-file-format/using_sample_atoms)

The program must use stable parameter sets, one video access unit per
timed PES and complete AAC frames inside each audio PES. Video must start
with an IDR. AAC uses one raw block per ADTS frame, an explicit channel
configuration and a sample rate that fits the MP4 sample entry.
The final video sample uses the preceding decode interval, or 1/30 second
for a lone frame. The writer accepts up to 32 tracks, one million samples
and 16 MiB per video PES. It rejects clock discontinuities on selected
tracks. Windows and Linux x64 use paged reads, packed PES buffers,
block output and exclusive publication. The portable CLI caps buffered
output at 64 MiB.

### Package HLS video on demand

`dmiv hls-vod movie.mp4 movie.m3u8 --segment-ms 2000` writes the playlist
and `movie.m3u8.ts` for local MP4/MOV with supported AVC, HEVC or AAC-LC.
The playlist uses HLS version 4 byte ranges into the single MPEG-TS resource.
The segment target defaults to 6,000 milliseconds. A video segment starts
on a closed IDR with usable parameter sets. Actual durations follow those
keyframes, so a long GOP can produce a longer segment. Audio-only output
starts segments on AAC frame boundaries. Each range starts with a PAT and
PMT, and transport clocks and counters continue across ranges. The writer
copies complete coded access units without encoding them. [RFC 8216](https://www.rfc-editor.org/rfc/rfc8216.html#section-3.2)

To play the package over HTTP, serve both files from the same directory and
enable byte-range requests for the TS resource. Windows and Linux x64 use
bounded I/O, create both files before publication, and publish the media
before the playlist. Use unused paths for both files. A late external
playlist conflict can leave a complete TS file at its destination. The
portable CLI buffers the media resource with a 64 MiB output limit.

## Mux Y4M and PCM into Matroska

`dmiv mux-mkv VIDEO.y4m AUDIO.wav OUTPUT.mkv` interleaves one progressive
YUV4MPEG2 track and one integer PCM RIFF or RF64 WAVE track. It accepts mono,
4:1:1, 4:2:0, 4:2:2 and 4:4:4 at 8 bits, 8-bit planar 4:4:4 with alpha, and
mono, 4:2:0, 4:2:2 and 4:4:4 at 9, 10, 12, 14 or 16 bits. It keeps the
pixel aspect ratio, recognized chroma siting and color range. Both tracks
start at zero and keep their own durations. Video frame and audio sample
indices produce timestamps rounded to one microsecond. The muxer writes
SeekHead and video Cues, including the position of a video block inside
its cluster. [Matroska container specification](https://www.rfc-editor.org/rfc/rfc9559.html) · [Matroska codec mappings](https://www.matroska.org/technical/codec_specs.html)

PCM samples, including padding bits, are copied byte for byte. Extensible
speaker assignments travel in CodecPrivate. When the valid bits would
select a narrower PCM decoder than the actual storage width, the codec
description uses the storage width and the audio track carries the
`DMIV_PCM_VALID_BITS` tag with the declared valid-bit count.
[WAVE parser in FFmpeg](https://github.com/FFmpeg/FFmpeg/blob/n8.1.4/libavformat/riffdec.c)

Windows and Linux x64 use a 1 MiB block buffer and small input pages.
The writer publishes the destination exclusively after the inputs are
validated and the seek table is patched. The portable entry reads both
inputs into memory. `y4m_wave_to_matroska(video, audio, max_output=134217728)`
returns an owned byte list whose budget includes the container headers.
Each track must contain data. Supported audio sampling and video frame
rates are at most one million units per second. Chroma with separate PAL-DV
siting and interlaced input are rejected.

## Remux MP4 or MOV to Matroska

`dmiv remux-mkv INPUT OUTPUT` transfers AVC (`avc1`, `avc3`), HEVC (`hvc1`, `hev1`), VP9 (`vp09`), AV1 (`av01`), ProRes (Proxy through 4444 XQ), AAC-LC (`mp4a`), Opus (`Opus`) and FLAC (`fLaC`) into a new Matroska file. It preserves compressed payloads. HEVC and AVC copy the decoder configuration record. VP9 maps its version 1 `vpcC` record to Matroska feature metadata. AV1 keeps the `av1C` record, or derives it from an in-band sequence header when fragmented input carries an empty record. AV1 dimensions and seek flags are checked against its sequence and frame headers. Each track uses one sequence configuration. ProRes stores its FourCC and strips the MOV frame-size and `icpf` wrapper. The output includes seek entries, clusters and keyframe cues. It maps pixel aspect ratio and numeric color metadata from supported MP4 or QuickTime boxes and the VP9 configuration. [Matroska codec mappings](https://datatracker.ietf.org/doc/draft-ietf-cellar-codec/) · [VP9 feature metadata](https://www.webmproject.org/docs/container/#vp9-codec-feature-metadata-codecprivate) · [AV1 in MP4](https://aomediacodec.github.io/av1-isobmff/)

The muxer keeps each track's coded packet order and rounds presentation timestamps to the nearest 100 microseconds. It handles one normal-rate media edit and an optional leading gap. It represents AAC priming and end trimming as signed Matroska discard padding, including the remainder of a 960- or 1,024-sample AAC frame when the final MP4 packet declares a shorter duration. Opus maps its MP4 edit start to Matroska codec delay with up to 80 ms of preceding packets plus the packet that crosses the preroll boundary. Without an edit, the leading coded samples are kept. The final Opus packet uses its coded duration and discard padding for any declared end trim. FLAC keeps the decoder metadata and derives the channel count, sample rate and bit depth from STREAMINFO. Use `--media-clock` to use the stored timeline and retain the full coded AAC and Opus tails. This is required when a video edit hides coded frames. If a stored timestamp is negative, all tracks shift together. [QuickTime AAC priming](https://developer.apple.com/documentation/quicktime-file-format/appendix_g_audio_priming_handling_encoder_delay_in_aac) · [Matroska discard padding](https://www.rfc-editor.org/rfc/rfc9559.html#name-discardpadding-element) · [Opus in ISO BMFF](https://www.opus-codec.org/docs/opus_in_isobmff.html) · [FLAC in ISO BMFF](https://github.com/xiph/flac/blob/master/doc/isoflac.txt)

The input must be a self-contained file with at most 32 nonempty supported tracks, one sample description per track and at most one million packets across all tracks. Fragmented and hybrid files carry the initialization and media fragments in the same file. A zero-duration normal-rate media edit in a fragmented initialization maps media from its start time through the last fragment. For a packet stored with duration zero, the muxer uses the next positive DTS interval or the track's first established duration. Metadata such as rotation matrices, chapters and arbitrary tags is outside the conversion. On Windows and Linux x64 the CLI loads a bounded movie index, reads one fragment at a time for all tracks, copies payloads through one 1 MiB buffer and publishes the destination exclusively. The other entry point uses full-file I/O and a 128 MiB output limit. [ISO BMFF byte stream format](https://www.w3.org/TR/mse-byte-stream-format-isobmff/#iso-init-segments)


## Android screenshots and image matching

```sh
adb exec-out screencap -p > screen.png
dmiv image-crop screen.png 120 540 64 48 icon.pam
dmiv image-gray screen.png screen.pgm
dmiv image-find screen.png icon.pam --gray --min-score 95 --roi 100 500 500 400
dmiv image-match screen.png --template icon icon.pam other.png --threshold 0.85 --draw marked.ppm
```

`image-find` compares RGB8 or Gray8 and returns the best result as JSON. The default score of 100% requires exact samples in the selected mode. Lower `--min-score` accepts up to the corresponding normalized absolute pixel error. Coordinates include the source-region offset. Gray comparison reduces the number of channels, and distinct colors can have the same gray value. Templates use their stored size and orientation.

`image-match` uses grayscale zero-mean normalized correlation on the Windows and Linux x64 CLI. The default threshold is 0.85. Available options include `--best` for one result per template, `--nms` with default 0.3, `--roi`, and `--draw` for a PPM with rectangles, labels and centers. It emits name, coordinates, size, center, box and confidence as JSON. Both image-find and image-match return successful empty results when there is no match. The portable build supports image-find and grayscale conversion.

`adb exec-out screencap > screen.raw` captures raw Android pixels. Use `dmiv screencap-decode screen.raw screen.pam` for either raw header size. It decodes RGB565, RGB888, RGBX8888, RGBA8888, BGRA8888 and RGBA1010102 to PPM or PAM. The raw dataspace field is read without color conversion. [Android screencap source](https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/cmds/screencap/screencap.cpp) · [OpenCV matching formula](https://docs.opencv.org/4.x/df/dfb/group__imgproc__object.html)

## BMP rasters

`image-decode` accepts Windows BMP palette, RGB555, BGR, BGRX, RLE4, RLE8 and 16/32-bit bitfield rasters, including explicit alpha, plus uncompressed OS/2 1.x core headers. The output uses top-to-bottom PPM or RGBA PAM. Crop, resize and compositing accept the same BMP inputs. Windows and Linux x64 probe the header from a bounded prefix and export uncompressed BGR24 and BGRX32 scanlines through two 1 MiB regions when the source row fits. Other encodings use the portable decoder. `bmp-encode` writes an 8-bit grayscale palette, 24-bit BGR, or V5 bitfields with explicit alpha from 8-bit binary Netpbm. [BMP format](https://learn.microsoft.com/en-us/windows/win32/gdi/bitmap-storage)

## License

Use the code under MIT or Apache-2.0, at your option. See [LICENSE-MIT](LICENSE-MIT), [LICENSE-APACHE](LICENSE-APACHE) and [TRADEMARKS.md](TRADEMARKS.md).
