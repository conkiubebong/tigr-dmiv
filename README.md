# Tigr DMIV

DaoMai Image & Video is an independently developed multimedia toolkit written in Tigr. The `dmiv` CLI and Tigr library share container inspection and unfragmented MP4 layout operations.

## Build and use

Use DaoMai 0.2.5 or newer. From the checkout, run:

```sh
daomai run --path . cli/main.tg -- probe sample.mp4
mkdir -p out
daomai build --release --path . cli/main.tg -o out/dmiv
./out/dmiv faststart sample.mp4 web.mp4
daomai run --path . tests/probe.tg
python3 tests/cli_smoke.py out/dmiv
python3 tests/faststart_smoke.py out/dmiv
python3 tests/faststart_ffmpeg.py out/dmiv /path/to/ffmpeg
```

On Windows, create `out/` and use `out/dmiv.exe` for the build output and smoke-test argument. The CLI writes JSON to stdout and errors to stderr. It returns 0 for success, 1 for rejected media or a missing path, and 2 for an invalid command. A lower-level read failure may exit with the DaoMai runtime status.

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

The implementation handles unfragmented MP4 with local URL data references and supported sample-table boxes. Fragmented, encrypted, external-reference and unsupported metadata layouts raise `ValueError`. Relocation that requires promoting a 32-bit offset table to 64 bits also raises `ValueError`. The CLI reads and rewrites a whole file in memory. Output uses the DaoMai file writer, so an I/O failure during publication can leave a partial output.

## License

Use the code under MIT or Apache-2.0, at your option. See [LICENSE-MIT](LICENSE-MIT), [LICENSE-APACHE](LICENSE-APACHE) and [TRADEMARKS.md](TRADEMARKS.md).
