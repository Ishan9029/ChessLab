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
