# DMIV module map

| Path | Responsibility |
| --- | --- |
| `dmiv/__init__.tg` | Public import `dmiv` |
| `dmiv/_bmff.tg` | Shared ISO BMFF box bounds and big-endian decoding |
| `dmiv/_probe.tg` | JPEG, WAVE and ISO BMFF metadata parsing |
| `dmiv/_image.tg` | Still-image decoding entry point and PNM framing |
| `dmiv/_vendor/jpeg/` | Pinned Tigr JPEG codec and adjacent license notices |
| `dmiv/_faststart.tg` | MP4 movie box relocation and chunk offset repair |
| `dmiv/_stream.tg` | Seekable layout reader and bounded file copy |
| `cli/_dispatch.tg` | Command parsing, dispatch, help and probe output |
| `cli/main.tg` | Portable CLI with whole-file I/O |
| `cli/linux.tg`, `cli/windows.tg` | Streaming CLI entry points |
| `cli/platform/linux.tg`, `cli/platform/windows.tg` | Seekable file handles, synchronous block I/O and exclusive publication |
| `cli/platform/_pnm.tg` | Bounded PGM and PPM output for the desktop writers |
| `packaging/bundle.py` | Portable archives, identity and checksum verification |
| `tests/probe.tg` | Public API fixtures for metadata and malformed files |
| `tests/cli_smoke.py` | Native CLI contract and Unicode filename checks |
| `tests/jpeg_smoke.py` | JPEG probe, PNM sample bytes, limits and concurrent publication |
| `tests/faststart_smoke.py` | Binary layout, rejection, block boundaries and concurrent publication |
| `tests/faststart_ffmpeg.py` | External packet, time-base and timestamp comparison |

The CLI imports the core. FFmpeg is used by a comparison test.
