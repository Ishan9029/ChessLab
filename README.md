# ChessLab

**Chess AI research and development platform**

[![Version 4.4](https://img.shields.io/badge/release-v4.4-396e53)](https://github.com/Ishan9029/ChessLab/tree/v4.4)

ChessLab brings chess play, engine comparison and research tools into one browser-based workspace. Its architecture evolved from an engine arena into a model-design and evaluation platform.

## Version 4.4

Bounded official Lichess archive preview in Data, sample statistics and cleaned export without full download.

The original release is preserved in the immutable [v4.4 tag](https://github.com/Ishan9029/ChessLab/tree/v4.4). This publication commit carries that local application source with improved setup documentation and source-control exclusions. These historical releases were tested locally when developed; the free hosted service intentionally remains on the previously verified release until 5.0 is ready.

## Run locally

Install Python 3.11+ and Git; use an isolated environment. The browser UI does not require Node.

```powershell
git clone https://github.com/Ishan9029/ChessLab.git
cd ChessLab
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-base.txt
.\.venv\Scripts\python.exe -m uvicorn server.main:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). On Linux/macOS, use `.venv/bin/python`.

- Download Stockfish from its [official site](https://stockfishchess.org/download/) and use `STOCKFISH_PATH` or the engine installation guide.
- Compatible UCI binaries and trusted SONOX checkpoint weights are optional local assets, not distributed in the repository. For neural inference, install the appropriate [PyTorch build](https://pytorch.org/get-started/locally/).
- Never load untrusted checkpoints. Private records, secrets, model files, engines and environments are excluded.

## Research and testing

The [project roadmap](PROJECT_ROADMAP.md) describes the evolving research workflows. The original release tag retains its documentation, configuration and history. Model training, where supported, is designed to run outside the website, not on the free service.

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
node --test tests/test_frontend.cjs
```

## Public demo

[Open ChessLab](https://chesslab-avzx.onrender.com/). The current verified hosted deployment is [v1.3-hosted](https://github.com/Ishan9029/ChessLab/tree/v1.3-hosted). Historical local snapshots are not individually deployed. Free hosting is CPU-only and does not distribute neural checkpoints or licensed engines. A hosted demo is not a production training platform.

## Release history

| Version | Milestone |
| --- | --- |
| [1.0](https://github.com/Ishan9029/ChessLab/tree/v1.0) | Original working ChessLab baseline: play, existing engines and trained SONOX models |
| [1.1](https://github.com/Ishan9029/ChessLab/tree/v1.1) | Research workspace, model catalog, independent checkpoints |
| [1.2](https://github.com/Ishan9029/ChessLab/tree/v1.2) | Local paired benchmark lab, score/exclusions, manifests and exports |
| [1.3](https://github.com/Ishan9029/ChessLab/tree/v1.3) | Eight exact mate-in-one diagnostic cases and replayable evidence |
| [1.4](https://github.com/Ishan9029/ChessLab/tree/v1.4) | Board performance, confirmed-move animation, live benchmark spectator |
| [1.5](https://github.com/Ishan9029/ChessLab/tree/v1.5) | Stable clickable squares, mouse/touch drag, responsive viewport testing |
| [2.0](https://github.com/Ishan9029/ChessLab/tree/v2.0) | Model-building stage: visually design, validate and version supported SONOX architectures; training deferred |
| [2.1](https://github.com/Ishan9029/ChessLab/tree/v2.1) | Version Lab: automatically launch and switch pinned local releases with independent test data |
| [2.2](https://github.com/Ishan9029/ChessLab/tree/v2.2) | Open architecture Studio: general editable graph, operator library, validation and research-inspired templates |
| [2.3](https://github.com/Ishan9029/ChessLab/tree/v2.3) | Free canvas: reposition blocks and preserve graph layout |
| [3.0](https://github.com/Ishan9029/ChessLab/tree/v3.0) | Training design stage: visual learning pipeline, portable notebook export and local notebook editor |
| [3.1](https://github.com/Ishan9029/ChessLab/tree/v3.1) | Unified research workstation design, actual bento dashboard and graph traces |
| [3.2](https://github.com/Ishan9029/ChessLab/tree/v3.2) | Version Lab release notes with previous-version comparison |
| [3.3](https://github.com/Ishan9029/ChessLab/tree/v3.3) | Benchmark evidence: move-by-move recorded-game replay, color-specific and complete-pair scores |
| [3.4](https://github.com/Ishan9029/ChessLab/tree/v3.4) | Studio canvas zoom, fit, layer jump and interactive minimap |
| [3.5](https://github.com/Ishan9029/ChessLab/tree/v3.5) | 20 exact diagnostic positions across mate-in-one, mate-in-two and immediate-mate defense suites |
| [3.6](https://github.com/Ishan9029/ChessLab/tree/v3.6) | Versioned mixed opening plans with paired starts and book-aware replay |
| [3.7](https://github.com/Ishan9029/ChessLab/tree/v3.7) | Reversible architecture editing with undo/redo and immutable revision handling |
| [3.8](https://github.com/Ishan9029/ChessLab/tree/v3.8) | Follow-up benchmark configurations, experiment lineage and primary artifact comparison |
| [3.9](https://github.com/Ishan9029/ChessLab/tree/v3.9) | Quality release: unified version label, understandable model and Studio names, mobile navigation and game history polish; comprehensive QA gate |
| [4.0](https://github.com/Ishan9029/ChessLab/tree/v4.0) | Dataset preparation stage: inspect local PGN samples, filter, exclude duplicates, reproducible split and export |
| [4.1](https://github.com/Ishan9029/ChessLab/tree/v4.1) | Link prepared data to supervised workflows; notebook verifies exact dataset and recorded split before training |
| [4.2](https://github.com/Ishan9029/ChessLab/tree/v4.2) | Public Hugging Face data sources: bounded real API preview, column mapping and streamed notebook input |
| [4.3](https://github.com/Ishan9029/ChessLab/tree/v4.3) | Direct public PGN and compressed archive links: bounded notebook streaming, ZIP range access and optional no-training source probe |
| [4.4](https://github.com/Ishan9029/ChessLab/tree/v4.4) | Bounded official Lichess archive preview in Data, sample statistics and cleaned export without full download |

**Project: Ishan Ahmad.** Third-party assets and engines retain their respective licenses. No additional license is granted by this README.
