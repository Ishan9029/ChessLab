# ChessLab release quality gate

Quality is the acceptance criterion; speed is secondary. Never assume a feature works because an older tag worked. Every candidate stays in a separate clean feature worktree until verified. The original main checkout, engine binaries, model files, training notebooks, and real game history stay untouched.

## Before implementation
- Read the existing product roadmap, architecture, release journal and this gate. Confirm latest owner direction, Git state, and immutable previous tag.
- Define a meaningful improvement and concrete acceptance criteria. Research relevant established tools or real user feedback, distinguish evidence from opinion, then design the workflow.
- Review UI language as part of the specification: what is it, what does it do, and when should a researcher choose it? Put human-readable names first, exact technical IDs, filenames, architecture names and source references second. Do not invent a checkpoint's strength, training metadata, or compatibility.

## Required every release
1. Syntax and formatting: `node --check static/app.js`, `git diff --check`. Verify APP_VERSION is the single front-end source and matches the latest CHANGELOG row; no hardcoded independent footer/header labels.
2. Run all Python tests and all frontend tests using the original trusted dependencies with isolated test data, CPU-only, no model training. Never change dependencies silently. Fix failures before repeating the gate.
3. Run `scripts/smoke-browser.py` with the isolated temporary database and hidden Chrome. It exercises real board mouse/touch/keyboard, legal move selection, animation/reduced motion, computer play, independent model selection and real CPU neural arena, archive PGN, actual CPU benchmark and replay/paired openings/lineage, all diagnostic suites and evidence, freeform and exact Studio, visual graph manipulation, parameter validation, undo/redo and saved revisions, workflow designer, managed and arbitrary notebook import/export, dataset file selection/inspection/filters/actual downloads/error states, dataset handoff review/cancel/apply, linked notebook import/export, exact-file preflight, Hub public API preview/column mapping/pinned-revision feedback/stream handoff and exported notebook round-trip, direct archive URL validation/ZIP format detection/review/linked notebook probe defaults and reimport, official Lichess archive preview/partial-tail handling and actual sample downloads and populated/empty dashboard. It checks all major screens at 1440, 1024, 768, 390 and 320 widths, navigation version, active navigation visibility, no horizontal page overflow, headings, images, and browser errors; saves top and bottom screenshots for desktop/mobile and structured release QA results.
4. Inspect screenshots, not just test logs, for readability, hierarchy, labels and terminology, clipping, active states, buttons, spacing, color contrast, feedback, empty/loading/error states, and consistency across the whole site. Inspect the actual affected interaction on desktop and mobile (native device/browser differences remain a separate verification limit). Check the exact current release label in Overview, navigation, and displayed tag.
5. Verify previous record shapes: legacy benchmark manifests and PGN replay, old diagnostics, prior graph designs and managed notebooks, immutable source records, separate per-version test data. New schema fields must be additive/compatible or explicitly migrated and regression-tested. Default values must never silently imply a different model/checkpoint; preserve raw IDs in exports.
6. Review Git changes for unintended impacts and original checkout status. Document reason, implementation, research references, exact tests and limitations, and historical known issues. Do not claim universal bug-free operation.

## Release and Version Lab verification
- Only after the full candidate gate passes, fast-forward the clean development branch and create the immutable annotated release tag. Do not move historical tags to disguise old defects. Add a dated known-issue section to the maintained journal for any historical release.
- Confirm Version Lab lists the intended exact Git tag, previous-version notes and source metadata. Verify release selection using an independent QA lab, never disturb the owner's selected active release. `scripts/qa-tag-audit.py` boots and reads the actual home page of all immutable tags in independent test data; run periodically and whenever version selection/version metadata/compatibility changes. It recognizes only the explicitly documented old v3.3–v3.8 stale overview footer as historical; a new mismatch fails.
- Test the production-equivalent local preview using `scripts/smoke-version-lab.py --notes-only` with the user's lab active; do not switch their selected release just to test. Direct preview may restart only if its managed process identity and idle status are confirmed. It must respond healthy and serve the correct candidate.
- Record results in the release journal, store screenshots and QA JSON locally, report actual verified outcomes and unresolved limits. If a post-tag defect appears, keep the tag immutable, create a corrective release, and do not move to new features prematurely.

## Commands (from candidate checkout)
Use the original sibling chesslab virtual environment, set `PYTHONDONTWRITEBYTECODE=1`, `CUDA_VISIBLE_DEVICES=-1`, and `OMP_NUM_THREADS=1`, `MKL_NUM_THREADS=1` for lightweight isolated inference. Execute:
- `python -B -m pytest tests -q -p no:cacheprovider`
- `node --test tests/test_frontend.cjs`
- `python -B -u scripts/smoke-browser.py`
- `python -B -u scripts/qa-tag-audit.py` when required above.

QA is a repeated gate, never a substitute for real user testing, broader browser/device testing, security and accessibility review before public release.

The browser suite uses controlled Hub API row payloads by default to avoid repeatedly contacting a public service. Set CHESSLAB_SMOKE_LIVE_HUB=1 when changing external API integration to verify one real bounded preview; record remote service limitations separately.

The official archive preview uses controlled decoded PGN samples in routine browser regression. Set CHESSLAB_SMOKE_LIVE_ARCHIVE=1 to verify one real bounded public archive sample when changing this integration. Run scripts/smoke-archive-live.py separately for a measured real ZIP Range-reader probe.

## Special design candidate approval gate
For the pending 5.0 visual overhaul, complete full regression and inspect actual desktop and mobile screens in the isolated feature worktree; keep the candidate version marker explicit, the branch unmerged and v5.0 absent from immutable releases. The owner must see the separate local candidate and explicitly approve before removing the candidate status, performing final release verification, merging or tagging. Do not resume functional feature iterations while approval is pending. See the design research record for exact evidence and limitations.
