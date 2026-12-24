# M4.3 | RAW develop and Photoshop-parity import/export

Implement this milestone in `cv-retouch/` only. The Chinese design reference is `docs/raw-io-m43.md`; this prompt is the implementation brief. Work offline, keep all pixel processing local, and do not touch `wallpaper/`.

## Goal

Let the existing local portrait workbench open camera RAW files, develop them non-destructively before retouching, and import/export the common raster formats a photographer expects from Photoshop. Match Photoshop's practical workflow in format coverage, color management, metadata handling, alpha/background behavior, resizing, export options, and predictable errors. Do not claim pixel-identical Adobe Camera Raw rendering, private camera profiles, lens correction, or generative features.

Keep the existing retouch pipeline, review workbench, recipes, history, exports, and tests working. The existing engine works in 8-bit sRGB; keep that engine in M4.3 and do not fake 16-bit output. RAW decode/develop and color conversion may use 16-bit precision internally, but all M4.3 exports are effective 8-bit. True 16-bit PNG/TIFF/PSD, 10-bit AVIF, wide-gamut built-in profiles, layered PSD/PSB, and a 16-bit retouch engine belong to M4.4.

## Hard constraints

- Change only `cv-retouch/`. Never write retouch data into `wallpaper/`.
- Original files, historical recipes, and published exports are read-only. New imports, caches, and exports must never overwrite existing files.
- Preserve existing JPEG/PNG import behavior, recipe validation, processing records, output schemas, API response compatibility, DOM IDs, keyboard/pointer interactions, and the current VS Code-style dark UI.
- Keep the default export producing `retouched.png`, `profile.json`, and `recipe.json` with the same legacy response fields (`url`, `profile`, `run`, `folder`). Existing old recipes and default JPEG/PNG exports must remain compatible.
- No external executables, cloud services, network resources, external fonts/icons, or new frontend build tooling. Dependencies go into `local/env/.venv` and are pinned in `requirements.txt`.
- Use Pillow/LittleCMS already present in the venv. Before adding `rawpy`/LibRaw or `psd-tools`, verify Windows/Python 3.12 wheels and licenses; pin versions. Do not add unnecessary dependencies.
- Follow existing loopback-only, same-origin, `X-Desk: 1`, path-safety, atomic staging, lock, and failure-cleanup rules.

## Architecture

Add a thin media I/O layer and keep existing modules working through it:

```text
original bytes (RAW/JPEG/PNG/TIFF/PSD/WebP/AVIF)
  -> source_io: detect format, limits, orientation, bit depth, ICC, alpha, metadata
  -> RAW: raw_develop (LibRaw/rawpy 16-bit linear decode + develop.json sidecar + cache)
  -> sRGB working frame (8-bit in M4.3)
  -> existing masks / retouch / local layers / quality gates / frozen recipe
  -> export_image: ExportSpec -> color conversion -> resize -> metadata -> encode -> reopen verify
  -> atomic export run: canonical retouched.png + requested format + export.json
```

Suggested modules: `src/scripts/source_io.py`, `src/scripts/raw_develop.py`, `src/scripts/develop.py`, `src/scripts/export_image.py`, plus `config/export_presets.json`. Keep the implementation consistent with the project's flat script style; do not introduce a web framework or frontend dependencies.

## Import and RAW develop

### Import formats

M4.3 must support:

- RAW formats supported by LibRaw: DNG, CR2/CR3, NEF/NRW, ARW/SR2, RAF, ORF, RW2, PEF, SRW, 3FR, ERF, KDC, MRW, X3F, etc. Use extension only as a prefilter and confirm by file header/LibRaw probe. Reject unsupported or corrupt RAW with a clear error.
- JPEG: 8-bit RGB/grayscale, EXIF orientation, ICC conversion; convert CMYK to sRGB through ICC with a warning.
- PNG: 8/16-bit RGB/RGBA/grayscale/grayscale+alpha, iCCP/EXIF/XMP/DPI.
- TIFF: 8/16-bit RGB/RGBA/grayscale, common compressions (none/LZW/Deflate/JPEG), ICC/EXIF/XMP/DPI. Reject multipage files in M4.3 with a clear message.
- PSD/PSB: read the composite image (8/16-bit RGB; convert CMYK through ICC with a warning). Store the original bytes unchanged. Do not execute embedded content. Layer-tree import is deferred.
- WebP: 8-bit RGB/RGBA, lossy/lossless, ICC/EXIF/XMP.
- AVIF: 8-bit RGB/RGBA, ICC/EXIF/XMP. Report a clear error if the installed encoder lacks support.

