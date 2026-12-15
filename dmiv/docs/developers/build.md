# Building, testing and packaging

## Native CLI builds

```sh
mkdir -p out
daomai build --release --strict --path . cli/linux.tg -o out/dmiv
```

For Windows x64, build `cli/windows.tg` with `-o out/dmiv.exe`. For Android and macOS, build the portable `cli/main.tg` with `--release --strict --path .` and one of `--target android-arm64`, `--target android-armv7`, `--target macos-arm64` or `--target macos-x64`. The executable must be named `dmiv` or `dmiv.exe`, because the argument parser detects its own executable slot by that name.

## Tests

```sh
daomai run --path . tests/probe.tg
python3 tests/cli_smoke.py out/dmiv
python3 tests/jpeg_smoke.py out/dmiv --exclusive
python3 tests/png_smoke.py out/dmiv
python3 tests/mp4_packets_smoke.py out/dmiv --sparse
python3 tests/mp4_avc_smoke.py out/dmiv
python3 tests/avc_frame_smoke.py out/dmiv
python3 tests/faststart_smoke.py out/dmiv --streaming
python3 tests/faststart_ffmpeg.py out/dmiv /path/to/ffmpeg
```

`tests/probe.tg` holds the public API fixtures. The `*_ffmpeg.py` tests (`faststart_ffmpeg.py`, `mp4_packets_ffmpeg.py`, `avc_frame_ffmpeg.py`) compare against an external FFmpeg; DMIV does not include or link FFmpeg code. Tests are not part of the packed module.

## Portable bundles

`.github/workflows/release.yml` builds six targets from a pinned Tigr revision and publishes the verified archives together from the tag. The Tigr module release command detects this workflow and waits for GitHub Actions to publish. `packaging/bundle.py` creates a Windows ZIP and tar.gz archives for the other targets, with build identity, license notices and SHA-256 checksums. See [capability matrix](capabilities.md).
