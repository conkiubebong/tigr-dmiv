# Library API

Import public symbols from `dmiv`. Every function takes a borrowed `list[int]` of octets (except `probe_file`, which takes a path). Invalid or unsupported input raises `ValueError`.

## Probing

- `probe_bytes(data)` inspects octets. Invalid or unsupported container structure raises `ValueError`.
- `probe_file(path)` loads the whole local file and calls the same parser.
- `MediaInfo` has `container`, `size_bytes` and `tracks`. JPEG and PNG results also carry `width`, `height`, `components`, `sample_depth` and, for JPEG, `frame_marker`.
- `MediaTrack` has `kind`, `timescale` and `duration_ticks` (-1 means unknown).

See [Probing media](probe.md).

## Still images

- `decode_image(data, max_pixels=16777216)` decodes a baseline JPEG into a `JpegImage`.
- `decode_png_image(data, max_pixels=16777216)` decodes the default PNG raster into a `PngImage` (`bpp`, `sample_depth`, `pixels`).

See [Still images](images.md).

## MP4 and MOV

- `mp4_faststart(data)` returns a new list with `moov` before the first `mdat`.
- `mp4_track_packets(data, track_index=0, max_packets=1000000)` returns an `Mp4PacketIndex` of `Mp4SampleDescription` and `Mp4Packet` records.
- `mp4_avc_annexb(data, track_index=0)` returns an Annex B elementary stream.
- `mp4_avc_y4m(data, track, fps_num, fps_den=1, max_output=67108864)` returns owned YUV4MPEG2 for a supported AVC track.
- `h264_annexb_y4m(data, fps_num, fps_den=1, max_output=67108864)` returns the same format from Annex B H.264. Both APIs write pictures in display order at the requested constant frame rate.

See [MP4 and MOV](mp4.md).

## Audio

- `mp4_alac_to_wave(data, track_index=0, max_output=67108864) -> list[int]`
  returns an owned PCM RIFF WAVE byte list from a local MP4, M4A or MOV
  ALAC track. The track index is zero-based and the budget includes the
  header and any pad byte. See [ALAC audio](audio.md#alac-in-mp4-and-mov).

- `aiff_to_wave(data, max_output=67108864) -> list[int]` returns owned PCM
  WAVE from AIFF or supported AIFF-C. The budget includes the RIFF or RF64
  header and the pad byte. It raises `ValueError` for invalid input,
  unsupported compression or a result larger than the budget. See [AIFF
  and AIFF-C](audio.md#aiff-and-aiff-c) for the accepted formats.

- `ms_adpcm_to_wave(data, max_output=67108864)` decodes Microsoft ADPCM WAVE to PCM16 WAVE.
- `wave_to_ms_adpcm(data, block_size=1024, max_output=67108864)` encodes mono or stereo PCM16 WAVE. Both functions take complete byte lists and return owned WAVE byte lists. [Microsoft ADPCM](audio.md#microsoft-adpcm-in-wave)
- `ima_adpcm_to_wave(data, max_output=67108864)` decodes 2- through 5-bit
  IMA ADPCM from a complete RIFF or RF64 WAVE byte list. It returns a new
  interleaved PCM16LE WAVE byte list. Count the header in the output budget.
  The input list can be reused. See [Audio](audio.md) for block and metadata
  rules.
