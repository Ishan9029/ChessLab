# Architecture and contributor guide

## System overview
```
Browser (static/index.html, app.js, styles.css)
  | REST                     | WebSocket for live play
  v                          v
FastAPI (server/main.py)
  |                       server/sessions.py -- GameManager / seats
  |                         | core/game -- legal chess, clocks, replay
  |                         | core/engine -- UCI and SONOX adapters
  |-- server/registry.py -- installed engines/checkpoint metadata
  |-- server/benchmarks.py -- background paired matches, live snapshots/PGN
  |-- server/diagnostics.py -- exact position suite and verified replay evidence
  |-- server/studio.py -- design schema, tensor/parameter analysis, immutable revisions
  |-- server/db.py -- live game history
  v
Isolated local data (SQLite + benchmark/diagnostic/design JSON)
```

The public website is a future stage; this is a local private development preview. No arbitrary user code, new executable uploads or untrusted model loading has been added. The existing local engine loader is for trusted installed checkpoints and requires a security review before public use.

## Workflows
### Play modes
Setup → POST /api/games → game ID/initial state → WebSocket /ws/games/{id} → server legal moves and authoritative state → board patch, move animation and telemetry → terminal history. The frontend does not mutate the chess board optimistically, and a pending move blocks duplicate input until the server responds. Clock-only updates do not replace squares. Tap and mouse/touch drag select legal destinations; keyboard button activation works. Promotion is selected explicitly.

### Benchmark lab
Choose independent competitors and presets → POST /api/benchmarks → single background worker → paired starting-position games, alternating A/B colors → rules-checked moves → in-memory live position snapshot + progress → completed game PGN, result and artifact fingerprints persisted → compare score, exclusions and latency → export. GET run manifest includes spectator state; view polls without changing worker execution. Truncated and failed games are not wins/draws.

### Diagnostics
Choose competitors and versioned exact suite → POST /api/diagnostics → compare legal chosen moves with all rules-verified accepted mates → persist exact FEN, choices, timings and status → replay and export. Diagnose observed failures, not speculative causes in weights.

### Model Studio
Choose/fork template → adjust convolution width/depth → POST /api/studio/validate → fixed input/move encoding, tensor output dimensions and exact trainable parameter count → POST /api/studio/designs → immutable UUID, parent revision and architecture SHA-256 → reopen or export. The design family follows core/engine/alphazero/model.py; metadata analysis does not allocate or execute user-provided neural networks. The actual model is not trained or saved. This separates architecture definition from weights, inference/search calibration and training.

## Start the development website (Windows)
From the ChessLab project parent directory:
```powershell
cd chesslab-dev
.\scripts\run-dev.ps1
```
Open http://127.0.0.1:8001. Keep the terminal open; Ctrl+C stops the process. If preview is already running, use the link directly. The launcher uses the adjacent original chesslab virtual environment and model/engine directories, and **data/dev-games.sqlite3**, not the original game history. Test runs use a temporary database. No new dependencies are installed automatically.

## Repository layout and safety
- `main / v1.0`: baseline source, remains available as the original application.
- `development`: latest validated experimental website. Feature branches are built in separate Git worktrees. All work and tags are local as of version 2.0.
- `core/`: game rules and adapters; model/training compatibility matters. Do not change encoder shapes or the existing network definition without explicit migration planning.
- `server/`: API, isolated game and research records, worker scheduling.
- `static/`: framework-free browser UI and piece assets, no build step required.
- `tests/`: Python regression suite, `test_frontend.cjs` for independent engine selection. `scripts/smoke-browser.py` drives an actual hidden Chrome instance against an isolated temporary local server. No screen interaction or training.
- `PROJECT_ROADMAP.md`: product direction, milestone scope and research links; `CHANGELOG.md`: version history; `docs/DEVELOPMENT_JOURNAL.md`: decisions/evidence/limits.
- `model/`, installed engine binaries, virtual environments, runtime `data/`, logs and user secrets are excluded by Git. Keep them in place. Do not commit private checkpoints or credentials.

