# M6.5.3 — Implement and validate chat-driven portrait retouching

Work in `cv-retouch/`. Read `README.md`, `docs/chat-retouch-m653.md` and `prompts/chat_retouch_runtime.md`. Make the runtime prompt usable by a local coding agent that can inspect photographs, run the existing tools and show images in chat. Keep the photographer's workflow entirely in the conversation.

## Scope

Use the existing SDK, restricted runner, project history, protection masks, M6.5.1 skin candidates and M6.5.2 selection checks. Inspect the actual interfaces before invoking them. Prefer prompt instructions and existing commands. Add a small, tested Python helper only if an acceptance case exposes a concrete gap. Leave the existing workbench operational. Do not build or launch a frontend, server, file picker, review dashboard or training service. Do not require manual JSON exchange, voting or model training.

## Required behavior

1. Convert the photographer's words into a source, subject, baseline, permitted changes, protected details and requested output. Resolve references such as “the left one” against the last comparison shown. Ask only when the unresolved choice would materially change the result.
2. Inspect the source visually. Compare a conservative candidate against it at the same scale. Give one recommendation by default. Allow an unchanged result. Keep file identity, settings and display order recoverable from the job.
3. Handle follow-up edits as changes to the named baseline. Preserve unrelated settings and pixels. Rebuild masks for a new photograph. Keep originals, prior rounds and existing final files read-only. Use the documented restricted runner for image processing.
4. For reviewed spots, validate the complete batch with the existing identity and selection functions. Map only explicit decisions, preserve one-based point IDs, honor whole-image vetoes and check the plan before applying it. Keep test labels separate from human feedback. Never open an HTML report.
5. On request, turn explicitly approved recurring preferences into a short English paragraph the user can reuse. Separate one-photo exceptions. Do not silently update global settings or claim the model has learned a preference.

## Acceptance cases

| Conversation | Evidence required |
|---|---|
| “Show me the original only.” | No processing job, repair or preference write |
| “Keep the eye makeup intact. Make the skin look natural.” | Aligned original and recommended view, native crop, protection check |
| “Use that version. Reduce smoothing on the cheeks only.” | Correct parent round and zero changed pixels outside the authorized cheek mask relative to that parent |
| “Light, points 2 and 4 only.” Then “Keep the original.” | First plan contains exactly those points at one level. The revised pending plan is empty |
| “Use the left one” after two ambiguous comparisons | No guessed target or persisted vote |
| “Use this look on a different photo.” | Fresh subject and masks, retained style intent, no copied coordinates |
| Stale preview, mismatched subject or failed protection check | Reject the affected operation and preserve previous outputs |

Use isolated fixtures for simulated decisions. Run applicable existing tests and exercise the planning path on available read-only records. Use real photos for new edits only within the user's requested scope. Report the exact checks run, failures, skipped cases and visual decisions still awaiting human judgment. Deliver the English runtime prompt, concise Chinese usage notes and evidence for any code change.
