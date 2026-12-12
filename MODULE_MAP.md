# DMIV module map

| Path | Responsibility |
| --- | --- |
| `dmiv/__init__.tg` | Public import `dmiv` |
| `dmiv/_bmff.tg` | Shared ISO BMFF box bounds and big-endian decoding |
| `dmiv/_probe.tg` | WAVE and ISO BMFF metadata parsing |
| `dmiv/_faststart.tg` | MP4 movie box relocation and chunk offset repair |
| `dmiv/_stream.tg` | Seekable layout reader and bounded file copy |
| `cli/_dispatch.tg` | Command parsing, help and probe output |
| `cli/main.tg` | Portable CLI with whole-file I/O |
| `cli/linux.tg`, `cli/windows.tg`, `cli/_native.tg` | Streaming CLI entry points and dispatch |
| `cli/platform/linux.tg`, `cli/platform/windows.tg` | Seekable file handles, synchronous block I/O and exclusive publication |
| `tests/probe.tg` | Public API fixtures for metadata and malformed files |
| `tests/cli_smoke.py` | Native CLI contract and Unicode filename checks |
| `tests/faststart_smoke.py` | Binary layout, rejection, block boundaries and concurrent publication |
| `tests/faststart_ffmpeg.py` | External packet, time-base and timestamp comparison |

The CLI imports the core. FFmpeg is used by a comparison test.
