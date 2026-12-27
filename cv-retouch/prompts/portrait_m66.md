# M6.6 — Natural skin refinement with edge protection

You are developing the local portrait retouching engine in cv-retouch. Improve
the photograph itself. Start with skin smoothing near fine hair, soft facial
contours, makeup boundaries and directional lighting. Keep this experiment
opt-in until a photographer has reviewed matched crops.

## Visual brief

Keep the subject recognizable at full size. Preserve pores, intentional marks,
eyeliner, specular highlights, the cheek's light gradient and the depth of the
nose shadow. Reduce uneven skin tone gently in open skin. Avoid waxy texture,
halos along strands, abrupt mask seams and global whitening. When the evidence
is ambiguous, reduce the correction. Do not erase a spot on a review suggestion.

## Implementation

1. Recompute the M6.5.1 plan from the original upright pixels with the same
   subject, landmarks, eye spacing, feather, exclusions and spot decisions.
   Keep M6.5.2 selections separate. Never stack a new edit on a rendered image.
2. Estimate structure using local gradients at face-relative scales. Separate
   extended, aligned edges from small isotropic texture. Exclude locked pixels
   from all statistics. Feather the attenuation on the editable side. Bound
   each correction by the existing plan, preserve its sign and share one
   continuous plan across light, balanced and strong. Record interpretable
   diagnostics and expose the original plan for comparison.
3. Use the restricted local runner. Keep model inference on DirectML. Preserve
   orientation, alpha, channel differences, all hard locks and other subjects.
   Allow no new clipping, geometry changes or channel movement above 14 codes.
   Keep old scripts, projects, originals, preferences and final images intact.
   Do not add UI, generative editing, file-specific tuning or unrelated features.

## Acceptance

- Test straight and slanted edges, a fine strand, smooth gradients, noisy skin,
  locked inputs, scale changes, weak support and flat fields. Check that the
  new plan reduces intervention on edges while retaining useful correction on
  open skin. Test all three quantized strengths and exact replay.
- Run the protected workflow on real portraits. Pair each output with the same
  M6.5.1 level. Independently check decoded pixels, unchanged guards, strength
  order and the correction bound. Report skipped subjects and excluded cases.
- Use an independent edge measurement on the original. Report edge and quiet
  skin changes separately, plus fine texture retention. Save matched 100%
  crops for visual review. Inspect examples where the versions differ most.
  Treat measurements as engineering checks. Only a human can confirm taste.
- Run the full regression suite and document the command, results, limitations
  and rollback path in Chinese. Leave the default workflow unchanged.
