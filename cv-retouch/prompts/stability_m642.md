# M6.4.2 - Multiscale face recovery and independent evaluation

Preserve completed M6.4.1 candidates pixel for pixel. Run the original pipeline
first. Only retry geometry and mask exclusions. Use a dedicated local face
detector at multiple scales and orientations, followed by independent GPU
landmarks and local semantic parsing. Reject ambiguous detections, unsupported
poses and unsafe masks. Do not infer occlusion merely from a missed detection.

Restore native coordinates, preserve transparency, eyes, lips, hair and clipping
guards, retain the 14-level limit and log decisions. Never branch by filename.
Keep all originals and historical rounds read-only. Run through changzhao.run.

Compare the same 32 hashes with M6.4.1. Freeze the worker before processing a
disjoint set of at least 10 previously unused album images. Report the groups
separately, verify decoded outputs and replay, inspect recovered masks, and
provide an offline human annotation sheet with occlusion and aesthetic labels.
Keep all labels blank until reviewed. No automatic promotion or generative edits.
