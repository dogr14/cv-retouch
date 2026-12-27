# M6.6.1 — Adaptive skin strength for small faces

Improve the opt-in M6.6 portrait experiment in cv-retouch. Review the M6.6
report first. On some small faces the coarse structure detector weakens the
correction on neighboring quiet skin. Restore gentle, even shadow relief there.
Keep pores, makeup, stray hair, cheek shape and the original direction of light.

## Method

- Recompute the original M6.5.1 and protected M6.6 plans from the same upright
  input. Reuse verified subject IDs, eye spacing, skin weights and exclusions.
  Never apply an edit to a previously rendered portrait.
- Estimate where M6.6 suppressed a useful adjustment. Use local skin evidence,
  face scale and the measured deficit to blend smoothly between these two
  plans. Limit recovery to well-supported, low-contrast skin. Respect fine
  lines, color-only transitions, highlights and protected edges. Never apply
  a global gain, force a target complexion or tune by source filename.
- Leave spot decisions, geometry, color differences, transparency and locked
  pixels unchanged. Use a single bounded signed plan for all three levels.
  No correction may exceed M6.5.1 or reverse direction. Preserve the existing
  no-clipping and 14-code limits. Save the recovery map and diagnostics.
- Use the restricted worker and fresh projects. Run inference on DirectML only.
  Preserve historical scripts, outputs, ratings and defaults. No new UI.

## Evidence

1. Exercise synthetic quiet skin next to a boundary, narrow lines, color-only
   edges, gradients, weak support, flat fields, noise, rotations and large
   faces. Check same-level bounds after rounding and deterministic replay.
2. Repeat the same 48 records and a real single-subject run. Independently
   check decoded output against both baselines. Preserve M6.6 changes exactly
   on high-contrast pixels under the existing 3-by-3 audit. Verify a measurable
   recovery on quiet skin for small faces without increasing artificial detail.
3. Report per-face and pooled results, including photo10 subject 2, unchanged
   cases and skipped records. Use a fixed small-face reporting group with eye
   spacing below 100 pixels. Inspect matched native crops including the biggest
   changes and document limitations. Do not infer aesthetic approval.
4. Run the regression suite and document the opt-in CLI and results in Chinese.