Raise the per-file limit from 128 MB to 256 MiB while keeping the 60-megapixel decoded limit. Check dimensions, bit depth, page/layer counts, and ICC size (e.g. <= 4 MiB) before full decoding to prevent decompression bombs. Reject animated, encrypted, truncated, or unsupported inputs without leaving partial files. Preserve original bytes and SHA-256 as photo identity. Add `source_meta.json` for format, bit depth, color space, DPI, alpha, original ICC digest, camera/lens/exposure metadata, and orientation. Ensure Chinese download filenames use safe headers (e.g. RFC 5987).

### RAW develop

Decode with `rawpy`/LibRaw to 16-bit linear RGB, then apply a deterministic, versioned develop recipe. M4.3 controls:

- White balance: `as_shot`, `daylight`, or `custom`; custom uses relative temperature/tint in -100..100 mapped to linear RGB gains. Label them as relative, not absolute Kelvin.
- Exposure: -5..+5 EV in linear RGB.
- Highlight recovery: 0..100, mapped to LibRaw highlight handling; fall back with a warning if unavailable.
- Shadows: -100..100.
- Contrast: -100..100 around mid-gray.
- Saturation: -100..100.
- Output style: `standard` (gentle display mapping) or `linear`.
- Demosaic: AHD default, optional safe choices such as DCB/LMMSE after measuring quality and speed.
- Orientation: auto-normalized; output pixels are upright.

Store `develop.json` beside the workspace RAW copy, with fixed validated fields and no unknown keys:

```json
{
  "version": 1,
  "engine": "libraw-0.21.4",
  "source_sha256": "<original RAW bytes SHA-256>",
  "decode": {"demosaic": "AHD", "highlight": "blend", "orientation": "auto"},
  "wb": {"mode": "as_shot", "temp": 0, "tint": 0},
  "tone": {"exposure": 0.0, "highlights": 0, "shadows": 0, "contrast": 0, "saturation": 0},
  "profile": "standard"
}
```

Compute `develop_sha256` from canonical JSON (fixed key order/separators) including `engine`, so decoder upgrades cannot silently change old recipes. For RAW, `source` in recipes is `{sha256, width, height, develop_sha256}`; ordinary formats keep `{sha256, width, height}`. Cache the 16-bit sRGB developed reference at `local/cache/developed/<raw_sha>/<develop_sha>.tif`; it is regenerable cache, not part of project packages. Never write beside the user's original file; the workbench owns the copy and sidecar.

In M4.3, develop is confirmed at import. If the user changes develop later, require an explicit "re-develop" action that warns the base layer will be rebuilt; keep old recipes/exports but stop associating them with current pixels. Multi-version develop history is deferred.

### Existing API compatibility

Make `retouch.metadata(path)` and `retouch.load(path, small)` thin compatibility facades over `source_io`:

- For JPEG/PNG and new ordinary formats, `metadata` returns the existing `{sha256, width, height}` and `load` returns an 8-bit sRGB RGB/RGBA NumPy array. Existing recipes, masks, models, and scripts continue to work.
- For RAW, `metadata` returns the RAW hash/dimensions plus `develop_sha256`; `load` reads the sibling `develop.json` (or defaults if absent), decodes/develops from cache or original, and returns the 8-bit sRGB working array.
- Provide an optional high-precision load path for develop/export. Existing retouch scripts should not need RAW-specific logic.
- For custom headless CLI develop, add `develop.py` to probe RAW, preview develop, and render a chosen `develop.json` to a 16-bit TIFF; pass that TIFF to existing `retouch.py`/`studio.py` as an ordinary input.

Use a half-size or long-edge ~1600 px proxy for develop previews. Cache the proxy so slider changes only re-render the proxy; do full-size decode/develop on commit, original-size review, and export.

### Staged RAW import and UI

Keep non-RAW import as the existing one-shot upload. For RAW:

1. `POST /api/import` writes to an import staging area, probes metadata, and returns a `draft` token, metadata, default develop parameters, and proxy preview. Do not run base/detail analysis yet.
2. Show a compact VS Code-style "Develop" dialog: proxy preview with clipping/histogram hints, sliders, camera/lens/ISO/shutter/aperture/focal-length metadata, and buttons Reset, Import with Defaults, Apply and Import. Disable Apply while rendering; debounce previews; cancel/TTL cleans staging.
3. `POST /api/develop/preview` accepts draft + develop and returns proxy preview and warnings.
4. `POST /api/develop/commit` validates token/params/hash, performs full decode/develop, writes `source.raw`, `develop.json`, `source_meta.json`, then reuses existing `Desk.process()` for base/detail processing and publishes the photo. Duplicate originals report existing photo and do not overwrite.
5. `POST /api/develop/cancel` cleans staging; use random tokens, TTL cleanup, and existing desk locks. Never accept arbitrary paths from API.

## Export system

### Formats and options

M4.3 supports effective 8-bit exports:

