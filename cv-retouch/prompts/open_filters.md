# Open-source photographic filters for ChangZhao

Act as a photo color engineer and a maintainer of the local ChangZhao Python SDK.

Research before implementation. Compare at least three public GitHub projects offering
photographic looks, filter algorithms, or LUT processing. Check primary sources for
the license of both the code and the actual assets. Identify runtime dependencies,
supported color spaces, precision and suitability for offline portrait work. Record
the chosen upstream revision, provenance and attribution for anything included.
If rights to an asset are unclear, leave it out. Never send photos to third parties.

Choose an integration based on visible results, maintainability and replay. Prefer a
small set of curated, distinct looks that work offline with the current installation.
Keep the existing grade pipeline, standard looks and defaults compatible. Make filters
discoverable to Python agents, adjustable in strength, and usable with native
selection/protection masks, transparent cutouts and 8/16-bit sRGB. Document the
processing order and limits. Support local user additions without executable plugins.

Use synthetic fixtures for identity, channel order, blending, mask and alpha safety,
precision, invalid input, offline use and replay. Run existing regressions. Use the
restricted runner to generate a compact visual comparison on an existing authorized
portrait. Keep originals, history, final exports and the review database untouched.
Report measured results, limitations, usage and direct links to primary sources.