### Verification commands (run from a feature worktree)
```powershell
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:CUDA_VISIBLE_DEVICES = '-1'
& '..\chesslab\venv\Scripts\python.exe' -B -m pytest tests -q -p no:cacheprovider
node --check static/app.js
node --test tests/test_frontend.cjs
& '..\chesslab\venv\Scripts\python.exe' -B scripts\smoke-browser.py
git diff --check
```
The headless browser smoke requires installed Chrome and the existing local engine/checkpoint metadata. It sets its own isolated database, CPU-only engine runs, a disposable browser profile and a random local port. It does not alter the user's personal saved games.

### Version control and change control
`git tag -n` lists local released versions; `git log --oneline --decorate` shows the complete history; `git diff v1.4..v1.5` reviews a specific release delta. To run an earlier release without modifying current development, create a new worktree from the desired tag and launch its supported entry point with isolated history. The initial v1.0 is the original baseline and predates the dev launcher. Do not reset or force-push branches, move tags, or delete local changes. Revert a faulty commit in a new feature branch, run tests and assign a fresh release. Public deployment, authentication, quotas, secure artifact execution, licensing and hosted-versus-local compute are explicit future decisions.

## Compare released versions: Version Lab (v2.1)
From chesslab-dev, run:
```powershell
.\scripts\run-version-lab.ps1
```
Open **http://127.0.0.1:8002**. Version Lab shows each annotated local Git version in a sidebar, starts the selected release automatically, and displays its actual browser app. Use “Open full screen” to view the release without the sidebar. On mobile the versions become horizontally scrollable tabs. Complete or cancel any active game/experiment before choosing another version. The lab starts only one tagged release at once, automatically stops the idle previous lab-owned server, and does not stop the separately running dev preview on port 8001.

Version worktrees and per-release test records are maintained in the sibling chesslab-version-tests folder. A later version appears after its tag is created (refresh the lab page or return focus). Test data is preserved on switching. Every version keeps its own local game history, benchmark runs, diagnostic runs and designs. The original model files/engine binaries and installed venv are reused read-only. The lab uses CPU for evaluation and local loopback only; the direct dev launcher is separate. Press Ctrl+C in the lab launcher to stop it; its currently running test instance is closed too. No public exposure.

`scripts/version_lab.py` verifies tag names and resolved pinned worktrees, launches existing releases through `scripts/release_bootstrap.py`, and refuses to overwrite a changed checkout. `scripts/version_lab.html` is the independent version-selection shell. `scripts/smoke-version-lab.py` tests the running local lab; run only when no test game or experiment is underway. `tests/test_version_lab.py` checks switch safety.

### General Model Studio (v2.2)
The default Studio now builds a free-form directed acyclic graph. The user chooses an input shape or multiple inputs, constructs layer blocks, branches/merges, reconnects and reorders inputs and names outputs. Click a node and configure it in the inspector. The library supports 31 common operator blocks including spatial, dense, recurrence, attention and basic graph merges; exact operator definitions are in server/graph_studio.py. Create from scratch or select a clearly labeled research-inspired template. Exact SONOX Editor is an optional specialist tool preserving the v2.0 workflow. POST /api/graph/validate infers shapes and counts parameters without loading neural weights. POST /api/graph/designs persists a safe declarative graph record under graphs/ with immutable ID, parent revision, SHA-256, and validation status. Incomplete designs can save as drafts with diagnostics. GET returns prior revisions/export JSON. No graph executes arbitrary code or trains a model.

Version 2.3 persists a graph's visual coordinates separately from its computational definition. Drag a Move handle or use arrow keys; Auto arrange resets positions. Architecture fingerprints deliberately exclude layout and labels.

