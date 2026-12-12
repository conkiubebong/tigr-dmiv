# DMIV module map

| Path | Responsibility |
| --- | --- |
| `dmiv/__init__.tg` | Public import `dmiv` |
| `dmiv/_bmff.tg` | Shared ISO BMFF box bounds and big-endian decoding |
| `dmiv/_probe.tg` | WAVE and ISO BMFF metadata parsing |
| `dmiv/_faststart.tg` | MP4 movie box relocation and chunk offset repair |
| `cli/main.tg` | Command dispatch, local I/O, JSON and diagnostics |
| `tests/probe.tg` | Public API fixtures for metadata and malformed files |
| `tests/cli_smoke.py` | Native CLI contract and Unicode filename checks |
| `tests/faststart_smoke.py` | Binary layout, rejection and byte-preservation checks |
| `tests/faststart_ffmpeg.py` | External packet, time-base and timestamp comparison |

The CLI imports the core. The core uses the DaoMai `fs` built-in for file probing. FFmpeg is used by a comparison test.
