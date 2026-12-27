# M6.5.1 - Evidence-based spot review and strength calibration

Improve the M6.5 local portrait trial in cv-retouch. Write a fresh project for
each run. Preserve originals, historical scripts and outputs, identity features,
human preferences and final selections. Use the existing restricted runner and
verified DirectML inference. No generative editing, geometric changes, per-file
heuristics or automatic promotion.

1. Keep the audited subject, upright crop, eye spacing, hard locks, feather and
   skipped cases fixed. Reprocess originals, never stack edits on old candidates.
   Accept a new photo with optional subject ID through the same protected path.
2. Search for compact, locally supported skin irregularities at several scales.
   Distinguish uncertain review suggestions from high-confidence softening.
   Screen for hair shadows, lines, paint, dark marks, jewelry, and mask edges.
   Return coordinates and evidence suitable for human inspection. Test positives
   and hard negatives. Inspect real detections without treating them as labels.
3. Improve visibility on weak results through adaptive, bounded tonal changes.
   Preserve fine detail, color differences, alpha and non-target pixels. Keep
   three monotonic strengths, avoid new clipping, cap channel shifts at 14.
4. Compare to the matching M6.5 level on the same source using decoded pixels,
   shared skin support, fine and mid-band ratios, mean absolute changes, and a
   stated pixel visibility proxy. Independently verify masks and exact replay.
   Report exclusions and errors separately across 44 auto and 4 selected cases.
5. Provide offline zoom, before/after and prior-level comparisons, per-spot
   review and portable human ratings. Validate identities before using labels.
   Count each source once when recommending a default. Leave balanced as the
   provisional default when evidence is missing or ambiguous. Never infer votes
   from image statistics. Save no profile or final without explicit selection.
6. Exercise real single and batch paths, test the offline UI and full regression
   suite, and document reproducible commands, results and known limitations.
