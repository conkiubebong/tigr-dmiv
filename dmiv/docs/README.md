# DMIV documentation

DMIV (DaoMai Image & Video, module `tigr_dmiv`, import `dmiv`) is an independent multimedia toolkit written in Tigr. The library and the `dmiv` command line tool share the same parsers and decoders.

- [Quick start](quick-start.md): run the CLI from source and call the library.
- [Command line reference](cli.md): every `dmiv` command, arguments, output and exit codes.
- [Library API](library.md): public symbols exported by `dmiv`.
- [Probing media](probe.md): WAVE, ISO BMFF, JPEG and PNG metadata.
- [Still images](images.md): JPEG and PNG decode and Netpbm export.
- [Audio](audio.md) covers AIFF import, IMA and Microsoft ADPCM WAVE and the PCM output contract.
- [Ogg Opus](ogg-opus.md) covers inspecting local Opus recordings and copying their compressed audio to Matroska.
- [MP4 and MOV](mp4.md): fast-start, packet index, AVC extraction and frame decode.
- [Capability matrix](capabilities.md): what is implemented and how it is verified.
- [Building, testing and packaging](developers/build.md): native builds, smoke tests and portable bundles.

Licensing: [LICENSE-MIT](../LICENSE-MIT), [LICENSE-APACHE](../LICENSE-APACHE) and [TRADEMARKS.md](../TRADEMARKS.md). The source layout is in [MODULE_MAP.md](../MODULE_MAP.md).
