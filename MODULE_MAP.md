# DMIV module map

| Path | Responsibility |
| --- | --- |
| `dmiv/__init__.tg` | Public import `dmiv` |
| `dmiv/_probe.tg` | WAVE and ISO BMFF metadata parsing |
| `cli/main.tg` | Command dispatch, JSON and diagnostics |
| 	ests/probe.tg | Public API fixtures and malformed-input checks |
| 	ests/cli_smoke.py | Native CLI contract and Unicode filename checks |

The CLI imports the core. The core uses the DaoMai `fs` built-in for local file input. No external package is required.
