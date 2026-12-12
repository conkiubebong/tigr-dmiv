# PNG source snapshots

DMIV embeds the PNG decoder and its dependencies to keep the portable toolkit buildable with one module search path.

| Snapshot | Files used |
| --- | --- |
| [tigr-image 928d3c9](https://github.com/conkiubebong/tigr-image/tree/928d3c9f49e202fe22e2ce60c16c799d9d2e9c73) | `image/__init__.tg` |
| [tigr-deflate 7a3e944](https://github.com/conkiubebong/tigr-deflate/tree/7a3e9440f5da9c35d69b45d7a12b625aeb1f941c) | `deflate/__init__.tg` |
| [tigr-checksums 0b26412](https://github.com/conkiubebong/tigr-checksums/tree/0b264122c1dbe87e2fc9221753dd11c0b4e1be63) | `checksums/adler32.tg` and `checksums/crc32.tg` |
| [tigr-bytesutil a9eb8a5](https://github.com/conkiubebong/tigr-bytesutil/tree/a9eb8a50ddaf53f6c7e695125a80c425408540a6) | `bytes_utils/encoding/hex.tg` |

Source placement and the four relative imports in the decoder and inflater are DMIV adaptations. Each snapshot retains its corresponding license notices in `licenses/`, including the zlib attribution distributed with Tigr Deflate. Changes to the reusable implementations belong in their upstream repositories.
