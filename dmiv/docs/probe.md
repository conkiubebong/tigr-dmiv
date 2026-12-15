# Probing media

```sh
dmiv probe movie.mp4
```

The command prints one JSON object. `container` names the format, `size_bytes` is the input size, and `tracks` lists `kind`, `timescale` and `duration_ticks`. A duration of -1 in the library (unknown) is printed as JSON `null`.

For JPEG and PNG, `tracks` is empty and the object gains an `image` object with `width`, `height`, `components` and `sample_depth`. JPEG also reports `frame_marker`.

- **WAVE**: audio track and sample rate. Duration is derived for basic PCM and IEEE float.
- **MP4 and MOV (ISO BMFF)**: media handler, track time scale and media-clock duration from track headers. The reported duration omits edit-list effects and fragment durations.
- **JPEG**: frame header width, height, component count, precision and frame marker. A zero height means the height is deferred in the bitstream.
- **PNG**: IHDR width, height, encoded channel count and bit depth. The signature and IHDR are validated without decoding pixels. An indexed PNG has one encoded channel and `sample_depth` is the palette index width.

From the library, use `probe_bytes(data)` or `probe_file(path)`; see the [library API](library.md). Related: [capability matrix](capabilities.md).