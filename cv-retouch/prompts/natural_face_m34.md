# Natural face slimming and liquify | Development brief

Work in E:\changzhao\cv-retouch. Focus the next stage exclusively on natural face slimming and liquify. Do not expand unrelated retouching features.

Read the root AGENTS.md, cv-retouch/README.md, docs/portrait-pipeline-m30.md, docs/segmentation-m171.md, docs/segmentation-m172.md, docs/layers-m22.md and docs/agent-workspace-m20.md first. Read the existing liquify, reshape, local layer and test code. Extend the current implementation without starting another framework.

## Core objective

Implement parameterized, previewable, undoable face slimming and liquify with offline replay. Preserve identity, facial structure, skin texture, makeup, hairstyle, jewelry, collar and background. Use trained perception models for localization and segmentation and deterministic geometry for deformation. Do not redraw faces with generative models. Never use a language model at runtime to generate pixels or geometric formulas.

## Requirements

1. Establish a baseline first. Run the existing liquify and reshape operations on at least three portraits with different poses, lighting and occlusion. Record landmarks, masks, parameters, elapsed time, VRAM, failures and visual issues. Explain current behavior before proposing improvements. Keep default models and algorithms unchanged until comparison data exists.
2. Investigate and compare locally executable offline perception options, including MediaPipe Face Landmarker, current RTMPose or MediaPipe, 3DDFA or FLAME meshes and suitable open-source landmark models. Compare contour and jaw localization accuracy, profiles and occlusion, code and model licensing, VRAM, CPU and GPU latency, DirectML and ONNX compatibility. Prefer the existing environment. Record source, version, hash and license for every new dependency or model. Preserve existing functionality.
3. Separate perception and deformation. Perception outputs facial contours, feature landmarks and protection weights for hair, accessories, collars, background and transparent edges. Geometry uses deterministic methods such as meshes, thin plate splines, moving least squares or local remapping. Never use generative redraw, face swaps or a VLM as the slimming engine.
4. Start with high-level controls for face width, jaw width, cheekbone position, chin length and independent left and right adjustments. Specify name, unit, range, increment, identity, positive direction and version for each parameter. Work only on allowed contour areas. Protect brows, eyes, nose, lips, existing makeup and key features. Explicitly degrade or reject occlusion, profile, low confidence or unreliable localization. Never guess.
5. Protect edge quality. Prevent tearing, ghosting, holes and seams in hair, collar, earrings, background and transparent edges. Handle interpolation, alpha, protected regions and high-resolution tiling. Withhold full-size output and report why if movement exposes holes or ghosts the background.
6. Preserve and improve the liquify brush. Make paths, radius, strength, feathering, freeze strokes and undo repeatable. Identical images, parameters, versions and model hashes must replay pixel for pixel. Integrate with the existing M3.0 portrait pipeline, recipes, history and Agent interface. Maintain compatibility with older recipes.
7. Test identity, parameter bounds, both sides, occlusion, hair and collar, transparency, resolutions, tile consistency, undo, redo, cache invalidation and offline replay. Include real photographs, before/after comparisons, landmark or contour displacement statistics, protection, alpha, clipping and shear checks, latency and VRAM. Mark outstanding human aesthetic review as “待确认”. Passing numerical checks does not constitute visual approval.
8. Proceed incrementally. Verify high-level controls and boundary protection with existing perception first, then compare the case for a stronger mesh. Do not simultaneously rewrite detection, segmentation, deformation and UI. Keep each stage minimal, reversible and backed by evidence.

## Exclusions

- Do not redraw faces with diffusion, GANs or other generative models.
- Do not modify projects outside cv-retouch or touch wallpaper/.
- Never overwrite source photos, historical recipes, published outputs or user data.
- Do not add models or parameters on intuition or omit failed samples.
- File existence and successful execution do not constitute quality acceptance.

## Deliverables

Provide code, tests, parameter registry and version notes, a reproducible experiment directory, comparisons and failures, performance data, Chinese usage documentation and this English prompt. List checks actually executed, known limitations and remaining human review. Complete the smallest verifiable experiment before extending it. Keep the change reviewable.
