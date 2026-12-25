# ChessLab Research Platform — Product Roadmap

## Vision
A browser-based laboratory for chess-engine researchers: compare models, understand weaknesses, measure progress, and eventually design architectures visually. The immediate priority is the website, not training new models. Existing play modes, SONOX checkpoints, UCI engines, and saved games must remain usable.

## Working agreement
- The current `chesslab` checkout on main is the known-good app. The separate `chesslab-dev` development worktree is the experimental website; never overwrite main during development.
- Use small, reversible local commits. No remote, publishing, paid compute, dependency upgrades, new training runs, or changes to model weights/engine binaries/user history without an explicit decision.
- Every release must pass the [full quality gate](docs/RELEASE_QA.md): all new and existing workflows, five viewport widths, visual review, clear language, version labels and legacy record compatibility, using independent test data. Fix failures before the next iteration; record exactly what passed and remaining limitations.
- No fake benchmark numbers, mock dashboards presented as real, or Elo claims from insufficient games.
- Baseline (24 December 2026): existing eight tests passed; Stockfish 19 returned a legal move; SONOX iteration 18 loaded on CUDA and returned a legal move in Fast MCTS. Source baseline commit: 63843af. No real games altered.

## Product milestones

### 0 — Safe foundation (in progress)
- [x] Capture local source baseline; keep model weights, binaries, venv and game DB out of Git.
- [x] Separate development checkout.
- [x] Isolated runtime/test database and repeatable local start.
- [x] Baseline recorded, static asset startup guard and automated browser smoke coverage added.
- [ ] Audit engine/model license and security boundaries before any public build.

### 1 — Model comparison workspace (first usable research release)
- [ ] Model catalog: installed engine and checkpoint inventory, availability and compare shortcuts implemented; runtime health and version hashes later.
- [x] Independent engine/checkpoint/strength selection; actual version metadata saved (full real-engine match still to verify).
- [ ] Research-first overview, model library and responsive comparison setup implemented; arena and history polish pending. Original modes retained.
- [ ] Compare results by version; export PGN and run metadata. No manual copy/paste required.
- Acceptance: compare two local SONOX checkpoints and compare SONOX vs Stockfish, complete games, save/reopen results, and run regression tests.

### 2 — Reproducible benchmark lab
- [ ] Experiment specifications: immutable engine/checkpoint identifiers and hashes, opening suite/version, color-balanced pairs, fixed move/node/time budgets, hardware and software metadata, and seed where applicable.
- [ ] Single local worker, cancel, progress, error handling and explicit truncation implemented; durable multi-worker queue/pause later.
- [ ] Win/draw/loss, score, exclusions and average move latency with visual charts implemented; confidence intervals and calibrated benchmarks later.
- [ ] Durable local run manifests, PGN and JSON export implemented; CSV/replay later.
- Acceptance: run paired matches without leaving a browser open; a failed/cancelled run is clearly labeled; rerun with identical specification; scores match raw completed outcomes.

### 3 — Diagnostics and improvement
- [ ] Position-suite analysis: exact 8-position mate-in-one v1 suite, per-motif outcomes and board replay implemented. Broader tactics, endgames, opening/middlegame and reference-engine analysis later.
- [ ] Inspect model policy/value, candidate moves, search statistics where an adapter exposes them; label unavailable metrics.
- [ ] Contrast model A vs B and a fixed reference: errors, missed tactics, material/phase-specific performance, examples with board replay.
- [ ] Explain findings and propose targeted experiments; never claim a fix automatically improves strength.
- Acceptance: trace a reported weakness back to reproducible positions and export a diagnostic report.

### 4 — Visual model studio (design first; training later)
- [ ] Graph/blocks to define board input, convolution/residual/backbone blocks, policy and value heads; show tensor shapes and parameter counts.
- [ ] Validate connections/shapes, preview architecture, export a versioned declarative model specification. Begin with supported chess architectures and extend over time.
- [ ] Maintain clear distinction between architecture definition, checkpoint, inference configuration and training run.
- Acceptance: construct and validate a SONOX-style architecture without writing code; export a reproducible spec; no training required.

