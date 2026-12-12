# Tigr DMIV

DaoMai Image & Video is an independently developed multimedia toolkit written in Tigr. The `dmiv` CLI and Tigr library share container inspection and unfragmented MP4 layout operations.

## Build and use

Use DaoMai 0.2.5 or newer. From the checkout, run:

```sh
daomai run --path . cli/main.tg -- probe sample.mp4
mkdir -p out
daomai build --release --strict --path . cli/linux.tg -o out/dmiv
./out/dmiv faststart sample.mp4 web.mp4
daomai run --path . tests/probe.tg
python3 tests/cli_smoke.py out/dmiv
python3 tests/faststart_smoke.py out/dmiv --streaming
python3 tests/faststart_ffmpeg.py out/dmiv /path/to/ffmpeg
```

For Windows x64, create `out/` and build `cli/windows.tg` with `-o out/dmiv.exe`. Run the smoke tests with that executable. The CLI writes JSON to stdout and errors to stderr. It returns 0 for success, 1 for rejected media or a missing path, and 2 for an invalid command. A lower-level read failure may exit with the DaoMai runtime status.

For Android ARM64 and ARMv7, build the portable entry point `cli/main.tg` with `--target android-arm64` or `--target android-armv7`. Use a DaoMai build from Tigr commit `5b61942` or newer for the ARM buffer operations. Both Android ABIs pass the probe and MP4 fast-start smoke tests on a physical device. The portable entry point also cross-builds for both macOS targets.

The [Native CLI workflow](.github/workflows/native-cli.yml) builds all six binaries from a pinned Tigr revision and runs the CLI and fast-start smoke tests on Windows x64, Linux x64, and both macOS hosts. The workflow artifacts include SHA-256 checksums and licenses.

## Public API

Use `from dmiv import MediaInfo, MediaTrack, probe_bytes, probe_file`. Build with the checkout on the import path or place the `dmiv/` directory in the consumer's `modules/` directory.

- `probe_bytes(data)` inspects a borrowed list of octets. Invalid or unsupported container structure raises `ValueError`.
- `probe_file(path)` loads the whole local file and calls the same parser. Large production inputs need a future seekable reader.
- `MediaInfo` contains `container`, `size_bytes` and `tracks`.
- `MediaTrack` contains `kind`, `timescale` and `duration_ticks`. A duration of -1 represents an unknown duration and is reported as JSON null.

The preview inspects RIFF/WAVE and the ISO BMFF structures used by MP4/MOV. WAVE duration is derived for basic PCM and IEEE float. ISO BMFF reports media-clock duration from track headers. The preview does not verify compressed media samples, edit lists or fragment durations. See the [capability matrix](CAPABILITIES.md) for supported operations and verification.

The parser follows the public [RIFF description](https://learn.microsoft.com/en-us/windows/win32/xaudio2/resource-interchange-file-format--riff-) and [QuickTime file format documentation](https://developer.apple.com/documentation/quicktime-file-format/quicktime_movie_files). DMIV does not include or link FFmpeg code.

## MP4 fast-start

`mp4_faststart(data)` returns a new octet list and leaves its input unchanged. It moves `moov` before the first `mdat`, repairs 32-bit and 64-bit chunk offsets to local media, and keeps sample data unchanged. A supported file already in that order is copied byte-for-byte. The CLI command requires a new output path.

The implementation handles unfragmented MP4 with local URL data references and supported sample-table boxes. Fragmented, encrypted, external-reference and unsupported metadata layouts raise `ValueError`. Relocation that requires promoting a 32-bit offset table to 64 bits also raises `ValueError`. The Windows x64 and Linux x64 CLI entry points read the movie metadata and copy media through one 1 MiB I/O buffer. They write a temporary sibling and publish the result without replacing an existing target. Linux publication requires a destination filesystem that supports hard links. The source must stay stable during processing. The portable `cli/main.tg` uses whole-file I/O and the DaoMai file writer, which can leave a partial output after a write error.

## License

Use the code under MIT or Apache-2.0, at your option. See [LICENSE-MIT](LICENSE-MIT), [LICENSE-APACHE](LICENSE-APACHE) and [TRADEMARKS.md](TRADEMARKS.md).
