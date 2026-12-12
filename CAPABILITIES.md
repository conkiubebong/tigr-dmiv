# DMIV capability matrix

This table records implemented behavior and the evidence required to expand each claim.

| Capability | Current implementation | Verification |
| --- | --- | --- |
| Probe RIFF/WAVE | Audio track and sample rate. Duration for basic PCM and IEEE float | Public API fixtures and native CLI on Windows x64, Linux x64, and physical Android ARM64 and ARMv7 |
| Probe MP4/MOV metadata | ISO BMFF media handler, track time scale and duration | Public API fixtures and native CLI on Windows x64, Linux x64, and physical Android ARM64 and ARMv7 |
| Relocate an MP4 movie box | Unfragmented self-contained MP4, `stco` and `co64`, including multiple `mdat` boxes | Native layout tests on Windows x64, Linux x64, and physical Android ARM64 and ARMv7. FFmpeg packet time-base, timestamp and SHA-256 comparison on Linux x64 |
| Stream MP4 fast-start output | Seekable input, 1 MiB copy buffer plus metadata, exclusive destination publication | Windows x64 and Linux x64 block-boundary and concurrent publication tests. FFmpeg packet comparison and end-to-end benchmark on Linux x64 |
| General demux and mux | Pending | Per-container packet payload, time-base, sample order and duration comparison |
| Baseline JPEG decode | Tigr JPEG companion library with SOF0 Huffman decoding, Gray8 and RGB8 output, restarts and component scans. Progressive frame inspection. DMIV CLI wiring is pending | 51 Pillow-reference images, 149 malformed inputs and a pixel-budget test on both Windows/Linux x64 and both macOS architectures. Selected cases on a physical Android device match on ARM64 and ARMv7. [Codec repository](https://github.com/conkiubebong/tigr-jpeg/tree/bef12d032a55629d5cc91dd69e851b0e46e0cc1d) |
| Other codec encode and decode | Pending DMIV integration and per-profile validation | Per-profile conformance and equivalently configured quality and speed checks |
| Audio/video filters and subtitle processing | Pending DMIV integration | Exact or tolerance-based cases plus end-to-end CLI checks |
| Capture, streaming and playback | Pending | Protocol interoperability, sustained throughput, latency and dropped-frame runs |
| Editorial and VFX operations | Pending | Timeline interchange, color and alpha correctness, rendered-output comparisons |
| Portable release packages | Pending | Exact packaged executables tested per supported host and CPU, with contents and SHA-256 verified |

See [the README](README.md) for commands and the supported MP4 limits.
