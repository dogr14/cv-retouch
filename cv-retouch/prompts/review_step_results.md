# Review desk | Step results on the left stage

Refine the existing local portrait review desk in `cv-retouch` without changing any image pipeline, backend output schema, saved notebooks, project database or confirmed revisions.

## Right panel: only the adjusted result

Inside a notebook run, each step currently renders paired "调整前" and "调整后" images for both the full frame and the native crop. Remove the paired before/after presentation from the review panel:

- Show only the adjusted result image for each step: one full view and one local crop where available. Do not render the matching "调整前" image or its label.
- Keep the baseline image when a cell only has a base view; label it as the base, not as "调整前".
- For candidate comparison cells, keep each candidate's adjusted result and omit its before image. Do not change the stored output names or contents returned by the backend, so historical `.ipynb` files and existing tests remain valid.
- Preserve the existing non-image summary, metrics, diagnostics and download actions.

## Click a result to inspect it on the left

Clicking a result image in the right-hand notebook panel should display that exact result on the left photo stage instead of opening the modal dialog.

- The left stage becomes a read-only image viewer for the selected result. Keep wheel zoom, drag pan, fit view, and keyboard/fullscreen behavior working against the result image's own dimensions.
- If the notebook is open as a single-column document, switch to the existing split layout so the result can be seen on the left while the step list stays visible on the right.
- Show a clear result label (cell name plus "调整后" / "调整后 · 局部" or base label) and a "返回照片" control on the stage.
- Clicking another result replaces the preview. Returning to the photo, selecting another photo, closing the active document or switching the active document exits the preview and restores the previous photo view.
- While previewing, mask painting/editing is disabled and no mask, selection, layer, draft or confirmed revision may be changed. Existing unsaved brush state must survive entering and leaving the preview.
- Keep the connection between document rendering and the photo stage explicit (pass callbacks into the documents module) rather than relying on duplicated DOM lookups or hidden shared state.

## Export the selected result as the final image

- Add an "导出结果图" action to the left result bar while a step result is being previewed.
- Download the exact selected result image (including candidate and local crop variants) as a local file with a descriptive filename derived from the photo, run, and result name. Do not convert it to a different pipeline revision or write to the photo pipeline.
- Exporting must not alter the photo, masks, selections, layers, drafts, confirmed revisions, or the stored run record.

## Delete an Agent run record

- Every non-live row in the left "Agent 运行记录" tree gets an explicit delete action. Live runs (queued, running, stopping) cannot be deleted until stopped or finished.
- Ask for confirmation in the existing dialog before deleting. After deletion remove the run from the persistent run database, prune its unreferenced evidence payloads, remove its archived notebook file, close any open notebook tab for that run, exit a preview from that run, and refresh the tree.
- Keep already exported final images under "导出成片", the photo pipeline, masks, selections, and other runs untouched.
- Add a backend delete action on the existing runs API and keep cancellation/submission behavior unchanged.

## Verification

- Existing notebook outputs still contain the same `before*` / `after*` image entries and pass the Python tests.
- Historical notebooks with paired images display only the adjusted side, while baseline cells still show their base image.
- Clicking a full result and a crop result switches the left stage correctly; "返回照片" restores the original photo, mask tools and zoom/pan state.
- Check the divided layout at desktop and narrow widths, with no console errors and no changes to project files from previewing.
- Deleting a completed run removes its list row, database record, evidence payloads, archive file and open tab; deleting a live run is rejected; shared evidence used by another run remains readable; exported files and other runs stay intact.
- Clicking a result and using "导出结果图" downloads that exact image without mutating project state.
