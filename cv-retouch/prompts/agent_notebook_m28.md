# M2.8 | Agent review loop and a notebook workspace for portrait editing

## Product intent

Build a local, agent-driven portrait engine with an inspectable editing history. Let the photographer switch among the photograph, structured JSON and a runnable notebook in the same center pane. Support a side-by-side view for reading a cell while looking at its effect. Keep numerical color controls inside the Python tools. Keep existing projects and historical artifacts readable.

## Start with the engine

Read the project README, project boundary rules, M2.5 through M2.7 guides, the current CLI and color service, and the actual generated notebook template. Implement the bounded review loop as an independent Python/CLI capability first. Reuse this capability from a future notebook runner. It must work with the browser closed.

- The external LLM interprets intent, selects scope and constraints, and proposes a small set of reversible plans. The engine evaluates these deterministically. No embedded model, API key or silent network access.
- Pin project, photo ID, recipe digest, revision and exact scope. Inspect the confirmed baseline including enabled layers. Compare candidates against the same baseline with the same masks, limits and measurable target. Include the unchanged baseline as a valid result.
- Generate conservative intensity variants or accept explicit alternatives. Run a bounded sequence of preview, evaluation, scoring and refinement. Disqualify changes to protected areas, alpha or pixels outside scope, failed gates and no-ops. Reject candidates that do not improve the declared objective. Never infer aesthetic superiority from the numeric score.
- Record the inputs, measurements, decision rationale, evidence references and stop reason. Separate metrics from visual judgment. Stop on success, no improvement, stale state, failure or exhausted budget. Keep at most one live recommended draft and clean up only drafts created by this run. Do not evict someone else's draft. Let the existing owner explicitly accept or discard the result. Never commit or export as a side effect of analysis, opening a notebook or Run All.

## Workspace proposal

Reuse src/web/review/explorer.js, the existing canvas, desk.js and the project-scoped loopback service. Open project resources by catalog identity. Add a center tab strip, closable documents, keyboard navigation, optional split panes and distinct editors for photos, JSON and notebooks. Preserve photo pan, zoom, comparison, uncommitted mask strokes, active agent handoff, document scroll, cell focus and unsaved changes when switching tabs. Do not silently rebind a tab to the next photo or revision. Show read-only historical documents as such. Support creating an editable working copy, validating a recipe, showing a diff and sending it for preview. Avoid a second implementation of the color math in the browser.

## Two execution contracts

The eight cells in the existing retouch-session.ipynb template are Markdown evidence, not Python programs. Preserve those files. Render their text, linked artifacts and images in place. Generate a distinct runnable working notebook from the associated frozen recipe and available inputs. Label missing inputs and steps that cannot be reconstructed. Do not pretend that opening saved output executed code.

1. Recommended initial mode: typed CV operations in code cells. Use nbformat 4, stable cell IDs, explicit input dependencies and per-cell metadata for the project runtime. The interpreter accepts only schema-validated tool invocations. Declare the custom runtime honestly. Render Markdown cells, never execute their prose. Include baseline, selections, analysis, candidate previews, review and a final summary. Every operation cell must run independently by resolving prerequisites. Display a meaningful photo, mask, before/after pair, native crop, metrics, or diagnostic below each cell. Split a multi-step plan by rendering each ordered prefix from the same frozen baseline, never by feeding JPEG previews back into the pipeline.
2. Optional trusted Python mode: use a separate, explicitly launched Jupyter kernel for real Python cells. Keep it separate from the existing HTTP process. Do not evaluate Python text in the web server. Distinguish trust, restart, interrupt and execution scope in the UI. No automatic execution of imported notebooks, HTML or JavaScript outputs.

## Execution semantics

Support Run Cell, Shift+Enter, Run to Here, Run All, interrupt, clear output and comparison with previous or baseline. Cache by project, photo, source, recipe, revision, masks, engine versions, ordered dependencies and canonical cell input. Invalidate descendants on edits. Do not display stale or out-of-order responses as fresh. Label cached results, elapsed time and reference versions. Bind outputs to immutable artifacts, keep owner tokens out of notebooks and logs, and bound memory and concurrent image jobs. Preserve alpha and all image guards. Use the existing GPU-only inference policy.

## Verification and deliverables

Test in disposable projects. Demonstrate a browser-free loop with unchanged, rejected and improved candidates, stale-state behavior, cancellation, ownership, and exact export/replay after a separately authorized commit. For the workspace, verify tab switching with dirty masks, JSON validation, historical notebook rendering, individual cells, ordered re-execution, cancellation, cache invalidation, stale results, read-only files, project isolation and adversarial notebook content. Compare decoded native pixels. Provide an English agent contract, Chinese design and usage notes, explicit non-goals and measured limitations. Keep design proposals separate from shipped features.
