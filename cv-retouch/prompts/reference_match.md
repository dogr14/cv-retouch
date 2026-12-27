# Reference color matching for the ChangZhao SDK

Design and implement cz.match(source, reference) for a local photography agent.
Return an editable, JSON-serializable recipe accepted by cz.grade(source, **recipe).
Review the existing reference workflow, grading API and filter licenses first.
Keep working images, task history, desktop settings and user preferences untouched.

Estimate tonal distribution, color cast and chroma from bounded samples of two sRGB
RGB(A) arrays. Allow unequal dimensions and bit depths, selective sampling and skin
protection. Ignore non-opaque pixels. Favor conservative corrections for unrelated
scenes, warn when evidence is weak and preserve exact identity for identical inputs.
Compare an unfiltered baseline with existing, content-pinned LUTs and editable
adjustments. Explain the decision using measurable differences and limitations.
Make analysis deterministic, offline and independent of model inference.

Integrate with agent discovery. Provide a restricted-runner example that records
the inputs, parameters and a compact comparison. Verify with synthetic tests and
a controlled reference derived from an existing test portrait. Confirm full-resolution
JSON replay, unchanged protected pixels, no added endpoints under default grading
and legacy compatibility. Document how to reproduce the checks and what cannot be
inferred from two unrelated photos. Never infer a personal preference from a test.
