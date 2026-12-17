# Tigr H.264 video decoder

The decoder is from [tigr_h264 ade04b4](https://github.com/conkiubebong/tigr_h264/tree/ade04b4aa5c1012aaee16cdbe82868edfda9ff8b/h264). This snapshot includes the decoder and its dependencies. Its imports resolve directly to the vendored module owners. The decoder includes the zero-motion skip optimization from [tigr_h264 a367db8](https://github.com/conkiubebong/tigr_h264/commit/a367db8e136368730ac9f9ec9810e1fb98f978bd).

Performance update: `decode/inter_prediction.tg` (fused sliding-window luma interpolation) and `decode/deblock.tg` (P_Skip inner edges) carry the tigr_h264 performance commits ed397a4 and 6878c66. [tigr_h264 fdaedf6](https://github.com/conkiubebong/tigr_h264/commit/fdaedf651ef852d66f5164cbc081bf15dfaa3c10) raises the progressive decoder resource limits to support 4K and initializes frame storage in bulk.

DMIV stores each 8-bit reference sample in one byte. The decoder owns a single
allocation for the three plane pools and byte-sized interpolation scratch and
rebuilds its plane addresses when the sequence changes. Residuals, signed
intermediate filter values and motion vectors retain their integer precision.
Deblocking checks only the outer edges of P_Skip macroblocks. It can skip an
entire all-skip picture when its slices use one common reference picture.

The progressive decoder retains short- and long-term references in the same
pool of frame slots. It initializes and modifies reference lists per slice and applies
adaptive marking after reconstruction. Marking supports IDR long-term
assignment, MMCO 1–6, frame-number wrap and sliding-window eviction of
short-term references. Invalid indices, missing pictures, conflicting
multi-slice marking and DPB overflow are reported through the existing decode
error path. [ITU-T H.264 clauses 7.4.3, 8.2.4 and 8.2.5](https://www.itu.int/rec/T-REC-H.264-202408-I/en)

Motion prediction stores the two signed vector components, reference-list
index and frame slot in one record per 4×4 block. Integer prediction uses
fixed-width copies for 8- and 16-byte rows. A coded inter macroblock with no
residual coefficients keeps its prediction without an inverse transform.

CABAC I/P/B parsing uses a nine-bit interval offset and adaptive contexts.
It stores one row of macroblock flags and one row of packed motion
contexts per reference list used by the slice. Direct and unused partitions
contribute zero to the CABAC reference and motion-difference contexts. Both entropy paths share coefficient scaling,
motion compensation, inverse transform and deblocking. I_PCM resets the
arithmetic interval and preserves the probability states. Each P or B slice
selects its probability table with `cabac_init_idc`. The context and
arithmetic tables come from H.264 Tables 9-12–9-21 and 9-44–9-45.
[ITU-T H.264](https://www.itu.int/rec/T-REC-H.264-202408-I/en)

Picture order count follows section 8.2.1 for types 0, 1 and 2. The display
queue pins slots independently of their reference status, so reference
eviction can release a reference while retaining its pending output. The
decoder uses the SPS reorder bound, keeps the zero-delay path when the bound
is zero, and drains at sequence changes and end of input. MMCO 5 starts a
new output epoch. IDR pictures honor the flag to discard prior pending output.

B slices build two lists from picture order count and apply each list's
modifications independently. Direct prediction retains one preferred motion
record per 4×4 block for reference pictures. A picture identity resolves
co-located references after the frame store has reused a slot. The same
interpolation serves P prediction and both B lists. Each slice precomputes
implicit weights and the temporal direct mapping for its active references.
Biprediction uses 384 bytes
of sample scratch, with rounded averaging four samples at a time when the
weights are equal and have no offset. Deblocking matches reference pictures and
their vectors in either list order.
[ITU-T H.264 clauses 8.2.4, 8.4 and 8.7](https://www.itu.int/rec/T-REC-H.264-202408-I/en)

Progressive High Profile accepts SPS and PPS scaling lists. Intra8x8 filters its
reference lines before predicting. Directional rows reuse the samples shared
along the same prediction direction. CAVLC combines four interleaved 4x4
coefficient lists per 8x8 transform, while CABAC reads the single 64-position
block. The inverse transform reuses the luma coefficient workspace. In-loop
deblocking skips luma edges inside an 8x8 transform and retains each CAVLC
count for the neighbouring nC syntax. Scaling-list deltas are decoded in
scan order, and list defaults and inheritance resolve when the active SPS/PPS
pair changes. Derived factors feed the luma and chroma AC and DC paths.
[ITU-T H.264](https://www.itu.int/rec/T-REC-H.264-202408-I/en)
