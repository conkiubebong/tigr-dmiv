# Running portable DMIV

Extract the entire bundle. Open a terminal in the extracted directory and use `./dmiv` on Unix or `.\dmiv.exe` in PowerShell. You can also invoke the executable by its full path from another directory.

```sh
./dmiv --help
./dmiv probe photo.jpg
./dmiv image-decode photo.jpg photo.ppm
./dmiv faststart movie.mp4 movie-web.mp4
```

Use a new destination for export. Image decoding produces binary PGM for grayscale and PPM for color JPEG, preserving decoded samples. See the [project README](https://github.com/conkiubebong/tigr-dmiv/blob/main/README.md) for the supported profiles and I/O behavior.

The package includes the DMIV and Tigr JPEG license notices. `BUILD.json` identifies the target and source revisions. Match the archive against the SHA-256 provided with the bundles.
