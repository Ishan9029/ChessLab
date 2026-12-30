# ChessLab development journal

## 0. Origin and intent
ChessLab started as a chess application and research capstone. The existing SONOX engine is AlphaZero-inspired: a residual policy/value/material network uses a 19-plane position representation and 4,672 move indices, combined with MCTS for playing. Supervised training used rated chess games, followed by reinforcement-learning self-play. Already trained checkpoints and installed UCI engines are used by the application. The current work is **website-first, training later**.

Product goal: a platform on which researchers can build models without code, compare versions or independent competitors, reproduce experiments, find weaknesses with replayable evidence, and decide on a targeted improvement. An enjoyable, distinctive, responsive and understandable interface is a core requirement. Specific feature ideas and the existing green/dark palette are suggestions, rather than a fixed specification.

## 1. Version 1.0 — known-good foundation (24 Dec 2026)
**Problem:** changing a working local app with large dependencies, checkpoints, engines and game records could break existing functionality.
**Decision:** record the current source as Git baseline 63843af, keep main unchanged, exclude weights/binaries/venv/runtime data from version control, and build with separate Git worktrees from development. Use isolated dev and test history. No publishing or training while improving the website.
**Evidence:** eight existing tests passed; Stockfish 19 returned a legal move; the existing SONOX iteration-18 checkpoint loaded on CUDA and returned a legal Fast MCTS move in the baseline check.
**Limit:** this was a smoke test, not a strength or reproducibility study.

## 2. Version 1.1 — research workspace (24 Dec)
**Problem:** the original play-oriented UI did not make experiment setup or artifact discovery easy.
**Implementation:** research overview, local catalog of engine/checkpoint inventory, independent competitor selections and strength controls. Two versions of one model or independent engines can be selected.
**Evidence:** 11 Python tests plus frontend test and hidden Chrome desktop/mobile check; verified two actual checkpoint names can be selected independently.
**Limit:** no new strong-model claim; no training.

## 3. Version 1.2 — paired benchmark lab (24 Dec)
**Problem:** a single match is noisy, hard to reproduce, and may be unfair due to side assignment.
**Implementation:** a background local runner pairs games with alternating colors, independent selected presets, move limits, artifact SHA-256 fingerprints, progress, cancellation, scoring and exports. A ply-capped game is excluded rather than labeled a draw. Run metadata and game PGNs persist separately.
**Evidence:** 19 Python tests and frontend test; actual two-game CPU Stockfish match in hidden Chrome. Both reached 40-ply cap and were excluded, with no errors. True repetition draw tested separately.
**Limit:** no Elo estimates from tiny smoke runs; opening suites, fixed compute, hardware/seed records and uncertainty intervals are future work.

## 4. Version 1.3 — position diagnostics (24 Dec)
**Problem:** outcome totals alone do not show what a model missed.
**Implementation:** exact mate-in-one suite, eight legal positions in four motifs mirrored across colors. Rules verify every accepted mating move; report solved, legal miss, illegal move or engine error separately. Replay before/after and verified answers; export exact evidence.
**Evidence:** 24 Python tests plus frontend test, real Stockfish vs Stockfish diagnostic browser run with 8/8 per side and no illegal/errors.
**Limit:** not an overall strength measure. Broader tactical suites, endgames, candidate distributions and reference analysis remain.

## 5. Version 1.4 — board and spectator (25 Dec)
**Problem:** clock snapshots rebuilt the board every 400 ms, which could cause jank; it was unclear which piece moved; benchmark runs were not visible.
**Implementation:** clock and evaluation telemetry update in place, confirmed consecutive moves animate origin to destination (castling animates both); last move stays highlighted, file/rank labels and clearer replay/flip controls. Live benchmark viewer reads actual server snapshots after each accepted move, with final position stored alongside PGN. Polling may skip fast intermediate moves, never fabricates positions.
**Evidence:** 26 Python tests plus frontend test; browser smoke with actual pass-and-play, CPU Stockfish opponent, real paired benchmark game snapshots, responsive layouts, capture/castle, reduced motion and replay.
**Limit:** no new SONOX benchmark or training and no public deployment.