### Training Workflow and notebook round-trip (v3.0)
Training is a separate visual stage composer reachable from Studio or top navigation. A managed reference workflow specifies exact SONOX or a validated general graph, seed/device, optional trusted checkpoint, output directory and an ordered set of supervised learning, MCTS self-play RL, held-out evaluation and checkpoint stages. POST /api/training/validate returns clear adapter/order/settings findings; POST /api/training/notebook generates a Jupyter v4 JSON notebook. The browser downloads the document as .ipynb. No code executes on the server. server/training_studio.py owns the safe schema and generator; server/notebook_runtime.py supplies portable Python definitions included inline with the existing chess encoder and model definition. Only supported 19-plane/4672-policy graphs with matching input/output roles export to this reference trainer. Self-play also requires scalar value. Distinct board encoders/policy mappings and other training objectives require later adapters.
The imported notebook editor reads a user-selected local .ipynb (up to 25 MiB, up to 1000 cells) in the browser and preserves unmodified source, metadata and outputs. Reorder/edit/remove cells or add notes; download a new file. For managed ChessLab notebooks, metadata includes a portable workflow and generated cell hashes, so the user can explicitly extract settings into the workflow designer. Arbitrary imported code is never run or auto-parsed as a reliable training graph; custom source edits are retained in the original editor, not silently applied to regenerated workflows.

### Version Lab release notes (v3.2)
Each version has a separate Notes button; GET /api/release-notes/{version} returns structured release sections from the current journal/changelog and read-only Git metadata/diff with the adjacent preceding tag. The dialog is independent of the running iframe. No start/stop/replace occurs just to read notes.

### Benchmark evidence (v3.3)
GET /api/benchmarks/{run_id}/games/{game_number}/replay parses the stored game PGN into legal FEN/SAN/UCI snapshots, checks the recorded ply count and final FEN where available, and returns only recorded positions. It does not launch an engine or change run data. Benchmark detail responses derive per-color score and complete-pair coverage from actual outcomes. The replay panel is separate from the live spectator and appears for recorded games when the run is no longer active. Existing JSON manifests and PGN exports remain compatible.

### Graph viewport (v3.4)
The visual canvas now has a bounded internally scrollable viewport, layout-aware zoom, fit/reset, layer jump and interactive overview map. Viewport zoom and scroll do not enter the saved graph or architecture fingerprint. Screen-to-layout transforms normalize pointer movement and SVG connector coordinates at the current scale. Node positions remain logical pixels.

### Multi-objective position diagnostics (v3.5)
GET /api/diagnostics includes suite catalog; POST accepts a versioned suite ID with mate-in-one-v1 default. The rules-based original/synthetic fixtures are mirrored by color. Mate-in-two proofs enumerate all legal defending replies, and the immediate-mate defense suite accepts moves with no immediate opposing mate. Saved JSON includes objective, accepted moves, proof branches and counterexample where relevant; UI reads evidence without rerunning analysis.

### Opening-paired benchmark plans (v3.6)
GET /api/benchmarks lists opening_suites; POST accepts opening_suite (initial-v1 default). Each immutable run embeds a deterministic ordered opening_plan, full legal prefix and exact start FEN per color-swapped pair. Engine search begins after the prefix, with max_plies applying only to generated engine moves; all moves remain in PGN and replay. New manifests include engine_plies, opening metadata and book_plies while preserving historical replay compatibility.

### Reversible graph edits (v3.7)
Model Studio keeps in-memory bounded past/future snapshots of the declarative graph, selected layer and template, excluding the revision parent. Undo/redo reconstructs a draft using the current saved parent, revalidates through the existing endpoint, and never changes persisted graph records. Template/revision replacement clears in-session edit history. Graph scale is independent of content.

### Benchmark experiment lineage (v3.8)
A source run can be copied into the form without starting games. The POST benchmark request optionally includes source_run_id referencing a saved inactive benchmark; the server derives configuration deltas against its manifest and, after actual artifact fingerprinting, records primary artifact match status. Source metadata is copied into a new immutable manifest. The original remains unchanged.

