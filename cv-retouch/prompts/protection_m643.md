# M6.4.3 - Individual face selection and fine portrait protection

Build a local, reversible CV trial in cv-retouch. Keep originals, prior jobs,
preferences and final selections read-only. Use the restricted changzhao.run
worker and verified DirectML inference. Do not synthesize people or edit by name.

1. Use GPU YuNet proposals across orientations. Consolidate duplicates, show
   numbered subjects and support explicit per-face selection in separate rounds.
   Abstain on ambiguous automatic selection. Never edit another detected face.
2. Reuse the installed 478-landmark model on aligned native crops. Validate
   geometry, presence and correspondence. Save landmarks and separate region
   masks for brows, eyelids, irises, nose, lips and face boundary.
3. Combine local semantic parsing with fine detail guards for strands, eyeliner,
   face paint, decorative marks and specular accessories. Report heuristic
   evidence separately from semantic predictions. Use a common hard lock and
   soft skin weights. Preserve alpha, avoid new clipping, limit channel delta to 14.
4. Produce native crops, protection overlays, enlarged differences, subject and
   mask diagnostics. Independently decode saved output and check protected pixels.
   Report technical metrics, never infer aesthetic approval. Leave human ratings blank.
5. Compare all 44 prior inputs by digest, retaining the original group distinction.
   Report gains and losses, exercise explicit subject selection, replay a candidate,
   run regression tests and visually inspect high-risk examples. Do not optimize
   for candidate count at the expense of face identity or protection.
