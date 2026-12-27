# M6.6.3 — Gentle relief for under-eye and nasolabial shadows

Develop an opt-in local portrait tool in cv-retouch. Reduce the appearance of
a tired under-eye area and harsh fold shadows while keeping the subject's
expression, eyelid contour, lower lid roll, makeup, cheek volume and pores.
Work on illumination only. Do not change anatomy or claim to diagnose a mark.

## Processing

- Start from an audited M6.6.1 balanced plan. Reconstruct from the original
  pixels, frozen subject, upright geometry, skin weights and recorded shift.
  Keep separate controls for the under-eye and nasolabial areas. Do not import
  any M6.6.2 spot decisions. Use the restricted runner and fresh projects.
- Follow each lower eyelid and the cheek side of the nose-to-mouth path.
  Exclude the eyelid roll, nostrils, lip corners, hard locks, existing spot
  suggestions, fine lines and sharp lighting boundaries. Disable ambiguous
  regions and respect asymmetric lighting. Use only editable skin as evidence.
- Require a measured soft depression relative to nearby lit skin. Preserve
  gradual directional light, bright regions and deep cast shadows. Avoid halos,
  flattening and repeated lifting. Use one smooth positive luminance increment
  with three monotonic strengths. Preserve channel differences, alpha and
  orientation. Cap the additional lift at 7 and total channel movement at 14.
- Keep old trials and defaults intact. Do not write preferences or final images.

## Acceptance

Test soft hollows, broad linear light, a preserved lid ridge, a protected
crease, steep shadows, colored makeup, invalid geometry, independent controls,
rotation and replay. Run on the same 48 records, report exclusions and zero
changes separately, and verify a real single-face run. Independently decode
the full-size trials. Compare each result to the same balanced baseline and
check all pixels outside the requested region. Report correction coverage and
fine texture alongside native crop comparisons. Show the strongest changes,
document limitations in Chinese and run the complete regression suite.
