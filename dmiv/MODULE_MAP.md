# DMIV module map

| Path | Responsibility |
| --- | --- |
| `dmiv/__init__.tg` | Public import `dmiv` |
| `dmiv/_bmff.tg` | Shared ISO BMFF bounds, media spans and local sample descriptions |
| `dmiv/_probe.tg` | JPEG, PNG, GIF, TIFF, BMP, AIFF, WAVE, FLAC, Ogg Opus, ISO BMFF and Matroska/WebM metadata dispatch |
| `dmiv/_aiff.tg`, `dmiv/_aiff_stream.tg` | AIFF and AIFF-C chunk bounds, integer PCM and G.711 conversion, and bounded native file I/O |
| `dmiv/_alac_bits.tg`, `dmiv/_alac_predict.tg`, `dmiv/_alac_frames.tg` | ALAC cookie validation, Rice residuals, adaptive prediction and PCM plane reconstruction |
| `dmiv/_alac_wave.tg`, `dmiv/_alac_stream.tg` | MP4/MOV ALAC track selection and buffered or paged WAVE output |
| `dmiv/_flac_meta.tg` | Native FLAC metadata and STREAMINFO shared with the Matroska remux path |
| `dmiv/_flac_bits.tg`, `dmiv/_flac_frames.tg` | FLAC frame integrity, predictors, residuals and sample reconstruction |
| `dmiv/_flac_wave.tg`, `dmiv/_flac_stream.tg` | FLAC decoding to buffered or blockwise PCM WAVE |
| `dmiv/_flac_encode.tg`, `dmiv/_flac_encode_stream.tg` | Buffered and paged PCM WAVE to FLAC encoding and output |
| `dmiv/_flac_encode_bits.tg`, `dmiv/_flac_encode_predict.tg` | FLAC bit packing, checksums, fixed predictors and partitioned Rice selection |
| `dmiv/_wave_resample.tg`, `dmiv/_resample_filter.tg` | Integer PCM sample clocks, windowed-sinc coefficients, FIR convolution and WAVE output |
| `dmiv/_resample_stream.tg` | Seekable PCM loading and block publication |
| `dmiv/_pcm_wave.tg`, `dmiv/_wave_input.tg` | Shared PCM layout and RIFF/RF64 header writing, bounded PCM format and chunk parsing |
| `dmiv/_ms_adpcm.tg`, `dmiv/_ms_wave.tg`, `dmiv/_ms_stream.tg` | Microsoft ADPCM blocks, WAVE APIs and bounded CLI conversion |
| `dmiv/_ima_adpcm.tg` | DVI IMA state transitions and byte-list block decoding |
| `dmiv/_ima_wave.tg`, `dmiv/_ima_stream.tg` | IMA ADPCM WAVE validation, frame trimming, and bounded native decoding |
| `dmiv/_g711.tg` | A-law and μ-law quantization, reconstruction and reusable packed buffers |
| `dmiv/_g711_wave.tg`, `dmiv/_g711_stream.tg` | G.711 WAVE validation, bounded conversion and paged native I/O |
| `dmiv/_wav_transition.tg`, `dmiv/_wave_stream.tg` | PCM cut and overlap planning, native RF64 probe and buffered or packed crossfade kernels |
| `dmiv/_raw_mkv_format.tg`, `dmiv/_raw_mkv_mux.tg`, `dmiv/_raw_mkv_stream.tg` | Raw Y4M and PCM Matroska track mapping, rational packet clocks, cues and buffered or paged output |
| `dmiv/_ebml.tg` | EBML integers, bounded element headers and exact binary clock conversion |
| `dmiv/_media_input.tg`, `dmiv/_media_stream.tg` | In-memory and seekable paged octet access shared by container readers |
| `dmiv/_ts_packets.tg`, `dmiv/_ts_psi.tg` | Transport framing, continuity, PSI assembly and program maps |
| `dmiv/_ts_pes.tg`, `dmiv/_ts_stream.tg` | PES headers and 90 kHz clocks, elementary payload export and native paged I/O |
| `dmiv/_mp4_ts_format.tg`, `dmiv/_ts_mux.tg` | MP4 track timing, Annex B video framing, ADTS assembly and decode-order TS remux |
| `dmiv/_ts_mux_packet.tg`, `dmiv/_ts_mux_stream.tg` | MPEG-TS signaling, continuity, timestamps, PES assembly and native buffered output |
| `dmiv/_hls_vod.tg` | Closed-IDR and AAC segment planning, HLS byte-range playlists and buffered package API |
| `dmiv/_ts_mp4.tg`, `dmiv/_ts_mp4_payload.tg` | Program selection, PES assembly, 33-bit clock unwrapping and portable PES storage for MP4 output |
| `dmiv/_ts_mp4_codecs.tg`, `dmiv/_ts_hevc_mp4.tg` | Annex B and ADTS conversion, AVC and HEVC parameter sets and AAC configuration |
| `dmiv/_mp4_write.tg`, `dmiv/_ts_mp4_stream.tg` | Conventional MP4 sample tables and edit lists, packed native PES parsing, and paged input and output |
| `dmiv/_matroska.tg`, `dmiv/_matroska_tracks.tg` | First Segment metadata, track entries and public container APIs |
| `dmiv/_matroska_blocks.tg`, `dmiv/_matroska_stream.tg` | Matroska frame spans, lacing, presentation timing and native paged input |
| `dmiv/_ebml_write.tg`, `dmiv/_matroska_write.tg` | EBML element serialization and Matroska tracks, blocks and cues |
| `dmiv/_mkv_mux.tg`, `dmiv/_mkv_timeline.tg`, `dmiv/_mp4_aac.tg` | MP4-to-Matroska sequencing, edit lists and AAC configuration |
| `dmiv/_ogg.tg`, `dmiv/_ogg_opus.tg`, `dmiv/_opus_clock.tg` | CRC-checked Ogg pages, Opus packet framing, metadata and playback clock |
| `dmiv/_ogg_opus_mkv.tg`, `dmiv/_ogg_opus_stream.tg` | Ogg Opus stream copy to Matroska using buffered or seekable I/O |
| `dmiv/_mkv_audio.tg`, `dmiv/_mp4_audio.tg`, `dmiv/_mp4_opus.tg` | Audio sample entries, FLAC metadata, and Opus packet timing and edits |
| `dmiv/_mkv_video.tg` | AVC, HEVC, VP9, AV1 and ProRes track definitions, codec configuration and Video metadata |
| `dmiv/_av1.tg` | AV1 OBU framing, configuration and sequence parsing, and seek-point validation |
| `dmiv/_vendor/gif/` | Tigr Image GIF encoder, decoder, logical-screen compositing and LZW |
| `dmiv/_vendor/png/_encoder.tg` | Tigr Image static PNG encoding with adaptive filters and Adam7 |
| `dmiv/_search.tg`, `dmiv/_screencap.tg` | Grayscale conversion, exact and thresholded find, and Android raw raster import |
| `dmiv/_detections.tg`, `cli/_match_cli.tg` | Named correlation search, drawing and JSON output |
| `dmiv/_vendor/vision/image/` | Tigr Vision template matching kernels |
| `dmiv/_composite.tg` | Mixed-layout image compositing with sample depth preservation |
| `dmiv/_transforms.tg` | Format-independent crop and area resize for packed still-image rasters |
| `dmiv/_vendor/pixels/` | Tigr Pixels interleaved crop and area kernels |
| `dmiv/_vendor/bmp/` | Tigr Image BMP probe, pixel decoding and encoding |
| `dmiv/_vendor/tiff/` | Tigr Image TIFF and BigTIFF directory and raster decoding |
| `dmiv/_pnm.tg` | Binary PGM or PPM parsing and bounded JPEG encoding |
| `dmiv/_image.tg` | Still-image decoding entry points and Netpbm headers |
| `dmiv/_vendor/jpeg/` | Pinned Tigr JPEG codec and adjacent license notices |
| `dmiv/_vendor/png/` | Pinned PNG decoder and DEFLATE, checksum and hex dependencies |
| `dmiv/_faststart.tg` | MP4 movie box relocation and chunk offset repair |
| `dmiv/_mp4.tg`, `dmiv/_mp4_tables.tg`, `dmiv/_mp4_fragments.tg` | Local packet indexing, chunk and fragment runs, shared fragment defaults and per-track media clocks |
| `dmiv/_mp4_packets.tg` | MP4 packet and description types shared by static and fragmented indexing |
| `dmiv/_avc.tg` | AVC configuration records and Annex B framing |
| `dmiv/_h264_frames.tg`, `dmiv/_h264_stream.tg` | Annex B and AVC decode orchestration, cropped YUV4MPEG2 output and bounded native writing |
| `dmiv/_h264_encode.tg`, `dmiv/_h264_encode_bits.tg` | Lossless AVC sequence syntax, PCM macroblocks, zero-motion skips and Annex B packing |
| `dmiv/_h264_encode_stream.tg` | Bounded source and reference pages and native block output for AVC |
| `dmiv/_y4m_edit.tg` | YUV4MPEG2 headers, frame-range selection, planar crop and vertical flip |
| `dmiv/_y4m_transition.tg`, `dmiv/_y4m_blend.tg` | Two-clip overlap timing, cuts, directional wipes and portable dissolves |
| `dmiv/_y4m_transition_stream.tg` | Bounded native I/O, packed sample blending and straight-alpha dissolves |
| `dmiv/_y4m_output.tg`, `dmiv/_y4m_stream.tg` | Buffered and block-based YUV4MPEG2 output used by the editor and AVC decoder |
| `dmiv/_vendor/h264/` | Tigr H.264 decoder snapshot |
| `dmiv/_stream.tg` | Seekable metadata and bounded payload copy for fast-start, AVC extraction and Matroska remux |
| `cli/_dispatch.tg` | Command parsing, dispatch, help and probe output |
| `cli/main.tg` | Portable CLI with whole-file I/O |
| `cli/linux.tg`, `cli/windows.tg` | Streaming CLI entry points |
| `cli/platform/linux.tg`, `cli/platform/windows.tg` | Seekable file handles, synchronous block I/O and exclusive publication |
| `cli/platform/_bmp.tg` | Bounded header probing and BGR/BGRX raster export |
| `cli/platform/_pnm.tg` | Bounded PGM, PPM and PAM output for the desktop writers |
| `cli/platform/_gray_resize.tg` | Packed row-pair averaging and buffered Gray8 and Gray16 Netpbm resizing |
| `packaging/bundle.py` | Portable archives, identity and checksum verification |
| `tests/probe.tg` | Public API fixtures for metadata and malformed files |
| `tests/alac_api.tg`, `tests/alac_smoke.py` | ALAC PCM parity, malformed packets, budgets and repeated decode lifetimes |
| `tests/aiff_api.tg`, `tests/aiff_smoke.py` | AIFF metadata, PCM and G.711 payloads, budget, RF64, lifetime, and FFmpeg checks |
| `tests/cli_smoke.py` | Native CLI contract and Unicode filename checks |
| `tests/jpeg_smoke.py` | Baseline and progressive JPEG probe, PNM sample bytes, limits and concurrent publication |
| `tests/jpeg_encode_smoke.py` | PNM import, JPEG sampling, decoded pixels and exclusive publication |
| `tests/png_smoke.py` | PNG probe, 8-bit and 16-bit export, palette, transparency, Adam7 and limits |
| `tests/gif_smoke.py` | GIF probe, frame selection, disposal, timing and PAM export |
| `tests/gif_encode_smoke.py` | Netpbm import, GIF encoding, alpha transitions and exclusive publication |
| `tests/png_encode_smoke.py` | PNG chunk, raster, external decoder and exclusive publication checks |
| `tests/composite_smoke.py` | Signed layer positioning, alpha arithmetic, decoder inputs and destination checks |
| `tests/transform_smoke.py` | Crop and area resize across codecs, alpha, bit depths and atomic output |
| `tests/bmp_smoke.py` | Whole-file and streaming BMP export, transform integration and exclusive output |
| `tests/tiff_smoke.py` | TIFF page selection, Deflate predictor, orientation, 16-bit samples and exclusive publication |
| `tests/faststart_smoke.py` | Binary layout, rejection, block boundaries and concurrent publication |
| `tests/mpegts_smoke.py`, `tests/mpegts_api.tg` | MPEG-TS and M2TS framing, split headers, clocks, output budgets, FFmpeg and FFprobe comparisons |
| `tests/remux_ts_smoke.py` | MPEG-TS remux framing, selected sample clocks, AAC and video parity, sparse offsets and publication |
| `tests/remux_mp4_smoke.py`, `tests/remux_mp4_api.tg` | TS-to-MP4 clock wrap, sample tables, decoder parity, budgets and publication |
| `tests/y4m_transition_smoke.py`, `tests/y4m_transition_api.tg` | Transition placement, sample and alpha oracles, FFmpeg parity, budgets and publication |
| `tests/wav_transition_smoke.py`, `tests/wav_transition_api.tg` | Exact PCM arithmetic, RF64 metadata, sample alignment, budgets and publication |
| `tests/hls_vod_smoke.py`, `tests/hls_api.tg` | HLS byte ranges, program clocks, playback, output budgets and native publication |
| `tests/faststart_ffmpeg.py` | External packet, time-base and timestamp comparison |
| `tests/mp4_packets_smoke.py`, `tests/mp4_avc_smoke.py` | Packet spans, tables, AVC framing and malformed input checks |
| `tests/h264_decode_ffmpeg.py` | FFmpeg frame oracle for Annex B, MP4 and MOV decode plus publication tests |
| `tests/h264_encode_smoke.py`, `tests/h264_encode_api.tg` | Lossless AVC round trips, frame timing, cropped edges, syntax, budgets and publication |
| `tests/flac_decode_smoke.py`, `tests/flac_decode_api.tg` | Lossless PCM, bit depths, block coding, speaker masks, integrity, byte budgets and publication |
| `tests/y4m_edit_smoke.py`, `tests/y4m_edit_api.tg` | Independent planar oracle, FFmpeg filter comparison, metadata, output budget, large offsets and publication |
| `tests/mp4_packets_ffmpeg.py` | External packet clocks, payload hashes and exact decoded frames |
| `tests/mp4_fragments_smoke.py`, `tests/mp4_fragments_ffprobe.py` | Fragment defaults, absolute and relative addressing, signed clocks, sparse offsets, malformed inputs and independent packet and decode checks |
| `tests/ogg_opus_api.tg`, `tests/ogg_opus_smoke.py` | Ogg Opus API lifetime, FFprobe packet hashes, FFmpeg PCM, invalid media and native output publication |
| `tests/matroska_smoke.py`, `tests/matroska_ffprobe.py` | Matroska/WebM fixtures, sparse offsets and independent FFprobe comparisons |
| `tests/matroska_api.tg` | Borrowed input, packet limits and public fields |
| `tests/remux_mkv_smoke.py`, `tests/remux_mkv_ffprobe.py` | Stream-copy structure, large offsets, publication, packet hashes and decoded samples |
| `tests/raw_mkv_smoke.py`, `tests/raw_mkv_api.tg` | Raw A/V payloads, PCM width and speaker metadata, cue offsets, FFmpeg seeking and public output budgets |

The CLI imports the core. FFmpeg is used by a comparison test.
