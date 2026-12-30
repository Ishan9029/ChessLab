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
| 5.1 | v5.1 | Anonymous browser workspaces with isolated games, history, saved models, benchmarks and diagnostics; no sign-in |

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


## Public release preparation

# Changelog

## v1.4 — board continuity and live benchmarking

- Preserved board interaction across clock updates and added clear last-move visuals, replay and board flipping.
- Added the authoritative live spectator board for benchmark games and final snapshots consistent with exported PGN.
- Carried forward no fixed game cap, shared hosted engine, bounded research jobs and hiding unavailable engines.
- Previous v1.3-hosted verified eight tactical positions per competitor and independent play.
- Local QA: 31 Python regressions, two JavaScript checks, full and public browser workflows with real Stockfish, paired benchmark spectator snapshots and diagnostic evidence. Deployment deferred until 5.0 at owner request.

## v1.3 — tactical diagnostics

- Added eight exact mate-in-one positions across four mirrored motifs, independent presets, per-position outcomes, replay and JSON evidence.
- Retained the public shared-engine scheduler and nonblocking regular play. Public diagnostic runs have quick presets and a bounded runtime.
- Previous 1.2 hosted release preserved as v1.2-hosted; its real paired benchmark and concurrent play passed on Render.
- Local QA: 29 Python regressions, two JavaScript checks, full and hosted desktop/mobile browser workflows; two 8/8 real Stockfish diagnostics with no illegal/error results per mode, and verified evidence replay.

## v1.2 — paired benchmark lab

- Real paired benchmark jobs alternate colors; retain result counts, observed latency, SHA-256 artifacts, PGN and JSON manifests.
- Truncations, errors and cancellations remain excluded from scores.
- Public free demo shares its Stockfish process between games and benchmark searches. Regular play remains available during a public benchmark; full-sized experiments remain local.
- The exact previous deployment is preserved as v1.1-hosted; three simultaneous games were verified on Render.
- Local QA: 23 Python regressions, two JavaScript checks, full and public desktop/mobile browser checks; two real color-balanced Stockfish benchmark games in each mode, no errors and truthful truncation reporting.

## v1.1 — research workspace

- Added a research-oriented overview, model inventory, and independent comparison selection.
- Preserves exact checkpoint and strength settings when saving games; missing checkpoint errors no longer silently choose a different model.
- Hosted demo: removed the fixed game-count limit and shared a single Stockfish process across games, with isolated game tokens and serialized engine operations.
- Retained public-demo nickname escaping, hidden unavailable models, abandoned-session cleanup, and the CPU-only free deployment.
- Local QA: 14 automated Python cases, two JavaScript checks, desktop/mobile browser tests with local checkpoint inventory and public-only catalog, three simultaneous real Stockfish games using one process.

## v1.0 — initial ChessLab release

- Browser chess with pass-and-play, engine opponents, engine-versus-engine arena, clocks, history and evaluation.
- Local UCI engine registry and optional SONOX neural checkpoint integration.
- REST and WebSocket backend with FastAPI and SQLite history.

### Public deployment preparation (v1.0)

- Added an isolated CPU-only Docker build, free Render configuration and explicit public-demo limits.
- Documented local setup, optional model and engine installation, and public-demo limitations.
- Excluded private data, secrets, models, third-party binaries, dependencies and environments from Git and Docker.
- Escaped rendered user-controlled text and PGN; limited engine memory and abandoned sessions for the public demonstration.
- Original historical v1.0 tag is retained without modification.
- Hosted release: [live demo](https://chesslab-avzx.onrender.com/), exact deployment commit `a191982`. Nine Python regression tests, markup/PGN test and local Stockfish checks passed; public HTTPS health, homepage and a Stockfish WebSocket game were verified. Free Render plan, manual deploys, one live game at a time.


- Intermediate versions 1.4 through 4.4 were published in chronological order, without individual Render deployments. Version 5.0 preserves the owner-approved local design and includes bounded public demo compatibility.

- Publication QA: 119 Python tests, two frontend tests, public markup escaping and clipboard check. The original local real-browser gate exercised board interaction, real CPU neural and Stockfish games, benchmark replay and lineage, diagnostics, both Studio editors, notebooks and PGN/Hub/archive workflows. The remaining fullscreen keyboard focus defect was corrected and the targeted full-screen regression passed. Public browser verification covered 45 screen/width checks, real Stockfish play, paired benchmark and diagnostics, Studio save, training catalog and bounded data inspection; focused fullscreen verification added 10 screen/width checks. No model training or global dependency changes.

## Version 5.1 — anonymous private workspaces

- A server-issued, signed, HttpOnly browser cookie selects a separate temporary workspace. Every browser has its own SQLite file, game manager, graph and architecture records, benchmark and diagnostic stores. Old unowned public records are never reused. Local use retains its original history.
- All record lookup, replay, export, cancellation and WebSocket routes enforce the workspace boundary. Research compute remains globally bounded on the free instance. No accounts, login or device fingerprinting.
- Browser cookie loss, expiry or service restart can start a new workspace; export important work. Private here means isolated from other app visitors, not an authenticated or durable cloud account.
- QA: 124 Python regression checks, two JavaScript tests, public markup test, 45 hosted-mode and 195 local browser screen/width checks. Verified physical SQLite separation, cross-visitor IDs, exports, cancellation, parent revisions, WebSockets, and cookie forgery.
