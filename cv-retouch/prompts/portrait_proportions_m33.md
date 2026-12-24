# M3.3 | Photo-specific proportion review

Build a read-only, project-bound portrait assessment for the existing CV Agent. Work in the face and shoulder coordinate frames, preserving the original aspect ratio. Measure the five horizontal segments, interocular gap, facial thirds where observable, jaw width, visible face-to-shoulder ratio and projected chin-to-shoulder distance. Treat hairline and actual head width as unknown unless explicitly anchored. Never infer the forehead from hair, costume, or headwear.

Use only the existing frozen 68 points, GPU pose path, local masks and image dimensions. Explain missing or unreliable measurements, especially for profiles, occlusion, clipping and protected areas. Offer at most two small signed adjustments for review. Use transparent, documented heuristics, no attractiveness score and no automatic commitment. When no adjustment is supported, produce an analysis-only notebook.

Keep the frontend a viewer. Emit ordinary portrait/1 JSON, metrics, reasons and before/after evidence through the existing notebook and Agent CLI. Validate measurements under rotation and scale, protect project state, test replay and verify real photos in isolated runs.
