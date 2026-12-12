# PNG source snapshots

DMIV embeds the PNG decoder, encoder and their dependencies to keep the portable toolkit buildable with one module search path.

| Snapshot | Files used |
| --- | --- |
| [tigr-image 928d3c9](https://github.com/conkiubebong/tigr-image/tree/928d3c9f49e202fe22e2ce60c16c799d9d2e9c73) | `image/__init__.tg` |
| [tigr-image 456c667](https://github.com/conkiubebong/tigr-image/tree/456c66793e707dc0ac4d598ebf7c34ced2f225fd) | `image/png_encoder.tg` |
| [tigr-deflate 362e044](https://github.com/conkiubebong/tigr-deflate/tree/362e0440c90763b3632e9eb1c9d5655eb4cf40ec) | `deflate/__init__.tg` and `deflate/deflate_encoder.tg` |
| [tigr-checksums 04c3acb](https://github.com/conkiubebong/tigr-checksums/tree/04c3acb5c1f5052e9f1bd4ab3bccde6d6132c95c) | `checksums/adler32.tg` and `checksums/crc32.tg` |
| [tigr-bytesutil a9eb8a5](https://github.com/conkiubebong/tigr-bytesutil/tree/a9eb8a50ddaf53f6c7e695125a80c425408540a6) | `bytes_utils/encoding/hex.tg` |

Source placement and dependency imports are adapted for the DMIV package. Each snapshot retains its corresponding license notices in `licenses/`, including the zlib attribution distributed with Tigr Deflate. Changes to the reusable implementations belong in their upstream repositories.
