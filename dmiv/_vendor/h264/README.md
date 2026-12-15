# Tigr H.264 video decoder

The decoder is from [tigr_h264 ade04b4](https://github.com/conkiubebong/tigr_h264/tree/ade04b4aa5c1012aaee16cdbe82868edfda9ff8b/h264). This snapshot includes the decoder and its dependencies. Its imports resolve directly to the vendored module owners. The decoding logic is unchanged.

Performance update: `decode/inter_prediction.tg` (fused sliding-window luma interpolation) and `decode/deblock.tg` (P_Skip inner edges) carry the tigr_h264 performance commits ed397a4 and 6878c66. The output is bit-identical to the snapshot above.
