# M5.0 proposal | Design an Agent API for portrait retouching

Updated preference: prioritize accurate automatic semantic segmentation. Keep a fully automatic path and allow optional manual selections to narrow the target, extend protection or replace an unreliable region. Record provenance per mask and evaluate assisted results separately from fully automatic results.

Act as the software architect for cv-retouch. Design a local Python API that lets an Agent inspect a photo, choose tools, make reversible edits, evaluate the result visually and refine it without asking the user to operate an editor. Assume the user has no retouching experience. Use Blender's inspectable objects, RNA property descriptions and modifier stack as design references. Keep the existing image engine and workbench usable throughout migration.

## Scope and evidence

Return a design document only. Do not implement code, install dependencies, open private photos or change project state. Work within cv-retouch. Read README.md and the relevant guides for layers, Agent perception, Notebook, portrait processing, jaw experiments, cache ownership and portable projects through M4.2. Trace the actual Python and web entry points. Cite repository paths and symbols. Label each capability as implemented, experimental, proposed or unknown.

Start with a trace of one existing edit from Agent request to preview and replay. Identify where state lives, where parameters are validated and which components duplicate work. Compare a thin facade over the current pipeline with a new persistent object graph. Recommend the smallest change that meets the use cases and explain the tradeoffs.

## Proposed contracts

1. Define how an Agent opens a specific project, photo, variant and revision. Give stable references to faces, landmarks, masks, protected regions, modifiers and preview artifacts. Specify coordinate systems, transforms after a warp, stale references and ambiguous face selection.
2. Design a versioned operation registry building on the existing --describe support. Show one complete machine-readable example with parameter types, units, bounds, defaults, required evidence, side effects, availability and structured errors. Explain how Python, CLI, the workbench and a future MCP adapter share it. Keep the first milestone usable without MCP or Photoshop.
3. Specify a reversible edit session. Cover draft creation, modifier ordering, parameter changes, disabling, preview, compare, commit, discard, undo and replay. Explain what happens if a user edits the same photo while the Agent is rendering. Keep originals and historical evidence immutable.
4. Trace one changed parameter through dependency invalidation, cache reuse and rendering. Distinguish frozen inputs from disposable caches. Explain how existing recipes, Notebook runs and .cvproj packages survive upgrades. Keep executable code out of imported projects.
5. Define visual feedback at full-frame and native crop scales. Bind every image, overlay, measurement and error to its source revision and draft. Include a bounded retry policy and an explicit unchanged result when evidence is insufficient.

## Two end-to-end walkthroughs

For each case, show concise proposed Python calls, representative structured responses and the evidence visible to the Agent. Mark illustrative values clearly. Do not present pseudocode as a working API.

**A. Local skin adjustment.** Brighten facial skin while protecting the eyes, lips and hair. Inspect the mask, preview two strengths, compare clipping and texture, discard one candidate and replay the selected result. Use this as the first vertical slice.

**B. Automatic jaw refinement.** The user asks for a slightly slimmer jaw with the same identity. Require no manual selection, contour tracing, brush work or action recording. Separate anatomical landmarks, visible boundaries, occlusion, motion weights and newly exposed pixels. Explain what can be inferred today and what needs new research. Account for the limited coverage and inconsistent results across originals and edited bases in M3.6–M3.8.

Walk through a clear jaw and a jaw obscured by hair or fingers. Show how the Agent checks actual contour displacement against the request, detects collateral distortion and returns an unchanged photo with a reason when necessary. A successful API call or a changed pixel count alone cannot establish a successful edit. Report abstention separately from successful automation.

## Deliverable and acceptance

Include an architecture diagram, a current-to-proposed mapping, example contracts, both walkthroughs and a phased migration plan. For each phase name the affected modules, tests, exit criteria and rollback path. Separate API readiness from model quality. Specify tests for stale revisions, protected pixels, failed detection, deterministic frozen replay, cache eviction, package round trips and preservation of old recipes. Identify where visual review remains necessary and how to measure coverage on unseen photos.

End with the smallest independently testable implementation task and a list of deferred work. Prefer explicit unknowns over invented benchmark results or promises of reliable automatic liquify.