### 5 — Private beta, then public platform
- [ ] Accounts, isolated projects/artifact access, usage quotas, cancel/timeouts, resource scheduling and reliable persistent storage.
- [ ] Trusted engine adapter contract. Arbitrary user UCI executables and pickled checkpoints are untrusted; never execute them directly on the web host. Start with trusted platform engines/validated supported artifacts or a local worker. Design sandboxed per-job execution, strict input validation, size limits, network restrictions and explicit model licensing before permitting uploads.
- [ ] Hosted API + worker separation, durable task queue, database migrations, logs, backups, monitoring and cost controls. Decide local worker vs hosted CPU/GPU with owner before provisioning.
- [ ] Accessibility, responsive interaction, empty/loading/error states and polished design system; cross-browser and security testing.
- Acceptance: one researcher's data and compute cannot affect another's. Published beta only after owner approves access, costs and license/security review.

## Design north star
Research workstation, not a clone of a casual chess site. Clear hierarchy; spacious analysis boards and tables; comparison cards with meaningful metrics; consistent chart color and labels; fast keyboard-friendly controls. Prefer useful, accurate visualizations over decoration. Each screen should make the next research action obvious.

## Non-goals for the current phase
Training new models, public arbitrary-binary execution, publishing private weights, paid hosting, and an immediate full rewrite. Existing model-training folder remains untouched.

## Development status — 24 December 2026
- First website iteration: real local inventory, responsive research overview and side-by-side comparison configuration. Separate dev database and source-only worktree.
- Verification: Python tests 11/11 (including 8 original); JavaScript test 1/1; actual isolated headless Chrome test passed on desktop and mobile, including selecting two real SONOX checkpoint names. No live engine match or training during Minecraft play. No merge to main.
- Next milestone: durable benchmark runs with color balancing, status/cancel, outcome statistics and reproducible manifests.

## Benchmark feature status — 24 December 2026
- Local color-paired job runner, exact independent checkpoint inputs, artifact SHA-256, preset metadata, persistent run manifests, cancellation and resource conflict safeguards. Initial position only; no calibrated Elo/strength claim.
- Test verification: all 19 Python tests and frontend test passed, including mock wins, draws/exclusions, persistence and cancellation. Headless Chrome drove a real two-game, CPU-only Stockfish benchmark. Both hit the 40-ply limit and were correctly excluded, no errors. No GPU/model training or original saved-game modification. Full SONOX benchmark, multi-user worker isolation, opening suites, and diagnostics remain pending.

## Diagnostic feature status - 24 December 2026
- Added exact tactical suite (4 motifs mirrored across colors), independent competitors, rules-verified accepted mates, saved JSON evidence, per-position replay, legal-miss vs illegal/error separation, and cancellation/resource conflict safeguards. The suite is not an Elo measure or general engine-strength claim.
- Verified 24 Python tests and frontend test. Headless browser used CPU-only Stockfish on both sides (8/8 each), exercised replay of a verified mate and black position, checked responsive layout, and reran the earlier benchmark. No model training or heavy GPU tasks. Real SONOX diagnostics and broader suites are unverified/deferred.

## Experience release - 25 December 2026
- Owner's product direction: make ChessLab fun, approachable, and productive for researchers. A pleasant responsive game board and live benchmark viewing come first. No-code model design and configurable search/calibration, evidence-based diagnostics and repeatable improvement are the larger goals. Specific suggestions and dark/green colors are not rigid specifications; validate with actual use and research. Preserve the known-good application and defer training.
- The old game view rebuilt the DOM on every 400 ms WebSocket clock snapshot. The game view now updates clock/engine telemetry in place, animates confirmed consecutive moves (including castling), persists origin/destination marks, gives legal capture indicators and coordinates, supports manual flip and move replay, and respects reduced-motion preferences. No client-side prediction of a move result.
- Benchmark spectator reads server-authoritative FEN, game number, ply, turn, and SAN/UCI. An in-process snapshot updates every legal move, without saving to disk every ply. The last position is persisted alongside the final PGN, and the viewer can recover via ordinary polling after a page refresh. Fast matches may skip visual steps: no fabricated intermediate move. Full historical replay, including pinned replay during a running benchmark, remains planned.
- Regression: 26 Python tests, frontend tests, Chrome pass-and-play and CPU Stockfish play, board identity across clock updates, confirmed move/castle animations, reduced motion/capture, replay and live, mobile/desktop, paired benchmark live snapshot and final position, both diagnostic competitors. No model training, GPU inference, real history or original changes.
- Version control: the feature is developed on a dedicated branch/worktree, tested against the existing suite, and fast-forwarded only into the development branch if clean. The main baseline (63843af) remains immutable. Each commit is a reviewable release; use git log and git diff for change audit; rollback by checking out the previous known-good development commit in a separate worktree or reverting the offending commit, not resetting somebody's working changes. No remote publication.

