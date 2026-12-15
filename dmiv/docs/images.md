# Still images

```sh
dmiv image-decode photo.jpg photo.ppm
dmiv image-decode transparent.png transparent.pam
```

The output extension is not interpreted. The format follows the decoded raster: binary PGM for grayscale, PPM for color, and PAM for PNG rasters with alpha. Decoded sample values are preserved. The output path must not exist.

## JPEG

Accepts eight-bit baseline sequential JPEG with a default pixel budget of 16,777,216. Progressive JPEG frame inspection is available through [`probe`](probe.md); progressive raster decoding is not implemented. The decoder is a pinned source snapshot of Tigr JPEG (see `dmiv/_vendor/README.md`).

## PNG

Exports retain 8-bit and 16-bit values (big-endian bytes per 16-bit sample), expand indexed color and sub-byte grayscale, and handle Adam7 interlace. For APNG the default PNG image is exported. Color profiles are not applied and metadata is not transferred.

## Library

```python
from dmiv import decode_image, decode_png_image
```

- `decode_image(data, max_pixels=16777216)` returns a `JpegImage` whose `pixels` are tightly packed Gray8 or RGB8 octets in row order.
- `decode_png_image(data, max_pixels=16777216)` returns a `PngImage` whose `pixels` are tightly packed Gray, Gray+Alpha, RGB or RGBA octets in row order. `bpp` is bytes per pixel and `sample_depth` is 8 or 16.

A malformed image, unsupported coding mode, or nonpositive or exceeded pixel budget raises `ValueError`.

## I/O behavior

The Windows x64 and Linux x64 entry points publish the finished file from a temporary sibling without replacing an existing destination. Linux publication requires a filesystem that supports hard links. The portable entry point checks the destination before writing; an I/O failure can leave a partial file and concurrent writers need separate destinations.

References: [PNG specification](https://www.w3.org/TR/2025/REC-png-3-20250624/), [Netpbm PAM](https://netpbm.sourceforge.net/doc/pam.html).