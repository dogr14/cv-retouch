# Engineering Hardening II | Workbench boundaries and repeatable checks

Continue from the verified M6.9 tree. Read AGENTS.md, README.md, ARCHITECTURE.md, CONTRIBUTING.md and TESTING.md. Keep this round local. Protect originals, previous versions, preferences and approved deliveries. Leave wallpaper, algorithm parameters, persisted keys and frozen worker sources untouched. Do not push, tag or publish.

## Establish evidence first

Record HEAD and the clean baseline. Compare the final test identities with the previous 560 passing tests. Capture the assembled worker digest, preview pixels and SDK tool descriptions. Add loopback characterization tests before moving code. Exercise default and scoped state, missing projects, response metadata and a normal write rejection using temporary workspaces.

## Split transport from workbench state

Move the HTTP request handler out of review_web.py. Preserve the existing Handler import, request checks, route behavior, response headers, file handling, locks and server startup. Keep the new module independent of review_web. Compare handler syntax trees before and after the move. Test through the original entry point and the extracted module.

## Make imports predictable

Remove per-file sys.path manipulation from a coherent group of workbench tests. Verify each changed module can be discovered alone from an unrelated directory with the installed SDK. Expose the M6.6.3 relief kernel through a descriptive import. Test equivalence with the historical implementation and confirm replay assembly stays byte-identical.

## Improve failure feedback

Make the local CI runner execute fast installation and browser checks before the expensive suite. Run test discovery in a separate interpreter so browser and test process state cannot leak across phases. Report the failing phase and reject empty or failed discovery. Prove failure handling with disposable fixtures.

## Exit criteria

Use small reversible commits. Run Ruff and the complete Windows verification command in an isolated source copy. Confirm the original test names remain present, the Edge import flow succeeds and the before/after digests match. Update Chinese documentation and the roadmap with change references, commands, evidence and rollback order. Report hosted Actions separately as pending until a run is observed.
