# M2.6 | Agent-driven color controls and luminosity masks

Extend the existing M2.5 script engine. Keep the UI unchanged. Start from the current project composition and frozen selections. Let an external agent discover tools, inspect shadows and highlights, propose alternative plans, compare native pixels and accept one reversible layer.

Implement selective color, three-way color balance, gradient mapping, a channel mixer and split toning. Add a feathered luminance range for any individual operation, intersected with the existing selection, protection, opacity and alpha rules. Define ranges, units, defaults, identity settings and working space. Preserve neutral and endpoint behavior as documented. Use a stable luminance reference within each plan. Keep historical recipes reproducible. Describe approximations explicitly.

Reuse the versioned CLI, review evidence, clipping gates and export/replay path. Reject unsupported arguments before rendering. Bound memory with tiles. Test identities, extreme values, hue wrap, tonal transitions, masks, order, opacity, transparent pixels and legacy behavior. Verify a headless run on a high-resolution portrait in a disposable project. Compare native crop, full-resolution candidate, export and replay. Publish English agent instructions and Chinese usage notes. No new service, dependencies or frontend controls.
