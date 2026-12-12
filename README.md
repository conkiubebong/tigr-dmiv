# Tigr DMIV

DaoMai Image & Video is an independently developed multimedia toolkit written in Tigr. The CLI and library share PNG and JPEG decoding, media inspection and unfragmented MP4 layout operations.

## Build and use

The native build workflow uses DaoMai 0.2.6 built from Tigr commit `5b61942`. From the checkout, run:

```sh
daomai run --path . cli/main.tg -- probe sample.mp4
mkdir -p out
daomai build --release --strict --path . cli/linux.tg -o out/dmiv
./out/dmiv faststart sample.mp4 web.mp4
./out/dmiv probe photo.jpg
./out/dmiv image-decode photo.jpg photo.ppm
./out/dmiv image-decode transparent.png transparent.pam
daomai run --path . tests/probe.tg
python3 tests/cli_smoke.py out/dmiv
python3 tests/jpeg_smoke.py out/dmiv --exclusive
python3 tests/png_smoke.py out/dmiv
python3 tests/faststart_smoke.py out/dmiv --streaming
python3 tests/faststart_ffmpeg.py out/dmiv /path/to/ffmpeg
```

For Windows x64, create `out/` and build `cli/windows.tg` with `-o out/dmiv.exe`. Run the smoke tests with that executable. The probe command writes JSON to stdout. Diagnostics go to stderr. The CLI returns 0 for success, 1 for rejected media or a missing path, and 2 for an invalid command. A lower-level I/O failure may exit with the DaoMai runtime status.

For Android and macOS, build the portable entry point `cli/main.tg` with `--release --strict --path .` and one of `--target android-arm64`, `--target android-armv7`, `--target macos-arm64` or `--target macos-x64`. ARM builds need the buffer operations in Tigr `5b61942` or a later compiler build.

The [Native CLI workflow](.github/workflows/native-cli.yml) packages all six targets from a pinned Tigr revision. It publishes a Windows ZIP and tar.gz archives for Linux, both macOS targets, and both Android targets as workflow artifacts. The bundle set includes SHA-256 checksums, and each archive includes build identity and license notices. The desktop jobs run the CLI, JPEG, PNG and fast-start smoke tests using the verified, extracted executable.

## Public API

Use `from dmiv import MediaInfo, MediaTrack, JpegImage, PngImage, probe_bytes, probe_file, decode_image, decode_png_image`. Build with the checkout on the import path or place the complete `dmiv/` directory in the consumer's `modules/` directory.

- `probe_bytes(data)` inspects a borrowed list of octets. Invalid or unsupported container structure raises `ValueError`.
- `probe_file(path)` loads the whole local file and calls the same parser. Large production inputs need a future seekable reader.
- `MediaInfo` contains `container`, `size_bytes` and `tracks`. For images, `tracks` is empty. JPEG contributes its width, height, component count, precision and frame marker. PNG contributes its IHDR width, height, encoded channel count and bit depth. An indexed PNG has one encoded channel and `sample_depth` represents the palette index width. A zero JPEG height means the height is deferred in the bitstream.
- `MediaTrack` contains `kind`, `timescale` and `duration_ticks`. A duration of -1 represents an unknown duration and is reported as JSON null.
- `decode_image(data, max_pixels=16777216)` decodes a baseline JPEG into a `JpegImage`. Its `pixels` are tightly packed Gray8 or RGB8 octets in row order. A malformed image, unsupported coding mode or exceeded pixel budget raises `ValueError`.
- `decode_png_image(data, max_pixels=16777216)` decodes the default PNG raster into a `PngImage`. Its `pixels` are tightly packed Gray, Gray+Alpha, RGB or RGBA octets in row order. `bpp` is bytes per pixel. `sample_depth` is 8 or 16, with big-endian bytes for each 16-bit sample. Invalid data or a nonpositive or exceeded pixel budget raises `ValueError`.

WAVE duration is derived for basic PCM and IEEE float. ISO BMFF reports media-clock duration from track headers. Reported track duration omits edit-list effects and fragment durations. JPEG and PNG probe output contains an `image` object with the fields above. PNG probing validates the signature and IHDR without decoding pixels. See the [capability matrix](CAPABILITIES.md) for supported operations and verification.

The parser follows the public [RIFF description](https://learn.microsoft.com/en-us/windows/win32/xaudio2/resource-interchange-file-format--riff-) and [QuickTime file format documentation](https://developer.apple.com/documentation/quicktime-file-format/quicktime_movie_files). DMIV does not include or link FFmpeg code.

## Still-image export

`dmiv image-decode photo.jpg photo.ppm` writes binary PGM for grayscale and PPM for color, preserving decoded sample values. It accepts eight-bit baseline sequential JPEG, with a default pixel budget of 16,777,216. Progressive JPEG frame inspection is available through `probe`; progressive raster decoding remains pending. The decoder is a pinned source snapshot from [Tigr JPEG](dmiv/_vendor/README.md).

`dmiv image-decode transparent.png transparent.pam` writes PAM for PNG rasters with alpha. Opaque gray and RGB rasters produce binary PGM and PPM. Export retains decoded 8-bit and 16-bit values, expands indexed color and sub-byte grayscale, and handles Adam7 interlace. For APNG, this command exports the default PNG image. It preserves sample values without applying color profiles or transferring metadata. [Tigr Image snapshot](dmiv/_vendor/png/README.md) · [PNG specification](https://www.w3.org/TR/2025/REC-png-3-20250624/) · [Netpbm PAM](https://netpbm.sourceforge.net/doc/pam.html)

The Windows x64 and Linux x64 entry points publish the finished file from a temporary sibling without replacing an existing destination. Linux publication requires a filesystem that supports hard links. The portable entry point checks the destination before writing with the DaoMai file writer. An I/O failure can leave a partial file, and concurrent writers need separate destinations.

## MP4 fast-start

`mp4_faststart(data)` returns a new octet list and leaves its input unchanged. It moves `moov` before the first `mdat`, repairs 32-bit and 64-bit chunk offsets to local media, and keeps sample data unchanged. A supported file already in that order is copied byte-for-byte. The CLI command requires a new output path.

The implementation handles unfragmented MP4 with local URL data references and supported sample-table boxes. Fragmented, encrypted, external-reference and unsupported metadata layouts raise `ValueError`. Relocation that requires promoting a 32-bit offset table to 64 bits also raises `ValueError`. The Windows x64 and Linux x64 CLI entry points read the movie metadata and copy media through one 1 MiB I/O buffer. They write a temporary sibling and publish the result without replacing an existing target. Linux publication requires a destination filesystem that supports hard links. The source must stay stable during processing. The portable `cli/main.tg` uses whole-file I/O and the DaoMai file writer, which can leave a partial output after a write error.

## License

Use the code under MIT or Apache-2.0, at your option. See [LICENSE-MIT](LICENSE-MIT), [LICENSE-APACHE](LICENSE-APACHE) and [TRADEMARKS.md](TRADEMARKS.md).
