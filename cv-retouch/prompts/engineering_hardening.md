# Engineering Hardening | CV Retouch after M6.9

Act as the maintainer of CV Retouch. Execute this initiative before M7.0 algorithm development. A second developer must be able to install the SDK from a clean Windows checkout, run a meaningful test suite without private photos, trace a trial through the workbench, and reproduce a release candidate. Keep all existing photographer workflows and pixel decisions intact.

## Operating boundaries

Read the repository AGENTS.md, then cv-retouch/README.md, docs/portrait-m69.md and next/README.md. Work in cv-retouch/ except for its path-filtered workflow under the repository root .github/workflows/ and a minimal root navigation update if needed. Leave wallpaper/ and unrelated edits alone. Keep operator text and project guides in Chinese. Use English for this brief and change summaries.

Preserve originals, historical revisions, approved exports, model files, preferences, recipe identifiers, public imports, CLI options and both Windows launchers. Use disposable copies for writes. Keep private assets, local paths, databases, logs and model weights out of Git and hosted CI. Preserve DirectML inference and restricted pixel processing. Avoid algorithm changes, retuning, mass formatting and wholesale directory moves. Do not push, publish or create a release tag as part of this exercise.

Work through the stages in order. Give each independent change its own reviewable diff, tests and rollback instructions. Keep a short evidence table in next/README.md with stage, status, change reference, checks and remaining risk. Only mark a stage passed after observing its exit evidence. Continue independent work if an external prerequisite is unavailable.

## 0. Establish the baseline

Record HEAD, working tree changes, Windows and tool versions, test discovery, skips and current failures. Inspect the actual import paths, dependency declarations, browser scripts, launchers and existing CI before choosing edits. In the prepared cv-retouch directory run these PowerShell commands separately and capture each exit code.

~~~powershell
$py = '.\local\env\.venv\Scripts\python.exe'
& $py -I -B -X utf8 -c "import changzhao as cz; print(cz.tools())"
& $py -B -X utf8 -m unittest discover -s tests -v
~~~

The M6.9 log recorded 557 passing tests. Compare test identities against fresh discovery and explain differences. Establish a reproducible synthetic portrait fixture and capture decoded output pixels, decisions and history behavior before refactoring. Keep sensitive evidence local.

## 1. P0 | Make the repository navigable

- Update README.md with separate paths for photographers and contributors. Provide a clean-checkout quick start. Mark local evidence explicitly and keep it out of the required setup path.
- Write ARCHITECTURE.md tracing import, subject selection, rendering, history, approval and export to actual modules. Show dependency direction, data ownership, persistence and worker boundaries.
- Add CONTRIBUTING.md, TESTING.md, CHANGELOG.md and RELEASING.md. Cover small changes, reviewer checks, test tiers, version compatibility, release rehearsal and rollback. Keep next/README.md as the single roadmap. Index historical briefs by feature and retain existing links.
- Check tracked relative links from a clean tree, classify local-only references separately and walk through setup using only tracked instructions. Record each unresolved dependency.

## 2. P1 | Reproduce the development environment

- Add pyproject.toml for the src layout and editable SDK installation. Declare runtime and development dependencies with one authoritative source. Lock the resolved Windows Python 3.12 environment and document regeneration. Preserve the requirements.txt and install-sdk.py workflows. Verify required resources from outside the checkout.
- Declare playwright-core in a private package.json with a matching lockfile. Document Node and Edge requirements, browser selection and fixture needs. Verify npm ci and run a synthetic browser smoke test.
- Test legacy and editable installs in separate clean environments. Compare SDK tools and exercise both launchers with disposable data. Verify dependency consistency with pip check. Eliminate ad hoc import-path changes incrementally with import tests.
- Configure Ruff. Fix relevant findings in touched code, keep unrelated formatting out of functional changes and document any remaining debt. Demonstrate that a deliberate violation fails the check in a scratch copy.

## 3. P0 | Automate verification

Start test classification alongside stage 1. Finalize CI after stage 2. Add .github/workflows/cv-retouch.yml at the repository root for relevant pushes and pull requests, including changes to the workflow itself. Use a Windows runner, minimal read permissions and explicit working directories.

Run clean installation, SDK import, lint, synthetic unit and integration tests, startup diagnostics and a browser smoke test without private inputs. Provide one local command that runs the same checks and propagates failures. Ensure empty discovery fails. Document the separate full local suite for DirectML, real images and existing project histories. Account for all baseline tests across tiers.

Validate workflow syntax and run the local equivalent from a fresh checkout. Prove a broken synthetic assertion fails in a disposable copy. Distinguish local evidence from an observed hosted run. Record any unavailable hosted run as pending.

## 4. P2 | Reduce maintenance risk

Add characterization tests first. Extract one cohesive responsibility from src/scripts/review_web.py, such as preview preparation, behind an explicit interface. Keep existing routes, response formats, errors and startup behavior stable. Verify success and failure paths through the original entry point.

Map milestone-named modules to their callers and persisted references. Introduce one descriptive module name with a compatibility import where safe. Test both import paths and historical recipe replay. Retain genuine versioned implementations. List remaining candidates and migration risks. Keep the extraction and rename independently reversible.

## 5. Release rehearsal and exit decision

Repeat stage 0 and the clean-install checks on the final tree. Rehearse packaging and rollback in a disposable checkout. Identify the candidate by source revision and dependency lock digests. Confirm the previous version can still open an untouched project copy. Record exactly which change to revert for each failure. Never roll back by overwriting user data.

Recheck the M6.9 reference cases locally when available. Case 003 requires selection, 017 retains the original, and 025, 026, 029, 035 and 037 must match their baseline decisions and decoded candidate pixels under identical inputs. Verify zero changed pixels outside the local adjustment, approval-only export, equality with approved pixels, restart recovery and unchanged preferences. Report missing fixtures as unverified.

Return a concise Chinese handoff with changed paths, before/after test counts, failures and skips, reproducible commands, pixel comparisons, rollback steps and remaining risks. Separate implemented, verified and pending items. Block release readiness on unexplained regressions, missing required checks or data changes. Keep photographer review as the input to M7.0 priorities.

## Review references

Apply Google's [review criteria](https://google.github.io/eng-practices/review/reviewer/looking-for.html), [small changes](https://google.github.io/eng-practices/review/developer/small-cls.html), [testing guidance](https://abseil.io/resources/swe-book/html/ch10.html) and [release engineering principles](https://sre.google/sre-book/release-engineering/). The tools and file names above are project decisions.
