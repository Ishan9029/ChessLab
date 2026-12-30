# ChessLab

**A chess AI research and development project.**

[![Version 5.1](https://img.shields.io/badge/release-v5.1-396e53)](https://github.com/Ishan9029/ChessLab/tree/v5.1)
[![Python](https://img.shields.io/badge/Python-3.11+-3776AB)](https://www.python.org/)

ChessLab began as a browser-based chess arena for playing games, comparing chess engines and exploring the custom SONOX neural-network opponent. The longer-term goal is a unified visual workspace for designing, evaluating and improving chess AI models.

## Version 5.1 — Obsidian

ChessLab now unifies chess AI research and model development in a responsive premium interface.

| Workspace | Capabilities |
| --- | --- |
| Play and Compare | Pass-and-play, computer opponents, engine arena, drag-and-drop, animations, material advantage and live evaluation |
| Benchmark lab | Color-balanced paired openings, live spectator, saved replay and evidence exports |
| Diagnostics | 20 positions across tactical and defensive suites |
| Model Studio | Visual architecture graphs, configurable operators, templates, editable full-screen canvas, undo/redo, validation and design revisions |
| Training Studio | Visual supervised/self-play stages, notebook import/export and editable workflows; no server-side training |
| Data | Bounded PGN inspection, cleaning, reproducible splits, official Lichess archive and public Hub previews |

The original local releases are preserved as immutable Git tags from v1.0 to v5.1; [release history](CHANGELOG.md) records the milestones. The main branch includes the safety and compatibility adaptations for shared free hosting.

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

The Docker-based, CPU-only deployment is designed for a small, free Render web service. It installs Stockfish, not the GPU-trained SONOX weights or proprietary engines. Unavailable engines are hidden in the public demo. It preserves play modes with no fixed game-count limit. The free CPU shares one Stockfish process across games, serializing searches to bound memory; response times can increase under load. Public benchmark runs share that engine and are limited to two paired games, up to 40 plies, quick strength presets and a 90-second time budget; larger experiments run locally. The diagnostic suite uses quick presets and a 70-second public time budget; both research tools share computation without globally blocking regular games. Each browser receives a fresh anonymous workspace with its own SQLite game database, saved models and research records. No accounts required; a server-issued HttpOnly cookie keeps returning tabs in the same browser together. Workspaces are temporary, and clearing cookies, switching browsers, expiration or a service restart can start a new workspace. Export important work and avoid submitting credentials or sensitive data. The data inspection request is bounded to 1 MiB and one preview at a time. The site exports training notebooks but never runs them. Use the full local application for private research, large datasets, local models and production-scale experiments. Idle services may sleep; games and saved records can disappear on restart or redeploy. This is a demonstration, not production multi-user infrastructure.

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

- [Release history](CHANGELOG.md)
- [Development journal](docs/DEVELOPMENT_JOURNAL.md)
- [Architecture and contributor guide](docs/ARCHITECTURE.md)
- [Release QA](docs/RELEASE_QA.md)
- [Product roadmap](PROJECT_ROADMAP.md)

**Project:** Ishan Ahmad. Third-party engines and assets remain subject to their respective licenses. No additional software license is granted by this README.
