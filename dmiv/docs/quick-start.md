# Quick start

## Run the CLI from source

From a checkout of the repository, with DaoMai on the path:

```sh
daomai run --path . cli/main.tg -- probe sample.mp4
```

`cli/main.tg` is the portable entry point. It loads whole files into memory. See [Building, testing and packaging](developers/build.md) for the streaming native builds.

Other commands, each documented in the [command line reference](cli.md):

```sh
daomai run --path . cli/main.tg -- image-decode photo.jpg photo.ppm
daomai run --path . cli/main.tg -- packets movie.mp4 0
daomai run --path . cli/main.tg -- avc-extract movie.mp4 0 video.h264
daomai run --path . cli/main.tg -- faststart sample.mp4 web.mp4
```

## Use the library

Put the checkout (or the complete `dmiv/` directory) on the import path and import public symbols from `dmiv`:

```python
from dmiv import MediaInfo, probe_bytes

wave: list[int] = [
    82, 73, 70, 70, 40, 0, 0, 0, 87, 65, 86, 69,
    102, 109, 116, 32, 16, 0, 0, 0, 1, 0, 1, 0, 64, 31, 0, 0,
    128, 62, 0, 0, 2, 0, 16, 0, 100, 97, 116, 97, 4, 0, 0, 0, 0, 0, 1, 0
]
info: MediaInfo = probe_bytes(wave)
print(info.container)               # wave
print(info.tracks[0].timescale)     # 8000
print(info.tracks[0].duration_ticks)  # 2
```

This is the same fixture used by `tests/probe.tg`. Inputs are lists of integer octets. See the [library API](library.md) for the other entry points.