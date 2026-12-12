# PNG source snapshots

DMIV embeds the PNG decoder and its dependencies to keep the portable toolkit buildable with one module search path.

| Snapshot | Files used |
| --- | --- |
| [tigr-image 928d3c9](https://github.com/conkiubebong/tigr-image/tree/928d3c9f49e202fe22e2ce60c16c799d9d2e9c73) | `image/__init__.tg` |
| [tigr-deflate 370103c](https://github.com/conkiubebong/tigr-deflate/tree/370103c2c3a0adc5defe0c34cf6c9822c4edc126) | `deflate/__init__.tg` |
| [tigr-checksums 04c3acb](https://github.com/conkiubebong/tigr-checksums/tree/04c3acb5c1f5052e9f1bd4ab3bccde6d6132c95c) | `checksums/adler32.tg` and `checksums/crc32.tg` |
| [tigr-bytesutil a9eb8a5](https://github.com/conkiubebong/tigr-bytesutil/tree/a9eb8a50ddaf53f6c7e695125a80c425408540a6) | `bytes_utils/encoding/hex.tg` |

Source placement and the four relative imports in the decoder and inflater are DMIV adaptations. Each snapshot retains its corresponding license notices in `licenses/`, including the zlib attribution distributed with Tigr Deflate. Changes to the reusable implementations belong in their upstream repositories.
