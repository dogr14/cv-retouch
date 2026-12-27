# M6.6.2 — Local spot and color refinement

Build an opt-in, non-generative portrait experiment in cv-retouch. Keep the
M6.6.1 balanced portrait fixed while comparing three local strengths. A small
mark is visual evidence, never a diagnosis. Preserve identity and makeup.

## Retouching brief

- Recover gentle local light and skin color on compact dull or reddish patches.
  Follow directional light across the cheek and keep natural pore texture.
  Avoid flat fills, repeated texture, rings, bright specks and gray patches.
- Inspect the original at face-relative scales. Revisit unresolved M6.6.1
  points and look for subtle warm color anomalies even with little luminance
  contrast. Reject unsupported neighborhoods, deep marks, vivid paint,
  glints, line-like shadows and obvious edges. Report ambiguous marks for
  inspection. Never infer a person's intent from a detector score.
- Estimate a robust surrounding surface, exclude the center, and adjust only
  the smooth residual. Bound luminance and chromatic changes separately.
  Keep all three signed corrections monotonic after rounding, respect the
  original 14-code budget, keep alpha exact and avoid new clipping.
- Generate review crops only by default. Require explicit round, local IDs and
  strength for a full-size trial. Revalidate the exact source, subject, frozen
  baseline, protected support and preview pixels. Never apply an older ballot,
  double-correct an automatically treated spot or reuse a mask on another face.
  Preserve originals, past projects, preferences, final selections and defaults.

## Evidence

Use fresh projects and the restricted local runner. Recheck the audited
M6.6.1 cohort, record skips, distinguish old and new detections and examine
native or clearly labeled zoomed comparisons. Test sloping light, pores,
isoluminant redness, muted brown marks, difficult negatives, rotated RGBA,
conflicting edits, bad IDs, digest changes and exact replay. Exercise full-size
selection on synthetic data without creating a human vote. Report guard
violations separately from aesthetic findings. Run all unit tests and document
the CLI, thresholds, results, false-positive risks and limitations in Chinese.
