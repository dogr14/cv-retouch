# M6.9 — Bring portrait trials into the Jingxu workbench

Build a complete, opt-in portrait workflow inside the existing local CV Retouch workbench. A photographer should be able to import a photograph, choose the person, run a trial, judge the result, make a small correction and deliver a set of approved photographs without opening a terminal. Keep the operator interface in Chinese.

## Start from the current photograph

- Respect the active workspace, photo revision and source digest. Reuse the existing import flow and let the photographer inspect the numbered subjects. Allow a safe automatic choice and an explicit subject. Never guess when the selection is ambiguous.
- Offer an adaptive M6.8 trial and a fixed M6.7 recipe. Run the existing protected pipeline asynchronously. Show progress, why a row was skipped and how to retry. Keep the original visible on failure or an unchanged result. Prevent a late response from appearing on another photograph.
- Use the established DirectML path for inference and the restricted runner for pixel edits. Keep all prior locks, including alpha, other people, fine detail and makeup. Preserve the original files and every earlier revision.

## Let the photographer judge and refine

- Put the original and the candidate in the same view with synchronized zoom and pan, a fit view and a native-pixel inspection option. Show which person was processed. Allow comparison with earlier versions.
- Show the actual contribution of each stage, the selected strength and the reasoning or skip message. Support reviewing intermediate results. Allow changing individual strengths and spatially limiting or backing off an edit. Rebuild a separate version and recheck its pixels, including the boundary of the local adjustment.
- Keep identity, expression, highlights, directional shadows and natural texture intact. Keep neck color matching and individual blemish corrections subject to their own per-photo consent. Never carry those approvals, coordinates, source paths or masks into a reusable recipe.

## Confirm and deliver

- Make confirmation explicit. Keep trial, accepted and exported states distinguishable and recoverable after reopening a workspace. Support returning to a previous version or the untouched source. Save only the six validated strengths when the photographer asks to save a recipe.
- Use existing project history and export records. Let the photographer review a list of approved versions, select multiple photographs and explicitly export those exact versions. Revalidate each item before publication. Report failures per photo without silently substituting another version. Keep the files and records of earlier exports intact.
- Preserve the current manual editor and its export path. Keep unconfirmed work out of preferences and delivery. Do not change the photographer's real project data while testing.

## Prove the workflow

1. Test invalid input, workspace isolation, stale responses and versions, tampered evidence, overlaps with protected pixels, unchanged and skipped results, repeat trials, rollback and approval boundaries.
2. Exercise real data in an isolated workspace. Inspect 017 for an unchanged result, 025 and 035 for stronger finishing, 026 for fingers near the neck and 029 for makeup under directional light. Compare the measured decisions and decoded output with the M6.8 baseline. Verify fixed mode and recipe reuse as well.
3. Drive the browser through import, selection, trial, zoom, refinement, history, explicit confirmation and batch export. Use disposable test fixtures for approvals and delivery. Verify the downloaded pixels, export history and recovery after reopening. Check narrow screens and the desktop editor.
4. Run the full test suite and the local server diagnostic. Document the launch steps, evidence, limits and remaining photographic decisions in Chinese. Keep generated assets, personal preferences and photo data out of Git.