- JPEG: quality 1-100, 4:4:4 / 4:2:2 / 4:2:0 subsampling, progressive, optimize, ICC, EXIF/XMP/DPI, matte background for alpha.
- PNG: compression 0-9, RGB/RGBA, ICC, EXIF/XMP, DPI, transparency.
- TIFF: 8-bit RGB/RGBA, uncompressed/LZW/Deflate, ICC, EXIF/XMP/IPTC, DPI.
- PSD: flattened 8-bit RGB composite with embedded ICC, resolution info, EXIF/XMP. Use a pinned `psd-tools` version if its write capability is verified; otherwise add a minimal verified writer. Reopen verification is mandatory.
- WebP: lossy/lossless, quality, method, alpha, ICC/EXIF/XMP.
- AVIF: lossy/lossless, quality, speed, subsampling, alpha, ICC/EXIF/XMP.

All exports must be reopened and verified for dimensions, mode/channels, bit depth, decodability, ICC presence, alpha/matte result, and non-empty output. Any failure cancels the whole publish. Defer GIF/BMP/JPEG 2000/HEIC, 16-bit, layered PSD/TIFF, PSB, and CMYK export.

### ExportSpec and presets

Create a versioned `ExportSpec` shared by Web, CLI, and Agent. Reject unknown fields, out-of-range values, invalid format combinations, and unsafe filenames. Example:

```json
{
  "version": 1,
  "format": "jpeg",
  "filename": "DSC_2692_export.jpg",
  "color": {"profile": "sRGB", "intent": "relative", "bpc": true},
  "bit_depth": 8,
  "resize": {"mode": "none"},
  "options": {"quality": 92, "subsampling": "4:4:4", "progressive": true, "optimize": true},
  "metadata": {"exif": "camera", "gps": false, "xmp": true, "iptc": false, "dpi": 300},
  "matte": "#ffffff"
}
```

Support `resize.mode`: `none`, `long_edge`, `percent`, `width_height`; default no upscale; Lanczos default, bicubic optional; resize after retouch/color conversion and before metadata writing. Put built-in presets in `config/export_presets.json`: high-quality JPEG (sRGB/q92/4:4:4), web JPEG (sRGB/q80/4:2:0, optional long edge 2048), lossless PNG, archival TIFF (LZW), flattened PSD, WebP, AVIF. Custom presets are deferred.

Export response keeps legacy `url`, `profile`, `run`, `folder` and adds `outputs` (primary format, canonical PNG, profile, recipe, export.json download URLs/local paths) and `spec`.

### Render, encode, publish

1. Run the existing export path (`m14.main` / local composite / quality gates) once at full resolution to produce canonical `retouched.png` (8-bit sRGB, preserving alpha), `profile.json`, and `recipe.json`. This canonical frame is the single pixel source for every requested format.
2. Read canonical `retouched.png` losslessly, apply ExportSpec color conversion, resize, matte/alpha, metadata, and format encoding. Do not repeat full retouch or inference for each format.
3. In a temp directory write `export.json` (spec, source recipe digest, canonical frame hash, each output hash, dimensions, bit depth, ICC description, encoder versions, metadata policy, warnings) and outputs; verify all, then rename/publish to `exports/<run>/` and insert `project_exports`.
4. Extend download routing with a strict safe filename regex and MIME types for `.tif/.tiff`, `.webp`, `.avif`, `.psd`, `export.json`; keep Chinese filename handling safe. Export files are read-only and never overwritten.
5. Update project tree "exports" to list actual files. Keep `photo_projects.py` inventory/trash and `preview_cache.py` cleanup aware of new formats without deleting exports or sidecars.

### Color management and metadata

- Input: read embedded ICC, convert to working sRGB via LittleCMS relative colorimetric with black point compensation; untagged input assumes sRGB (grayscale assumes gray gamma 2.2) with warning; RAW uses camera matrix and develop WB. Preserve original ICC/bit depth/DPI in `source_meta.json`.
- Output: default convert to sRGB and embed ICC. Support convert-to-profile and preserve original RGB ICC when valid. Custom ICC comes only from configured profile directory or validated uploads, size-limited and parsed by LittleCMS. Built-in Display P3/Adobe RGB/ProPhoto and wide-gamut support are deferred until license/generation is verified.
- Metadata: default preserve camera/lens/exposure/date EXIF, strip GPS and serial numbers; allow all, XMP/IPTC only, or strip all. Always set Orientation=1. Never copy the original EXIF thumbnail (it would show the unretouched image); strip or regenerate from the result. Write Software identification. DPI preserves source or defaults to 72 unless specified.
- Declare per-format metadata capability; never silently drop a requested metadata option—disable it in UI or return a warning/error.
- Transparency: PNG/WebP/AVIF/TIFF/PSD keep alpha; JPEG composites onto `matte` (default white) with warning.

