# M6.6.4 — Natural facial dodge and burn

Develop a local, opt-in portrait trial in cv-retouch. Bring out the existing
light on the upper cheeks, forehead and chin, with a gradual transition into
the outer and lower cheeks. Preserve the shape and character of the face.
Avoid a strip of white paint on the nose, dark contour lines, symmetric
hotspots, crushed shadows and an overall exposure shift.

## Photographic and engineering decisions

1. Use a verified M6.6.3 trial as the fixed balanced baseline. Rebuild its
   pixels from original data and the frozen M6.6.1 and M6.6.3 fields. Verify the
   decoded hashes and handle unchanged rounds that saved no new portrait.
   Keep spot selections separate. Run in fresh projects via the restricted
   runner with DirectML for new face inference.
2. Measure broad illumination from supported skin in face-relative coordinates.
   Respect camera roll and directional light. Use anatomical landmarks to
   place soft guides, and let measured light control the strength and sign.
   Prefer a subtle result on flat lighting. Attenuate uncertain or poorly
   supported regions. Never mirror a highlight onto the shadow side.
3. Respect every existing hard lock, including the bridge and tip of the nose.
   Work only on eligible adjacent planes. Protect the under-eye and fold
   treatment, lips, hair, other faces, strong makeup, spot cues, deep shadows,
   edges, glints and transparency. Preserve geometry, pores and RGB channel
   differences. Smooth correction fields only. Keep a common signed plan for
   light, balanced and strong, with an absolute 8-code incremental limit and
   a 14-code total limit. No new clipping or sign flips across strengths.
4. Save the signed plan, evidence and strength-specific counts. Provide
   before/after images at a useful face scale, a signed visualization of
   changes, and full-size PNGs for changed results only. Preserve defaults,
   original files, earlier trials and human preferences.

## Evidence required

- Test frontal, lateral and reversed lighting, rotated faces, missing support,
  hard locks and altered locked colors, alpha, colored makeup, small faces,
  clipped inputs, low texture, strength ordering and exact replay.
- Exercise the previous 48 records and a real single-photo workflow. Check
  decoded pixels against the fixed balanced baseline, including every pixel
  outside the crop and all protection masks. Report affected faces, dodge
  and burn separately, mean drift, fine detail and unchanged or skipped cases.
- Inspect high-impact and weak examples. Distinguish engineering evidence
  from human taste. Run the regression suite and document actual results,
  failure cases, controls and reproducible commands in Chinese.
