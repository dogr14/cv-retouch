# M2.5 — Agent-driven portrait color engine

## Development brief

Extend the local portrait engine in cv-retouch so an external LLM agent can inspect a photograph, choose a color correction, try it, evaluate the rendered result and revise the plan. The user should be able to specify a visual outcome without naming a filter, editing JSON or moving a slider.

Keep color controls inside the scripts. Do not add panels, sliders, curve editors, color wheels, browser-side color math or another workbench. Preserve existing UI and historical data. The existing canvas may display a rendered preview through the current handoff. The agent must also be able to run the same workflow without opening a browser. A local service is acceptable where the existing project store requires one. Do not require a new LLM service, API key, GPU backend or internet access.

## Start with the existing engine

Read README.md, docs/agent-workspace-m20.md and the current preview and replay documentation. Trace one edit from src/scripts/local_agent.py through agent_tasks.py, edit_pipeline.py, local_grade.py and style_m14.py. Inspect task_bridge.py, portrait_tools.py, style_curves.py, region_grade.py and portrait_search.py before choosing what to reuse.

Identify how CLI drafts differ from confirmed project revisions. Preserve task ownership, stale-write checks, recipe digests, layer limits, disabled layers, project boundaries and frozen masks. Keep existing short commands working. The short-command parser is not the LLM planner.

## Split the responsibilities

- The external agent interprets intent, chooses a scope, describes what should stay unchanged, selects tools, inspects previews and decides when to stop.
- The Python engine discovers available operations, validates typed arguments, resolves masks, runs deterministic CV, produces evidence and records accepted recipes. Every operation must work without an LLM.
- The workbench remains a place to select, compare, approve and recover edits. Never require a user to operate a new color control.

## Deliver one complete workflow first

Extend the existing CLI and Python API. The following verbs describe required capabilities, not commands that already exist. Reuse existing interfaces when their semantics match. Provide a minimal invocation for each capability and a machine-readable schema.

1. **Describe** available tools, versions, units, bounds, defaults, identity values and compatible scopes. Generate the description from the validators used by the renderer.
2. **Inspect** the current visible composition and requested region. Return project, photo, recipe digest, revision, mask coverage, luminance percentiles, per-channel clipping and relevant color statistics. Distinguish missing evidence from zero measurements. Include a review image or a local artifact reference.
3. **Preview** an ordered plan against a fixed baseline. Produce a draft ID, before/after views, a native-resolution crop and measured changes. Preview must not advance project history. Replacing a candidate must start from the same baseline unless the agent explicitly requests composition.
4. **Evaluate** the actual candidate. Report changes outside the effective mask, protected pixels, alpha, shadow/highlight clipping, skin color where relevant, and whether each requested constraint passed. Include enough context for visual inspection. Never claim an aesthetic improvement from a histogram alone.
5. **Resolve** by accepting an exact evaluated draft or discarding it. Follow existing ownership and user authorization. Reject stale or mismatched revisions. A retry with the same request ID and payload must not duplicate edits. One accepted plan creates one undoable revision. Keep export separate and explicit.
6. **Replay** the accepted ordered operations from frozen inputs. Preview, full-size composition and export must use the same numerical implementation. Provide structured errors and a recovery action for invalid plans, empty masks, unsupported tools and stale revisions.

## Color operations

Implement master and per-channel RGB curves first, then hue-range HSL. Deliver both through the workflow above before expanding to selective color, color balance or gradient mapping.

- Curves use explicit input/output pairs in 8-bit sRGB coordinates. Require strictly increasing input positions, defined endpoints, bounded outputs and documented interpolation. Reuse compatible LUT code. Keep legacy curve profiles and the fixed contrast preset reproducible.
- HSL specifies a hue center, angular range, soft falloff, hue shift and saturation/lightness deltas. Define units, wrap red through 0/360 degrees and handle neutral pixels without arbitrary hue shifts. Document the working space and clipping behavior.
- Resolve scope from explicit whole-image intent, a saved selection or a supported semantic region. Apply protection and alpha policy on every path. Fail closed if the requested region is unavailable. Never silently broaden a missing selection to the whole image.
- Preserve operation order and define where opacity is applied. Avoid repeated quantization within a plan. Keep temporary memory bounded on 45 MP images. Preserve the existing GPU-only policy for model inference.

## Example of an agent decision

User request in Chinese: “背景冷一点，压住偏黄的灯光，脸和衣服都别动。”

Inspect the background, face and clothing masks and the current rendered colors. If the yellow cast is confined to bright lamps, intersect a soft highlight range with the background when supported. Otherwise use a conservative background-scoped adjustment or report the missing capability. Try a modest blue-channel curve or yellow-range HSL correction based on the measurements. Compare against the original baseline. Examine hair boundaries and lamp detail. Reject any change to protected face or clothing pixels. If the result is already suitable, return a no-op with evidence. If uncertain, return the best safe preview for review and stop.

The following is an illustrative candidate fragment, not a default preset or an existing wire format.

```json
{
  "scope": {"selection": "<resolved-background-selection>"},
  "protect": ["<face-selection>", "<clothing-selection>"],
  "steps": [
    {"op": "curves", "channel": "b", "points": [[0,0],[128,128],[205,210],[255,255]], "opacity": 0.5}
  ]
}
```

## Runtime instruction for the external agent

Read the user's intent and the current project state before editing. Separate goals from invariants. Pick the smallest reversible plan supported by the tool registry. Use the actual image and selection as evidence. Inspect both a scaled composition and relevant native crops. Compare alternatives against the same baseline. Stop when the goal is met, evidence is insufficient, or further changes make the result worse. Keep retries bounded and explain why you revised a candidate. Preserve the user's language in the summary. Report the visible change, protected areas, remaining uncertainty and draft or revision status. Keep technical arguments in the recipe unless the user asks for them.

## Acceptance criteria

- Demonstrate a browser-free CLI run in a disposable project from inspection through preview, revision, acceptance, undo, redo, export and replay. Also demonstrate cancellation with no write to confirmed history.
- Test identity curves, endpoints, channel isolation, HSL wraparound, neutral colors, soft masks, partially transparent pixels, empty selections, protection, disabled layers, stale drafts, duplicate requests and cross-project isolation.
- Compare decoded full-resolution pixels for accepted composition and replay. Compare native crop pixels before JPEG encoding. Verify existing M2.0–M2.4 recipes and run the full regression suite.
- Benchmark cold and warm runs separately. Report measured latency and memory limitations. Do not introduce CUDA or a new dependency without evidence of need.
- Deliver the engine changes, tests, a compact agent-facing tool reference and a Chinese usage guide. List implemented commands separately from proposals. No new frontend controls.
