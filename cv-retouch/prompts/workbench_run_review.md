# Mirror Sequence | Photo editing and Agent run review

Design a desktop-first, Simplified Chinese interface for the existing local portrait editor in cv-retouch. A photographer should be able to find the first step that damaged a face, inspect the exact settings and retry from there without losing the previous result.

## Organize around the current task

Keep one selected photo and preserve zoom, pan, unsaved brush strokes and the selected run across three views.

- 精修 — Give the photograph most of the window. Keep the left rail limited to photos. Put the active tool and its controls in the right inspector. Show brush settings only while painting. Show mask thumbnails only inside the mask picker.
- 运行记录 — Open the latest run for the current photo. Use a compact run switcher with date, operation and status. Put the ordered step list on the left, the selected Notebook cell and its evidence in the center, and optional diagnostics on the right. Open a failed run at the first failed step. Keep successful earlier results accessible.
- 对比 — Lock zoom and pan across before/after crops. Offer previous step, original and another run as explicit references. Only pair compatible cells. Mark missing or stale references.

Use the existing charcoal palette and mint accent. Keep one primary action per view. Reserve space for the Agent indicator in the header so it cannot cover brush sliders or Save. Preserve its live count, app icons and hover details. Collapse side panels on narrow screens. Support keyboard navigation, visible focus and text labels for status.

## Preserve a self-contained run record

Archive each background run as one project-local .ipynb file after completion, failure, cancellation or interruption recovery. Reuse the existing timeline evidence and cell IDs. Include the photo binding, revision, run ID, plan, terminal status, per-cell parameters, elapsed time, cache reuse, available inline previews and checks. Distinguish skipped cells from executed cells. Surface sanitized errors. Never fabricate results for missing steps. Keep JSON cells read-only and do not execute imported code.

Make the archive readable offline without the project database. Publish atomically, preserve earlier runs, and retain the database record if writing fails. Keep full-size image export explicit. Avoid embedding full-resolution source photos or private chat logs.

## Acceptance walkthrough

At 1440 × 900 and 1280 × 720, open a portrait, paint a selection, inspect a failed run, compare the last good crop, then return to the same unsaved selection. Retry from the affected step and verify both records remain available. Close the browser during a run and verify the archive exists afterward. Inspect it offline, including a cached step and a cancelled run. Validate that the Agent indicator never overlaps an editing control.
