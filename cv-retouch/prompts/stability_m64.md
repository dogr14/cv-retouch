# M6.4 - Conservative portrait retouching across photographs

Extend the M6.3 skin proof into a reusable local trial. Work only inside cv-retouch.
Keep originals, earlier rounds and final selections intact. Use changzhao.run and the
existing GPU pipeline. Never regenerate a subject or branch on file identity.

1. Reject unreliable geometry, weak or ambiguous masks and unsafe output. Record a
   reason for every skip. Keep runtime failures distinct from photographic exclusions.
2. Protect hair, clothing, background, facial features, edges and transparency with
   semantic and geometric exclusions. Bound actual pixel changes and avoid clipping.
3. Run the six M6.3 photographs and additional available portraits in a fresh job.
   Independently compare decoded outputs with inputs and saved allowed regions.
   Replay one candidate and check pixel equality. Test rejection paths.
4. Produce review crops and a per-image summary. Compare with M6.3 and explain
   coverage loss, untested conditions and remaining human review. Never auto-promote.
