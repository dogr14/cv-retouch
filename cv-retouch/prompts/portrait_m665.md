# M6.6.5 — Even skin color in existing portrait light

Develop an opt-in, local color correction for the audited M6.6.4 balanced
portrait. Work from a verified full-resolution baseline. Treat a healthier
appearance as a question for the photographer to judge at native scale.

## Photographic intent

- Soften small uneven red and yellow patches relative to surrounding skin of
  the same person in similar light. Preserve the person's overall complexion,
  makeup, broad blush, lighting gradients and contrast. Avoid whitening,
  generic skin targets, global desaturation, face reshaping and extra smoothing.
- Estimate color on supported skin only. Use the face scale, a local reference
  and a measure of confidence. Reduce or skip the edit at borders, in mixed
  lighting, on isolated noise and where there is too little evidence.
- Carry forward all hard locks. Exclude eyes, folds, lip and nose guards,
  spot cues, hair, jewelry, glints, deep shadows, strong makeup, other people
  and non-opaque pixels from both sampling and editing. Do not merge the
  separate M6.6.2 manual spot selections.

## Processing and evidence

1. Use the existing restricted runner. Support single input with optional
   subject selection and a verified M6.6.4 project. Use DirectML for new model
   inference. Preserve all prior images, project state and preferences.
2. Keep three ordered strengths from a common correction plan. Bound the
   incremental channel change to 6 codes and the total change from the source
   to 14 codes. Preserve encoded luma within one code, avoid clipping and
   keep the alpha channel unchanged. Skip redundant full-size images.
3. Save the plan, provenance, actual changed-pixel counts and a comparison
   at a useful viewing scale. Verify the saved PNGs independently, including
   protected regions and the area outside the crop. Replay a changed case.
4. Test flat and graduated complexions, red and yellow defects, broad blush,
   texture, mixed light, makeup, small faces, alpha, changed protected colors,
   missing support, invalid evidence and ordered strengths.
5. Compare a real single-photo run with the batch. Report unchanged cases,
   skipped records, local chroma and luma changes, and visible limitations.
   Run the regression suite. Document reproducible commands and observations
   in Chinese. Keep the trial separate from default processing.
