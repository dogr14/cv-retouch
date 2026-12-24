# M1.6.1.1 — Named selections and local adjustments

Build a local, non-generative mask workflow for the portrait review desk before preview optimization. Review upstream open-source brush and masking implementations, including their licenses, and document what to reuse.

Let the photographer start with an empty selection or a semantic region, paint or erase with adjustable diameter, hardness and opacity, undo and redo, name the mask and reopen it after restart. Store immutable grayscale revisions on the backend, bound to the source and frozen recipe. Keep the existing protection layer independent and give it priority.

Expose a discoverable local Agent API to list, retrieve and adjust a selection by ID. Support bounded exposure, warmth and saturation. Preview without voting or overwriting originals. Export an independent full-resolution result with a portable mask, exact parameters, provenance, workflow events and notebook. Verify that zero-weight, protected and nonopaque pixels remain unchanged relative to the input to the local pass. Test malformed input, cross-photo reuse, browser painting, persistence, deterministic replay and a real photo in isolated storage. Document limitations and a runnable Agent example.