### Quality, terminology and game archive (v3.9)
APP_VERSION in static/app.js is the shared version label for navigation and Overview. Human-readable engine/checkpoint/template titles are presentation metadata only: stable engine IDs, exact filenames, graph/operator IDs and exported artifacts remain authoritative. Game history queries expose existing engine IDs in addition to prior fields; no schema migration is required. The browser reads saved PGN records without changing them. The [release quality gate](RELEASE_QA.md) applies to all future candidate releases.

### Dataset inspection and export (v4.0)
Data uses a bounded .pgn file prefix (up to 512 KiB) read by the browser into a base64 JSON request to local POST /api/datasets/inspect. server/datasets.py parses at most 250 games, checks supported standard starts, actual mainline result token, legal non-null moves, terminal result consistency, and length. It drops a potentially partial final game at a sample boundary. It groups exact mainline move-sequence fingerprints, discards conflicting result groups, filters on outcome, length and both ratings, and retains one eligible representation of each duplicate group. It returns in-memory sample counts, explicit exclusions, deterministic whole-game assignment using the same random.Random(seed) algorithm as generated notebooks, cleaned mainline PGNs and a portable inspection JSON with sample/export hashes. No files are written by the endpoint, no external data is fetched, and no training is executed. PGN parsing is intentionally limited to parseable legal mainlines, not a strict complete PGN grammar/certification. Source names and comments are not included in cleaned PGN. Browser downloads never overwrite the original source.

### Prepared dataset binding (v4.1)
A Data inspection result can be downloaded and reviewed in Training Studio. The browser holds only binding metadata in the pending handoff and explicitly applies it to a chosen existing supervised stage or prepends a new one; other stage settings remain unchanged. DatasetBinding on TrainingStage is optional and additive: existing workflow/notebook metadata lacking it is accepted. It records source sample hash, cleaned-file byte count and SHA-256, sample/full flag, exact split seed and game/position counts. The default PGN path is the downloaded filename and is editable. A linked split has its own seed independent of the model initialization/training seed; incompatible validation fraction or insufficient position limit blocks export until restored or unlinked. The server validates metadata and generates a notebook but never opens the file. When and only when the owner enables training in Jupyter, the notebook preflights all linked inputs before initializing a model, reads the exact bounded bytes again at the supervised stage, validates SHA-256 and number of encoded train/validation positions, and fails closed on mismatches. Unlinked stages retain the existing streaming PGN reader.

### Public Hub data source (v4.2)
Data exposes local PGN and public dataset API modes. HubSource validates repository IDs or exact Hugging Face dataset page links, subset, split, revision, row limit, PGN/movetext mapping, outcome/rating/length filters and independent data seed. POST /api/datasets/hub-preview constructs a query solely to the public datasets-server.huggingface.co/first-rows endpoint, disables redirects and credentials, bounds response bytes and converted sample, skips truncated/unconvertible rows and passes mapped PGN to the existing inspection parser. It returns only preview statistics and the existing clean sample exports; the preview is always labeled a sample, not a pinned/full dataset. POST /api/datasets/hub-validate checks source metadata without contacting the network. Optional TrainingStage.hub_source is mutually exclusive with a cleaned-file binding. The explicit review panel links the source to a selected supervised stage while retaining other settings and the prior local path. Notebook export embeds a plain Python row adapter; only user-enabled Jupyter training uses the optional datasets library with streaming=True, token=False, repository code disabled, revision selection and consumer-side bounded row/position counts. The loader supports Datasets 3.x explicit script opt-out and Datasets 4.x where repository scripts were removed. The adapter accepts a complete PGN column or moves/result/rating columns, checks legal mainlines and declared results, deduplicates exact sequences, fails on observed conflicting duplicates and assigns groups to a split by salted sequence hash. The preview cleaned sample uses the existing local split convention, not the stream assignment; the UI makes this distinction. Streaming is a bounded-reference trainer, not unlimited out-of-core distributed learning.

