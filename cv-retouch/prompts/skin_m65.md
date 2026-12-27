# M6.5 - Adaptive skin retouching with verifiable face protection

Build a local CV trial within cv-retouch. Preserve originals, older jobs, preference
data and final selections. Use changzhao.run with restricted writes. All model
inference must use the existing verified DirectML path. No regeneration, warps,
source-name tuning or automatic promotion.

1. Reuse the exact M6.4.3 face selection, pose, ROI and hard protection masks.
   Keep prior skips and nonselected subjects safe. Support new single images.
2. Detect possible small transient blemishes and uneven tone by scale and local
   evidence. Treat spots as ambiguous. Protect paint, strong marks and edges.
3. Use landmark-guided local dodge and burn on supported skin below the eyes
   and beside nasolabial folds. Keep facial structure, hair, eyes and lips intact.
4. Adapt frequency separation to texture and face scale. Retain fine detail,
   feather inside the allowed mask, preserve alpha, prevent new clipping and
   bound channel deltas to 14. Provide light, balanced and strong candidates.
5. Audit decoded pixels independently. Check support, protected areas, replay
   equality, texture and tone changes. Compare to M6.4.3 on the same inputs.
   Include an offline side-by-side review with native zoom and blank human
   ratings. Distinguish measured changes from aesthetic judgments.
6. Validate on the previous 44 automatic inputs and four explicit selections,
   separating skipped images. Run regression tests, inspect real examples and
   document limitations. Keep technical errors distinct from exclusions.
