# ChessLab

**A chess AI research and development project.**

[![Version 1.4](https://img.shields.io/badge/release-v1.4-396e53)](https://github.com/Ishan9029/ChessLab/tree/v1.4)
[![Python](https://img.shields.io/badge/Python-3.11+-3776AB)](https://www.python.org/)

ChessLab began as a browser-based chess arena for playing games, comparing chess engines and exploring the custom SONOX neural-network opponent. The longer-term goal is a unified visual workspace for designing, evaluating and improving chess AI models.

## Version 1.4 — smooth play and live benchmark spectator

| Feature | Description |
| --- | --- |
| Model library | Browse available engines and local checkpoints; choose a competitor directly. |
| Comparison setup | Independently select each engine, checkpoint, strength and colour. |
| Play vs computer | Choose an installed chess engine, colour, strength and time control. |
| Engine arena | Run engine-versus-engine games with independent settings. |
| Pass and play | Two players share a browser-based chessboard. |
| Position evaluation | Stockfish-powered evaluation bar when Stockfish is available. |
| Benchmark lab | Paired, colour-balanced games, background progress, measured scores, latency, explicit excluded outcomes, and PGN/JSON manifests. |
| Tactical diagnostics | Eight mate-in-one positions across four mirrored motifs; independently measured solved, missed, illegal and error outcomes, board replay and JSON evidence. |
| Live spectator board | Watch the current benchmark game with legal move snapshots, move highlights, and final position evidence. |
| Game history | Review game records and copy PGN. |
| SONOX support | Load a local, compatible policy–value checkpoint and use Monte Carlo Tree Search. |

The source for each historical version is preserved in [Git tags](https://github.com/Ishan9029/ChessLab/tags). The main branch includes release preparation and hosting compatibility changes; the original [v1.0](https://github.com/Ishan9029/ChessLab/tree/v1.0) [v1.1](https://github.com/Ishan9029/ChessLab/tree/v1.1) [v1.2](https://github.com/Ishan9029/ChessLab/tree/v1.2) [v1.3](https://github.com/Ishan9029/ChessLab/tree/v1.3) and [v1.4](https://github.com/Ishan9029/ChessLab/tree/v1.4) snapshots are unchanged.

## Quick start — local development

Install Python 3.11 or newer and Git. Clone the repository and create an isolated virtual environment.

```powershell
git clone https://github.com/Ishan9029/ChessLab.git
cd ChessLab
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-base.txt
.\.venv\Scripts\python.exe -m uvicorn server.main:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). On Linux/macOS, use `.venv/bin/python` instead.

### Optional engines and model weights

- Download Stockfish from its [official site](https://stockfishchess.org/download/) and place the executable in `engines/stockfish/` or set `STOCKFISH_PATH`.
- Place any compatible, lawfully obtained UCI binaries into their corresponding directories listed in `engines/registry.yaml`. Proprietary engines are not distributed here.
- To use SONOX locally, install the appropriate [PyTorch build](https://pytorch.org/get-started/locally/) for your machine and place a **trusted** compatible `.pt` or `.pth` checkpoint in `model/`. Never load untrusted checkpoint files.

Engine binaries, checkpoints, private data, virtual environments and credentials are intentionally excluded from Git.

## Public demonstration

**[Open the ChessLab demo](https://chesslab-avzx.onrender.com/)**. Deployments are manually triggered after verification; exact hosted commits are recorded in Git tags.

The Docker-based, CPU-only deployment is designed for a small, free Render web service. It installs Stockfish, not the GPU-trained SONOX weights or proprietary engines. Unavailable engines are hidden in the public demo. It preserves play modes with no fixed game-count limit. The free CPU shares one Stockfish process across games, serializing searches to bound memory; response times can increase under load. Public benchmark runs share that engine and are limited to two paired games, up to 40 plies, quick strength presets and a 90-second time budget; larger experiments run locally. The diagnostic suite uses quick presets and a 70-second public time budget; both research tools share computation without globally blocking regular games. The history is shared and ephemeral. Use pseudonyms, not personal data. Idle services may sleep; games and saved records can disappear on restart or redeploy. This is a demonstration, not production multi-user infrastructure.

For the full local experience, use the local setup above and supply your own models and engines.

## Project structure

```text
core/        Chess logic, clocks, UCI and SONOX engine adapters
server/      FastAPI REST and WebSocket services, SQLite game storage
static/      Browser interface, stylesheet and chess piece assets
engines/     Engine registry and installation guide
model/       Local checkpoint installation guide
tests/       Automated regression tests
```

## Testing

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
```

## Development history

ChessLab uses versioned Git snapshots, documented changes and regression tests before deployment. Version 1.0 establishes the game and engine foundation. Version 1.1 adds an inventory and independently configurable model comparison workspace. Version 1.2 adds paired benchmarks, results, artifact fingerprints and exportable manifests. Version 1.3 adds rule-verified tactical diagnostics and replayable position evidence. Version 1.4 improves board continuity, replay and live benchmark spectating. Subsequent releases will expand model-design tools.

**Project:** Ishan Ahmad. Third-party engines and assets remain subject to their respective licenses. No additional software license is granted by this README.
