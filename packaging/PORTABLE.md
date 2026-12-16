# Running portable DMIV

Extract the entire bundle. Open a terminal in the extracted directory and use `./dmiv` on Unix or `.\dmiv.exe` in PowerShell. You can also invoke the executable by its full path from another directory.

```sh
./dmiv --help
./dmiv probe photo.jpg
./dmiv image-decode photo.jpg photo.ppm
./dmiv image-encode photo.ppm 90 420 output.jpg
./dmiv image-decode transparent.png transparent.pam
./dmiv bmp-encode photo.ppm photo.bmp
./dmiv png-encode transparent.pam reencoded.png --adam7
./dmiv gif-frame animation.gif 2 frame.pam
./dmiv gif-encode 10 0 animation.gif first.ppm second.pam
./dmiv tiff-page document.tif 1 page.pgm
./dmiv image-crop transparent.pam 0 0 64 64 crop.pam
./dmiv image-resize crop.pam 32 32 preview.pam
./dmiv image-over background.pam foreground.png -12 20 composite.pam
./dmiv packets movie.mp4 0
./dmiv avc-extract movie.mp4 0 video.h264
./dmiv ts-tracks broadcast.ts
./dmiv ts-pes broadcast.ts 512
./dmiv ts-extract broadcast.ts 512 video.h264
./dmiv remux-ts movie.mp4 broadcast.ts
./dmiv remux-mp4 broadcast.ts restored.mp4
./dmiv hls-vod movie.mp4 movie.m3u8 --segment-ms 2000
./dmiv avc-decode movie.mp4 0 video.y4m 30 1
./dmiv flac-decode recording.flac recording.wav
./dmiv flac-encode recording.wav archive.flac
./dmiv wav-transition first.wav second.wav joined.wav --samples 48000
./dmiv wav-resample original.wav converted.wav --rate 48000
./dmiv mux-mkv clip.y4m audio.wav movie.mkv
./dmiv y4m-edit video.y4m clip.y4m --trim 24 48 --crop 32 16 640 360 --flip-v
./dmiv y4m-transition first.y4m second.y4m joined.y4m --frames 24
./dmiv faststart movie.mp4 movie-web.mp4
```

Use a new destination for export. Baseline or progressive JPEG and PNG decode to binary PGM for opaque grayscale, PPM for opaque RGB, or PAM for PNG with alpha. PNG export preserves individual 16-bit samples. See the [project README](https://github.com/conkiubebong/tigr_dmiv/blob/main/README.md) for the supported profiles and I/O behavior.

Use a binary PGM or PPM with maxval 255 for JPEG encoding. Give quality from 1 through 100 and specify `444` for grayscale or full-chroma RGB, or `420` for RGB with chroma subsampling.

PNG encoding accepts PGM, PPM or PAM with maxval 255 or 65535. Use `--stored` for uncompressed PNG blocks and `--adam7` for interlacing.

GIF export writes RGBA8 PAM. Use `image-decode` for the first frame or `gif-frame` with a zero-based index to select a frame and print its timing. Use `gif-encode` with a delay in centiseconds, a repeat count and equal-sized 8-bit PGM, PPM or PAM rasters to write an animation.

TIFF export preserves 8-bit and 16-bit raster samples in PGM, PPM or PAM. Use `image-decode` for the first page or `tiff-page` with a zero-based page index. The output preserves the stored raster orientation.

Crop and area resize write PGM, PPM or PAM at the original sample depth. The coordinates and dimensions are in pixels. The resize target must fit within the original image. Windows and Linux x64 crop binary Netpbm files by reading just the selected row spans when the header fits the buffered prefix.

Use `image-find` for exact or thresholded template matching, `image-gray` to write Gray8 PGM, and `screencap-decode` for raw Android screenshots. The Windows and Linux x64 executables also provide `image-match` with multiple templates, normalized correlation, overlap suppression and annotated PPM output.

Layer compositing writes a straight-alpha RGBA PAM the size of the background. It keeps 16-bit depth when either source has 16-bit samples. A negative position places part of the layer beyond the top or left edge.

`h264-decode` and `avc-decode` decode supported H.264 to progressive 8-bit I420 in YUV4MPEG2. Provide positive frame-rate numerator and denominator arguments. Use `h264-decode INPUT OUTPUT FPS_NUM FPS_DEN` for an Annex B file. The packaged binaries stream the output in blocks and publish the finished file only when the destination does not already exist.

`ts-tracks` lists streams in a selected or first program of a local transport
stream. Use its decimal PID with `ts-pes` for raw presentation and decode
clocks or with `ts-extract` to copy compressed bytes. Windows and Linux x64
stream the copy. The other executables cap buffered output at 64 MiB.

`remux-ts` writes a single MPEG-TS program from a local MP4 or MOV carrying
H.264, HEVC or AAC-LC. It copies complete coded access units and writes
program and clock information. Windows and Linux x64 use bounded I/O,
and the other executables cap buffered output at 64 MiB.

`remux-mp4` writes conventional MP4 from a local transport stream carrying
supported AVC, HEVC or AAC-LC. Use `--program NUMBER` when the input has more
than one program. The Windows and Linux x64 builds stream media output.

`hls-vod` writes a local VOD playlist and a sibling TS resource named
`OUTPUT.m3u8.ts`. Choose new paths for both outputs. The playlist points
to byte ranges in the TS file. Serve both files together using an HTTP
server that supports range requests. [RFC 8216](https://www.rfc-editor.org/rfc/rfc8216.html#section-4.3.2.2)

`y4m-edit` applies a lossless crop, zero-based frame trim or vertical flip to YUV4MPEG2. Align the crop origin to the chroma grid. Use progressive, vertically symmetric chroma layouts for flipping. The Windows and Linux x64 executables stream the edit. The portable entry point caps buffered output at 64 MiB.

`y4m-transition` joins two progressive Y4M clips using the requested overlap in frames.
The clips must share their dimensions, frame rate and pixel layout.
Use zero overlap frames for a cut or choose a directional wipe with `--type`.
Windows and Linux x64 stream the transition. The portable executable caps buffered
output at 64 MiB.

`mux-mkv` combines a progressive Y4M video and integer PCM WAVE into
an indexed Matroska file with one-microsecond timestamps. Windows and
Linux x64 stream the inputs. The portable build caps buffered output at
128 MiB.

`flac-decode` converts a native FLAC file to PCM WAVE with the original sample rate, channel ordering and valid sample depth. Windows and Linux x64 stream the decoded blocks and finalize the RIFF header after decoding. The portable CLI caps buffered output at 64 MiB.

`wav-transition` joins two compatible PCM WAVE clips. `--samples` gives the
linear overlap in sample frames and zero selects a hard cut. Use `--start` to
place the cut or the start of the overlap in the first clip. Windows and
Linux x64 stream the join and write RF64 when the output exceeds the RIFF
size field. The portable CLI caps buffered output at 64 MiB.

`wav-resample` converts integer PCM WAVE to a requested sample rate with antialiasing. Windows and Linux x64 stream fixed blocks. The portable CLI caps buffered output at 64 MiB.

The package includes the DMIV and codec dependency license notices. `BUILD.json` identifies the target and source revisions. Match the archive against the SHA-256 provided with the bundles.