### UI, API, CLI

- Preserve existing DOM IDs (`#import`, `#picker`, `#export`, `#exportResult`, etc.) and interactions. Extend `#picker` accept list; make `#export` open a compact VS Code-style export dialog (format, preset, quality/compression, ICC, resize, metadata, filename preview, export button) and show saved path/downloads on success. Keep `#exportResult` as quick download of current preview. Show source format/bit depth/camera/develop status in photo info/tooltip. Do not introduce a new visual style.
- `GET /api/registry` adds `io` capabilities: import/export formats, develop controls/ranges, export presets, file/pixel limits, available ICC profiles. UI and Agent must not hardcode capabilities.
- RAW staged endpoints as above; export endpoints (`/api/pipeline` `action=export` and `/api/export`) accept optional `spec`; omitting it preserves old behavior. Keep same-origin, `X-Desk`, photo/recipe/revision checks.
- `retouch.py export` and `studio.py` accept optional `--export-spec`; defaults unchanged. Add `develop.py` for RAW CLI. Update `local_agent.py` to read `registry.io` and pass export specs while still forbidding arbitrary output paths.

## Data, packages, compatibility

Workspace layout:

```text
imports/<key>/
  source.raw (or source.jpg/png/tif/psd/webp/avif)
  develop.json          # RAW only, canonical JSON
  source_meta.json
  base/ detail/
exports/<run>/
  retouched.png profile.json recipe.json retouch.ipynb
  export.<ext> export.json
```

- Ordinary-format recipes keep `source` keys `{sha256,width,height}` so old recipes/tests/exports remain unchanged. RAW recipes add `develop_sha256`; old validators must reject new recipes explicitly rather than silently accepting them.
- Upgrade `.cvproj` to `cvproj/2` while still reading `cvproj/1`. Include original bytes, `develop.json`, `source_meta.json`, and existing resources; do not include regenerable develop cache. On import verify source/sidecar hashes, regenerate developed output, and compare with manifest `developed_sha256`; fail clearly on decoder mismatch. Keep existing size/entry/path/rollback protections.
- Extend `photo_package.py`, `photo_projects.py`, `review_web.py` whitelists for new source formats, sidecars, export formats, and `export.json`. Trash only moves existing assets/run-notebooks; source/sidecar retention, inventory sizes, and cache cleanup must remain correct.
- Developed cache/proxies belong to `preview_cache` capacity and cleanup; deleting them rebuilds from original + sidecar and never affects recipes/exports.

## Implementation order

1. **M4.3a I/O foundation**: `source_io.py`, format detection/limits, JPEG/PNG/TIFF/PSD composite/WebP/AVIF import, ICC/orientation/metadata, `load` compatibility, package/trash/download routing. Prove legacy JPEG/PNG behavior is byte-identical first.
2. **M4.3b RAW develop**: `raw_develop.py`/`develop.py`, `develop.json`/cache, staged RAW import, develop dialog, CLI and test RAW fixtures, package v2.
3. **M4.3c export system**: `export_image.py`, ExportSpec/presets, encoders and reopen verification, color/metadata, export dialog, tree, CLI/Agent.
4. **M4.4 (future, not M4.3)**: 16-bit working frame/engine, true 16-bit PNG/TIFF/PSD, 10-bit AVIF, wide-gamut ICC, layered PSD/PSB, develop versions, more Camera Raw controls.

## Tests and acceptance

- RAW: test at least 3 camera RAW formats + DNG (license-clear fixtures or local disposable checks), covering orientation, color, develop preview, full commit, retouch, export, restart replay, package migration, and trash; original SHA-256 never changes.
- Import: each P0 format with 8/16-bit, RGB/RGBA/gray, ICC, EXIF orientation, DPI; corrupt/truncated/oversized/animated/multipage/bad-ICC cases produce clear errors and no leftovers.
- Export: reopen every format and verify dimensions/mode/bit depth/ICC/metadata/alpha; test JPEG matte, TIFF compression, PSD reopen, WebP/AVIF lossy/lossless; requested unsupported metadata must not silently disappear.
- Compatibility: default export still produces `retouched.png`/`profile.json`; old JPEG/PNG recipe replay and default exports are pixel-identical; all existing tests pass; Edge/browser checks cover dialogs, Chinese filename downloads, failure cleanup, narrow layout, and zero console errors.
- Performance: record RAW proxy preview, full decode/develop, and per-format encoding time/peak memory; serialize full-size jobs and do not destabilize review flow with concurrent previews/exports.
- Dependencies/risks: verify Python 3.12 Windows wheels, pinned versions, and licenses for rawpy/LibRaw and psd-tools; clearly state LibRaw camera support limits and that local develop is not Camera Raw parity. Add Chinese usage documentation when implemented.