## 6. Version 1.5 — reliable board input (25 Dec)
**Problem:** owner reported that even a legal two-tap move sometimes did not register. Full board changes on selection could detach the clicked square before the browser dispatched its click.
**Implementation:** keep the actual 64 square nodes stable within a game; patch changed contents/classes. Native click/touch selection plus pointer drag; visible piece follows finger/cursor, invalid drop retains source/targets, confirmed legal move animates. Preserve origin and destination highlights. Prevent starting a second game while first is active. Responsive work checks very narrow phones through desktop.
**Evidence:** actual browser Input dispatch held mouse clicks across clock updates, verified identity of both square nodes, mouse drag, native touch taps and touch drag with ghost; verified legal moves, capture, castling, reduced motion, replay and earlier benchmark/diagnostic tests. All 26 Python plus frontend tests passed. Headless emulation checked 320–1440 pixels.
**Limit:** browser emulation is not a guarantee for every physical phone/browser combination. Reproduce reports with mode, color, starting and destination square.

## 7. Version 2.0 — design-stage Model Studio (25 Dec)
**Problem:** research workflows need model versioning and an understandable way to explore architecture before spending time on training. Code-only setup creates friction.
**Implementation:** design a supported SONOX residual architecture through a graphical editable topology. Templates provide common start points. Change width in increments of 16 (16–256 channels) and depth (0–24 residual blocks); locked board and head encodings maintain compatibility with the family. Backend validates a narrow declarative schema (no user code), computes tensor shapes/parameter counts from the existing actual model architecture, and hashes the architecture independent of its display name. New versions save immutable JSON with parent ID and revision number. Saved designs reopen and can be forked; exporting produces a reproducible declarative design, not runnable weights. UI uses a scoped navy/violet laboratory style as the first creative exploration, separate from the current global palette.
**Reasoning:** [empirical ML testing research](https://www.microsoft.com/en-us/research/publication/testing-machine-learning-systems-in-industry-an-empirical-study/) supports combining metrics and qualitative inspection; [experiment tracking](https://mlflow.org/docs/latest/tracking/) supports recording runs and artifacts; [visual neural-network configuration](https://www.sony.com/en/SonyInfo/News/Press/201708/17-073E/) and [Leela architecture](https://lczero.org/dev/old/nn/) provide precedents. They do not prove researchers prefer this exact interface, so involve users in later validation.
**Safety:** no weights created, changed, loaded or trained by Studio; no execution of arbitrary code or uploaded checkpoints. Existing engine network implementation is untouched.
**Verification:** all 41 Python tests and the frontend test passed. Parameter count and output shapes are compared against the actual PyTorch model on the meta device with no allocated weights; API validation, revision persistence and immutable export verified. Browser smoke covers the visual editing workflow and earlier play/benchmark/diagnostic features.
**Limit:** supported family only, not yet a free-form graph executor, training or statistical calibration. Next: expose controlled search presets and reproducible A/B experiments, diagnostic evidence links and richer design blocks after validation. Maintain original assets and history.


## 8. Version 2.1 — local Version Lab
**Problem:** comparing old and new versions manually required stopping and restarting the server and risked touching the original checkout.
**Implementation:** a separate local version-test environment at port 8002. The sidebar enumerates immutable annotated local Git tags, displays summaries and commit IDs, and starts the selected version in a detached worktree automatically. The same iframe is replaced with the selected release; optionally open the release full-screen. Each version has its own test SQLite and research data under chesslab-version-tests/data/<version>; no production or development game history is shared. All use existing local engine/model assets without copying or changing them; v1.0 requires a runtime-only compatibility adapter for model/engine paths because it predates the environment overrides. Loopback-only, CPU-only to avoid GPU competition. A running game or experiment prevents switching; if the lab cannot verify the old release is idle it leaves it untouched. Only lab-owned processes are stopped.
**Evidence:** 44 Python tests plus frontend test passed. Every tag v1.0 through v2.0 started from its exact commit and returned healthy home, Stockfish and checkpoint metadata; prior process automatically replaced. Real Chrome sidebar switched between baseline and latest and loaded their iframe; verified 1366 desktop and 390/320 mobile viewport. Unit tests forbid invalid tags and switching active/unreachable versions. Existing application tests retained.
**Limitation:** test sandbox uses current installed dependencies and assets, not historic versions of those assets. No public sharing, no GPU benchmark claims. When using the older baseline, historical text about Wi-Fi remains part of that exact version; the test server itself binds loopback only.

## 9. Version 2.2 — open architecture Model Studio
**Problem:** the first Model Studio constrained researchers to a single supported SONOX architecture. The goal is a model design workbench, not a SONOX configuration form.
**Implementation:** default Studio is now a general directed acyclic graph editor. Start empty or from an optional template; create inputs with configurable shape, add, connect, remove, label, and configure layer blocks visually; connect OUT to IN, reorder multi-input connections, and inspect inferred tensor shapes and parameter counts. Layer library spans spatial convolutions/pooling/residual/SE, linear, embedding, shape transforms, normalization and activations, additive/concatenation/multiplicative merges, attention/transformer, RNN/GRU/LSTM and custom-named outputs. The graphical canvas lays out branches and multi-head outputs; desktop drag-add and tap-add work, and compact mobile controls preserve access. Graphs can save drafts with explicit validation messages or validated immutable revisions; export JSON; the old exact SONOX editor remains available separately.
**Design decision:** a graph is declarative, independent of a fixed chess architecture. Static inference detects cycles, incompatible merges, missing connections, invalid kernels/axes/attention heads, and unused nodes. Operators have bounded dimensions and parameters for safe analysis. Shape and parameter counts are checked against actual PyTorch examples on the meta device, not allocated or trained models. Valid shape does not certify runtime compatibility or chess strength. Nonstandard operations, graph-to-runtime compiler and model/engine adapters are future extensions; no custom user Python execution.
**Preset research:** [Google DeepMind AlphaZero](https://deepmind.google/research/alphazero-and-muzero/) motivates dual policy/value heads, [Lc0 topology](https://lczero.org/dev/old/nn/) motivates residual, squeeze/excitation, and different policy/WDL dimensions, [Maia-3](https://github.com/CSSLab/maia3) motivates transformer experiments, and [Stockfish NNUE](https://stockfishchess.org/blog/2020/introducing-nnue-evaluation/) motivates an efficient dense evaluator. These are explicitly labeled **inspired / simplified educational starting graphs**, not exact checkpoint-compatible architectures. Additional template is an original recurrence experiment. Exact external model presets require a versioned public architecture specification and encoder/adapter validation; never misrepresent a simplified blueprint as compatible weights. [ONNX graph concepts](https://onnx.ai/onnx/intro/concepts.html) and [shape inference](https://onnx.ai/onnx/repo-docs/ShapeInference.html) are useful extensibility precedents.
**Evidence:** 53 Python tests plus frontend test passed. Compared actual PyTorch parameter counts for attention, transformers and recurrent blocks on the meta device; invalid cycle/shape/merge tests; actual isolated headless browser constructed a novel seven-node branched architecture from blank, changed convolution channels, connected graphical ports, verified concatenated 64-wide vector and exact count, saved a revision and tried transformer/NNUE-style templates. Responsive layout checked down to 320 px. Original game/benchmark/diagnostics and exact Studio regressions retained.
**Limit:** architecture design only; no arbitrary topology execution, encoder/move adapter, automatic weight conversion, statistical calibration or training. Planned: richer operator coverage, import of supported safe declarative graphs, configurable search strategy, exact vetted presets, and a compiler/testing layer once training is intentionally in scope.
## 10. Version 2.3 — movable architecture canvas
**Problem:** a fixed auto-layout could show topology but did not let a researcher arrange it visually.
**Implementation:** move handles on every block use Pointer Events for mouse/touch, real-time connection redraw and keyboard arrows. First move converts the existing automatic arrangement into free positioning; Auto arrange restores topological flow. Saved graph revisions include separate layout coordinates, which never change tensor inference or architecture SHA-256. The free canvas scrolls internally on narrow screens.
**Evidence:** 54 Python tests plus frontend test, real headless pointer drag, touch drag, arrow move and exact persisted position checks, no topology/hash changes; earlier website smoke passed.
**Limit:** visual arrangement is independent of connections. Repositioning is not rewiring; use OUT/IN to change computation.

## Release checklist for every next version
1. Read the existing architecture, check current branches and working trees; preserve any owner edits.
2. Choose the smallest complete milestone with a measurable acceptance condition. Create a feature worktree from the current verified development head.
3. Record the problem, proposed change, data/compatibility implications and explicit non-goals in this journal.
4. Develop and test in isolation. Test actual browser workflow, not merely syntax or a mock response.
5. Review diffs, run the regression suite and note exact verification limits. Commit a descriptive change. Merge only into clean development when safe.
6. Assign a new minor version for improvements within a stage or a major version for a new stage. Update release history, version label and annotated immutable local tag.
7. Refresh the local preview only if idle and identified as the managed process. Verify health. Leave original main unchanged.