## Research-informed product backlog
- [Testing ML systems in industry (empirical study)](https://www.microsoft.com/en-us/research/publication/testing-machine-learning-systems-in-industry-an-empirical-study/): metrics and qualitative inspection are complementary; regressions may be difficult to isolate. Connect a surprising chess move to evidence, compare candidates and propose a one-variable experiment. Do not assert an architectural flaw from one result.
- [Experiment management mixed-methods study](https://research.chalmers.se/en/publication/544636) and [MLflow Tracking](https://mlflow.org/docs/latest/tracking/): capture configuration, checkpoint hashes, environment, results and artifacts automatically, group related runs and make one-change reruns easy.
- [Stockfish Fishtest](https://official-stockfish.github.io/docs/fishtest-wiki/Creating-my-first-test.html): controlled testing is a precedent for paired opening suites, statistical uncertainty and reproducibility rather than unreliable Elo from a few matches.
- [Lichess Broadcast](https://lichess.org/broadcast/help): live board viewing is a usability baseline. ChessLab should differentiate with benchmark-to-diagnostic evidence and comparable experiments. [Reduced motion](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/At-rules/@media/prefers-reduced-motion) and [animation performance](https://web.dev/articles/animations-guide): motion should be optional and transform-based.
- [Sony Neural Network Console](https://www.sony.com/en/SonyInfo/News/Press/201708/17-073E/) and [Leela topology](https://lczero.org/dev/old/nn/): a visual graph is a useful design precedent, not proof that all researchers prefer drag-and-drop. First Studio slice should let people fork a supported board-input/trunk/policy-value template, edit blocks visually, see tensor shape and parameter count changes, validate and save versioned declarative specs with no training. Separate model architecture, checkpoint weights, inference/search knobs and statistical probability calibration. Real model calibration needs held-out evidence.
- Next milestones: Model Studio foundation (design only), richer benchmark replay and evidence-driven diagnostics, immutable experiment configurations and comparable runs; global design system exploration after usability checks. Public access, paid compute and arbitrary binaries remain deferred pending security and licensing review.

## Board input follow-up - 25 December 2026
- Owner reported that occasionally a legal move did not register after tapping piece and destination. Full board replacements (including on selection) could detach a square between pointer down and pointer up. Retain the same 64 square nodes for a game, patch only changed children/class/status, and keep clock telemetry separate. This removes that concrete input-loss mechanism; further reports should log mode, board/turn and exact move.
- Native two-tap selection with a persistent selection highlight, legal target and capture marks; mouse, touch and pen drag via Pointer Events, a visible piece follows pointer, valid drop submits exactly one server-authoritative move, invalid drop keeps legal choices visible. Reduced-motion preferences and confirmed origin-to-destination animation retained. Dragging consumes touch only on current legal source squares; outside board users can still scroll.
- Verified real browser mouse down held across 400 ms clock snapshots and release, same square nodes across selection, mouse drag with visible ghost, native touch taps and touch drag with ghost, legal capture/castle, animation/reduced motion, replay, flip, CPU Stockfish human game, real benchmark and diagnostics; 320, 360, 390, 412, 768 mobile/tablet and 1024, 1366, 1440 desktop viewport checks. No claim of native-device cross-browser verification; user testing welcome.

## Model Studio and version control - 25 December 2026
- Version 2.0 starts the model-building product stage: templates, visual topology/inspector, exact supported architecture counts and outputs, design validation, immutable saved revision records (parent linkage and SHA-256), JSON export. No training, playable weights or arbitrary upload execution. Visual design direction is open; the new Studio experiments with a navy/violet workspace.
- Historical annotated release tags v1.0–v1.5 map to verified milestones. Subsequent releases will be minor within a stage and major for new product stages. See CHANGELOG.md and docs/DEVELOPMENT_JOURNAL.md for origin, rationale, implementation, evidence and limits; docs/ARCHITECTURE.md for system and workflow.

## Version Lab - 25 December 2026
- Independent release-switching sandbox with annotated version tags, CPU-only loopback process, test-only data by tag and safety checks. Version 2.1 improves the development and QA workflow without altering original main.

## Open Model Studio - 25 December 2026
- Scope clarified: architecture workbench must not restrict users to SONOX or existing model types. Default general DAG editor provides supported layers, shape validation, editable research-inspired presets and versioned graph drafts. Exact family editor remains available. Arbitrary executable graph/code, exact external checkpoint adapters and training not yet implemented.

## Training design and visual direction - 25 December 2026
- Major v3.0 introduces visual configurable supervised/self-play pipeline, external training notebook generation and local notebook import/export. Training execution remains deferred. Supported current adapter is 19-plane / 4672 policy, optional value and code-free graph configuration; arbitrary Python remains as editable notebook cells, not magically inferred.
- The owner supplied actual design references: see docs/DESIGN_DIRECTION.md for observed bento dashboards, restrained accent and luminous meaningful graph animation. Next design system iteration should use these references.

## Design system release - 25 December 2026
- Version 3.1 unifies the UI palette, navigation, responsive game board and build/test workspaces. Overview uses actual local APIs for bento cards and research activity; graph traces represent actual selections, with reduced-motion support. See design direction and release journal.

## Release notes viewer - 25 December 2026
- Version 3.2 adds in-app version rationale, prior version and source diff summary to the local test environment. Maintained journal and changelog remain canonical documentation.

## Benchmark evidence and continuous improvement - 25 December 2026
- v3.3 adds full recorded-game PGN replay and descriptive per-color/fully-scored-pair metrics. Existing feature regression suite rechecked; see journal for specific coverage. Future: controlled opening suites, repeatable run configurations, uncertainty and reference engine diagnostics; evaluate graph viewport zoom/minimap and safe architecture editing ergonomics. Continuous improvement should be evidence-led, preserve old releases, and prioritize meaningful user workflows over cosmetic churn.

## Graph navigation - 25 December 2026
- v3.4 adds view-only zoom, fit/reset, layer focus and minimap, validated on desktop and mobile. Next work includes richer diagnostics and precise researcher workflows; further visual editor improvements should focus on undo/redo, complex graph organization and safe editing. Development proceeds in owner-started active sessions, not a daily routine.

## Exact diagnostic expansion - 25 December 2026
- v3.5 provides 20 synthetic positions across three rule-verified suites, including all legal replies for mate-in-two and one-ply mate defense; inspect counterexamples and proof continuations. Broader position distributions, reference-engine graded analysis and controlled reproducible suite extensions remain important.

## Controlled opening plans - 25 December 2026
- v3.6 exposes deterministic versioned opening plans with color-reversed identical prefixes, coverage, engine-only budgets and PGN evidence; further statistical design, richer curated suites and one-change run configuration reuse remain planned.

## Reversible editing - 25 December 2026
- v3.7 provides undo/redo for meaningful in-session graph edits, preserving immutable saved design lineage. Next: reusable experiment configuration and researcher-focused navigation/dataset tooling.

## Experiment lineage and unified research platform - 25 December 2026
- v3.8 provides one-change follow-up benchmark settings, source lineage and artifact comparison. The owner clarified ChessLab should unify the entire chess ML development lifecycle: architecture, dataset preparation, training configuration (execution deferred), evaluation, controlled benchmarking, diagnosis, model versioning and improvement. Dataset preparation is a key next workspace; build locally and preserve isolation.


### Dataset preparation stage
- [x] Bounded local PGN inspection, eligibility and duplicate review, reproducible whole-game split, clean PGN exports and inspection report; integrated with the reference notebook's split convention.
- [x] Explicit prepared-data link to a supervised stage, editable local path, separate data seed and exact input preflight in generated notebooks.
- [x] Public Hugging Face dataset link/API preview, configurable PGN/moves column mapping and bounded streaming in an exported notebook without a full local dataset download.
- [x] Direct public HTTPS PGN/gzip/Zstandard/ZIP links, bounded sequential reads and ZIP partial-file access in notebook; optional no-training source probe.
- [x] Bounded official Lichess archive sample preview inside Data with clean PGN/export and no arbitrary server URL fetching.
- [ ] Streaming full-data batch training (rather than bounded encoded position buffering), secure private dataset credentials, full-dataset profiling, incremental progress and cancel, dataset version catalog and stronger cross-split position leakage diagnostics. Keep provenance and licensing explicit.
- Acceptance: import a controlled game sample, explain exact exclusions, export actual legal PGN and reproduce its split in a generated notebook without starting training.