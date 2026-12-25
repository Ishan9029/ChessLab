# ChessLab release history

Versions identify **usable, locally verified milestones**. Minor releases (1.1 → 1.2) add or improve features within a stage; major releases (1.5 → 2.0) introduce a new product stage. A tag is immutable: never move or overwrite a released tag. The main branch remains the original known-good application while development progresses separately.

| Version | Local Git tag | Stage / changes |
| --- | --- | --- |
| 1.0 | v1.0 (63843af) | Original working ChessLab baseline: play, existing engines and trained SONOX models |
| 1.1 | v1.1 (cd1bb9a) | Research workspace, model catalog, independent checkpoints |
| 1.2 | v1.2 (c0a01e5) | Local paired benchmark lab, score/exclusions, manifests and exports |
| 1.3 | v1.3 (8438d29) | Eight exact mate-in-one diagnostic cases and replayable evidence |
| 1.4 | v1.4 (f0d5330) | Board performance, confirmed-move animation, live benchmark spectator |
| 1.5 | v1.5 (bf49a9f) | Stable clickable squares, mouse/touch drag, responsive viewport testing |
| 2.0 | v2.0 (7791f98) | Model-building stage: visually design, validate and version supported SONOX architectures; training deferred |
| 2.1 | v2.1 (cb822d1) | Version Lab: automatically launch and switch pinned local releases with independent test data |
| 2.2 | v2.2 (afb420b) | Open architecture Studio: general editable graph, operator library, validation and research-inspired templates |
| 2.3 | v2.3 (b4cbcf1) | Free canvas: reposition blocks and preserve graph layout |
| 3.0 | v3.0 (940cfe5) | Training design stage: visual learning pipeline, portable notebook export and local notebook editor |
| 3.1 | v3.1 (091ebd1) | Unified research workstation design, actual bento dashboard and graph traces |
| 3.2 | v3.2 | Version Lab release notes with previous-version comparison |
| 3.3 | v3.3 | Benchmark evidence: move-by-move recorded-game replay, color-specific and complete-pair scores |
| 3.4 | v3.4 | Studio canvas zoom, fit, layer jump and interactive minimap |
| 3.5 | v3.5 | 20 exact diagnostic positions across mate-in-one, mate-in-two and immediate-mate defense suites |
| 3.6 | v3.6 | Versioned mixed opening plans with paired starts and book-aware replay |
| 3.7 | v3.7 | Reversible architecture editing with undo/redo and immutable revision handling |
| 3.8 | v3.8 | Follow-up benchmark configurations, experiment lineage and primary artifact comparison |
| 3.9 | v3.9 | Quality release: unified version label, understandable model and Studio names, mobile navigation and game history polish; comprehensive QA gate |
| 4.0 | v4.0 | Dataset preparation stage: inspect local PGN samples, filter, exclude duplicates, reproducible split and export |
| 4.1 | v4.1 | Link prepared data to supervised workflows; notebook verifies exact dataset and recorded split before training |
| 4.2 | v4.2 | Public Hugging Face data sources: bounded real API preview, column mapping and streamed notebook input |
| 4.3 | v4.3 | Direct public PGN and compressed archive links: bounded notebook streaming, ZIP range access and optional no-training source probe |
| 4.4 | v4.4 | Bounded official Lichess archive preview in Data, sample statistics and cleaned export without full download |
| 5.0 | v5.0 | Obsidian premium interface, accessible board and material records, editable full-screen Studio, reliable auto arrange, verified notebook/path and archive fixes |

For implementation rationale, test evidence and limitations see [Development journal](docs/DEVELOPMENT_JOURNAL.md). For components, data flow and how to contribute safely see [Architecture and contributor guide](docs/ARCHITECTURE.md).

## Version 2.0
- Model Studio introduces a visual editable topology, supported templates, exact tensor shapes and trainable parameter counts, estimated FP32 parameter storage, and immutable versioned design records with fingerprints and JSON export.
- The design is a declarative blueprint, **not a trained or playable checkpoint**. No model training was run, and the original training project is preserved.
- Version labels and local tags make it easy to compare and recover releases.

## Version 2.1
- Separate Version Lab on port 8002 with responsive version sidebar, isolated release data, immutable tags and automatic safe switching.

## Version 2.2
- General visual graph editor replaces the fixed SONOX form as the default Studio. Add/connect/configure layers, edit multiple heads and revise saved graph designs. Exact SONOX editor remains available. No training or code execution.

## Version 2.3
- Drag graph blocks by their Move handles on mouse/touch; use arrow keys, reset auto arrange and save individual positions without altering architecture fingerprint.

## Version 3.0
- New training-design product stage: no-code SL/RL/checkpoint/evaluation workflow composition, portable reference training notebooks disabled by default, existing notebook cell editor and managed workflow import.

## Version 3.1
- Unified navy/graphite, cream and coral design system; real-data bento dashboard and selected architecture path animation. All original workflows retained and tested.

## Version 3.2
- Read notes beside any version: changes, rationale, validation, limitations, previous release and actual Git diff summary. No release switching required.

## Version 5.0

Owner-approved premium redesign: Obsidian visual system, grouped responsive navigation, compact research workspaces, licensed vector chess pieces and locally hosted fonts. The final release is gated on complete local verification.

- Review fix: enable bounded Zstandard preview for the exact Lichess November standard-rated archive; declare the pinned dependency, support the confirmed 8 MiB frame and safely reject oversized/invalid frames. Verified the real URL with a capped sample and all 108 Python tests. No original environment changes.

- Review refinements: visible evaluation strip, actual captures and net material advantage, reliable auto arrange, editable full-screen canvas with collapsible panels, quoted Windows PGN path handling, and venv-only launchers with isolated dependencies.