### Direct public archive source (v4.3)
Data offers an explicit direct-file mode, validating public HTTPS file URL metadata, PGN/gzip/Zstandard/ZIP format, optional named PGN member, compressed download budget, expanded-text budget, maximum games, filters and data split seed. POST /api/datasets/archive-validate is intentionally metadata-only: it never resolves or fetches arbitrary user URLs from the web server. Optional TrainingStage.archive_source is mutually exclusive with Hub streaming and exact prepared-file binding. Applying a reviewed link retains the prior local path and other model/stage configuration. The exported notebook embeds the archive reader. Only explicit CHECK_REMOTE_DATA or RUN_TRAINING in Jupyter opens a network connection. URL checks reject credentials, query-token input, local/IP destinations and non-HTTPS; the reader validates public resolved addresses and redirects. Direct PGN/gzip/Zstandard read sequentially under separate compressed and expanded byte limits. ZIP uses a seekable HTTP range adapter with exact 206/Content-Range validation, a bounded range cache, maximum single read, stable length/validator checks and no fallback to full download. Only a selected PGN member is read; no extraction. Parser drops an incomplete budget tail, enforces legal standard games, filters and a deterministic game-level split/duplicate check. The consumer also respects game and encoded-position limits. A separate disabled-by-default connectivity probe reads at most ten games/rows and smaller byte budgets, prints eligible counts, and never initializes a model. Zstandard requires the optional zstandard package on the notebook environment; private/gated/signed credential URLs and unsupported range servers are not silently accepted. Byte budgets count reader payload, not protocol overhead; remote data is mutable unless pinned by external immutable version/fingerprint.

### In-site official archive preview (v4.4)
POST /api/datasets/archive-preview accepts ArchiveSource only for exact monthly ZIP/Zstandard PGN paths on database.lichess.org, matches the format extension, verifies public DNS and disallows redirects. Arbitrary direct file links remain metadata-only on the web backend and run in the user's explicit notebook probe. The official preview reuses bounded archive streaming: maximum 2 MiB compressed payload, 1 MiB expanded reads and 512 KiB decoded UTF-8 PGN sample, with lower user budgets honored. The PGN inspector has an explicit force_prefix mode so an incomplete final game is excluded even when a byte limit is reached before a normal sample-size limit. The source report identifies the decoded sample hash, exact official URL, truncation and limits without fabricating the uncompressed source size. The UI differentiates archive sample statistics from the notebook stream split and permits a clean sample export or direct streaming link. Missing local Zstandard support is reported, not silently installed; official ZIP preview and separately verified Hub API remain available.
### Obsidian design and runtime isolation (v5.0)
The normal Studio and full-screen Studio use the same mutable in-browser graph draft and immutable saved revisions. A fullscreen workspace changes viewport/panel state only; the library, inspector, drag, connect, validation, undo, save and data contracts are shared. Hiding both panels compacts automatic graph cards without translating saved manual coordinates. Native fullscreen is optional; viewport-only fallback is supported. Live-game snapshots carry captured piece symbols through the currently viewed move history, plus standard net material points from current board counts. Capture data is cached by reviewed position, with promotion and en passant handled by python-chess. UI changes do not replace the stable clickable board.
Use the existing project venv through scripts/run-dev.ps1 or scripts/run-version-lab.ps1; never install into global Python. To provision the pinned archive decoder separately, run scripts/install-runtime-deps.ps1. This installs only the official zstandard wheel into ignored data/runtime-deps; the original venv, models and binaries remain untouched. Version Lab bootstrap adds that directory only to releases >=5.0. The LAN script also uses an explicit venv and isolated database, not global pip; launch it only when LAN access is desired.
