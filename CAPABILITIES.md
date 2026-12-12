# DMIV capability matrix

This table records implemented behavior and the evidence required to expand each claim.

| Capability | Current implementation | Verification |
| --- | --- | --- |
| Probe RIFF/WAVE | Audio track and sample rate. Duration for basic PCM and IEEE float | Public API fixtures and native CLI on Windows x64, Linux x64, and physical Android ARM64 and ARMv7 |
| Probe MP4/MOV metadata | ISO BMFF media handler, track time scale and duration | Public API fixtures and native CLI on Windows x64, Linux x64, and physical Android ARM64 and ARMv7 |
| Relocate an MP4 movie box | Unfragmented self-contained MP4, `stco` and `co64`, including multiple `mdat` boxes | Native layout tests on Windows x64, Linux x64, and physical Android ARM64 and ARMv7. FFmpeg packet time-base, timestamp and SHA-256 comparison on Linux x64 |
| Stream MP4 fast-start output | Seekable input, 1 MiB copy buffer plus metadata, exclusive destination publication | Windows x64 and Linux x64 block-boundary and concurrent publication tests. FFmpeg packet comparison and end-to-end benchmark on Linux x64 |
| MP4/MOV demux | Local unfragmented track index with packet spans, DTS, PTS, duration and sync samples. Media clocks before edits | Synthetic sample-table fixtures, Linux sparse `co64` above 4 GiB, and FFmpeg packet clock and hash comparison for AVC/AAC |
| AVC elementary stream export | `avc1` and `avc3` to Annex B. Bounded payload copy on Windows and Linux x64 | Exact NAL framing fixtures and decoded I420 comparison against FFmpeg for Baseline and Main with reordered frames |
| General mux and other demuxers | Pending | Per-container packet payload, time-base, sample order and duration comparison |
| JPEG probe, baseline and progressive decode | `probe` reports the JPEG frame header. `image-decode` writes PGM or PPM from 8-bit Huffman SOF0 or SOF2. Progressive decoding handles spectral selection, successive approximation and restarts | Exact PGM and PPM bytes, progressive refinement, pixel limits, failure handling and exclusive publication. [Codec conformance](https://github.com/conkiubebong/tigr-jpeg/actions/workflows/conformance.yml) |
| PNG probe and default raster decode | IHDR probe and binary PGM, PPM or PAM export. 8-bit and 16-bit samples, palette and transparency expansion, Adam7 interlace and APNG default image | Exact sample comparisons, header-only probe, malformed input rejection, pixel budget and existing-output checks in the portable smoke suite |
| PNG static encode | Lossless grayscale, RGB, gray-alpha and RGBA from 8-bit or 16-bit PGM, PPM and PAM. Adam7 and optional uncompressed blocks | Chunk CRC, zlib integrity and byte-for-byte sample tests. Pillow and FFmpeg comparison plus native CLI destination checks |
| GIF probe and frame decode | GIF87a/GIF89a LZW, interlacing, per-frame transparency, local palettes, disposal and timing. Full RGBA8 animation API, first-frame and indexed PAM export | Source tests compare with Pillow and FFmpeg. Native CLI checks exact PAM bytes, frame delay, loop count, limits and exclusive output |
| GIF encode | GIF89a from indexed rectangles or full Gray8, RGB8 and RGBA8 frames. Binary alpha, palettes, frame delays, disposal, interlacing and loop count. CLI assembles PGM, PPM and PAM rasters | Independent GIF decoding in Pillow and FFmpeg, exact indexed pixels, quantization tests and native CLI output checks |
| TIFF and BigTIFF page decode | Classic TIFF and BigTIFF in either byte order. Strips and tiles, unsigned grayscale, RGB, palette and alpha. Uncompressed, PackBits, LZW and zlib Deflate. CLI exports first or selected page, retaining 16-bit samples | Exact TIFF configuration matrix against tifffile and independent references. Native CLI checks page selection, orientation metadata, big-endian PGM samples and exclusive output |
| JPEG baseline encode | Binary Gray8 PGM or RGB8 PPM to JFIF JPEG through Tigr JPEG. Quality 1–100, grayscale, RGB 4:4:4 and RGB 4:2:0 | Header and pixel checks, malformed PNM, pixel budgets and native destination races. Upstream tests compare decoded pixels, quality tables and sampling with Pillow |
| Image crop | Stored-order rectangle from JPEG, PNG, GIF, TIFF, PGM, PPM and PAM. Selected-row Netpbm copying on Windows and Linux x64 | Exact samples at both depths, Pillow and FFmpeg crops, long headers, byte ranges and exclusive publication |
| Image area downscale | Exact Gray, GrayAlpha, RGB and RGBA8/16 box-area resize, alpha weighting and a direct 2×2 path | Integer reference for both depths, padded rows, noninteger ratios, transparency and in-place operation |
| Image source-over | Positioned 8-bit and 16-bit RGBA compositing, clipping, mixed-depth promotion and grayscale/RGB expansion. Row streaming for same-depth RGBA PAM on Windows and Linux x64 | Exact rational alpha and mixed-depth checks, Pillow and FFmpeg comparison, native destination checks |
| Other codec encode and decode | Pending DMIV integration and per-profile validation | Per-profile conformance and equivalently configured quality and speed checks |
| Audio/video filters and subtitle processing | Pending DMIV integration | Exact or tolerance-based cases plus end-to-end CLI checks |
| Capture, streaming and playback | Pending | Protocol interoperability, sustained throughput, latency and dropped-frame runs |
| Editorial and VFX operations | Pending | Timeline interchange, color and alpha correctness, rendered-output comparisons |
| Portable preview packages | Windows ZIP and five tar.gz bundles with build identity, codec license notices and SHA-256 manifests. Published release tags remain pending. | The native workflow checks all six archives and runs the exact extracted executables on the four desktop targets. Device execution covers the Android ABI bundles. |

See [the README](README.md) for commands and the supported MP4 limits.
