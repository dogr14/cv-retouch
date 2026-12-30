# M6.6.6 — Luminous skin, directional light and face-to-neck harmony

Build an opt-in photographic finishing pass for CV Retouch. Start from the
audited M6.6.5 balanced portrait, including the unchanged fallback. Give
the photographer a visible choice between subtle, balanced and editorial
finishes. Keep the light believable at normal viewing size and at 100%.

## Photographic direction

- Read broad light on this person's skin. Open dull midtones, retain shadow
  depth and bring out existing soft highlights. Roll off bright skin before
  it clips. Preserve the direction of light, the subject's own complexion,
  pores, fine hair, makeup, facial geometry and identity.
- Use only supported facial skin for edits. Respect all prior locks, spot
  cues, eye and fold reserves, transparency and other people. Smooth the
  adjustment field, never the portrait. Avoid hard edges and bright islands.
- Use visible neck skin as a read-only color reference. Check anatomical
  position, semantic agreement across two crops, opacity, support, texture,
  chroma and comparable exposure. Never mistake a global body-skin score
  for a neck. If evidence is weak or conflicting, leave color alone and
  explain why. Avoid transferring shadow color or a different illuminant.
- Limit any face-to-neck adjustment to a small fraction of a credible
  difference. Do not whiten the face or recolor the neck, clothing or scene.
  Distinguish lighting improvements from chroma changes in the report.

## Delivery and checks

Use the existing restricted runner and DirectML for model inference. Support
one new photograph with optional subject selection, and a verified M6.6.5
project. Freeze the baseline, guard evidence and correction fields. Preserve
the original, prior projects, default settings, final exports and preferences.

Provide three ordered strengths with a bounded per-channel step and a total
change of at most 14 codes from the original. Check actual PNG pixels,
including crop boundaries, transparency, clipping, texture and protected
zones. Produce face-scale comparisons, native crops, and neck sample
overlays that a reviewer can inspect. Verify replay and single/batch parity.

Test flat light, side light, bright skin, dark complexions, makeup, masked
colors, thin or hidden necks, mixed lighting, roll, other people and alpha.
Run the regression suite and document the outcome and failure cases in
Chinese. Report which real subjects support neck matching and which do not.
Treat small numerical improvements as evidence for review, not proof of taste.
