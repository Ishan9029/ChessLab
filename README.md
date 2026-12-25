# ChessLab

A browser chess app in **this folder only**. The Pygame desktop app in `chess_app/` is not modified.

Modes: play vs computer (Stockfish / SONOX MCTS (AlphaZero-inspired) / any UCI binary), engine vs engine arena, pass and play, history with PGN. Optional evaluation bar uses Stockfish at full strength.

Play on this laptop, or let other devices on the same Wi‑Fi open the LAN URL. The UI is the `static/` SPA (no Node required). Relative `/api` and `ws://` URLs work from phones.

## Run on your laptop (LAN)

```powershell
cd chesslab
powershell -ExecutionPolicy Bypass -File .\scripts\run-lan.ps1
```

Or:

```powershell
cd chesslab
$env:PYTHONPATH = (Get-Location)
python -m pip install -r requirements.txt
python -m uvicorn server.main:app --host 0.0.0.0 --port 8000
```

Open:

- This PC: `http://127.0.0.1:8000`
- Phone / other PC on Wi‑Fi: `http://YOUR_LAN_IP:8000` (printed in the terminal)

If other devices cannot connect, allow TCP 8000 on **Private** networks:

```powershell
New-NetFirewallRule -DisplayName "ChessLab 8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -Profile Private
```

Guest / client-isolation Wi‑Fi will block device-to-device traffic.

Max **2 live games** at once (override with `MAX_CONCURRENT_GAMES`).

## Drop in engines

UCI binaries (no public HTTP APIs for these engines):

- `engines/stockfish/stockfish.exe` — also discovered via `STOCKFISH_PATH` or the project-relative Stockfish directories
- `engines/reckless/`, `plentychess/`, `obsidian/`, `caissa/`, `berserk/`
- Licensed `torch/` and `dragon/` only if you own them

SONOX `.pt` or `.pth` files: `chesslab/model/` **or** the parent folder's `model/` directory. Original checkpoint filenames remain supported. Install PyTorch separately to enable SONOX.

Unavailable engines are hidden from play (listed as unavailable with a reason).

## Tests

```powershell
cd chesslab
$env:PYTHONPATH = (Get-Location)
python -m pytest tests -q
```

## Render

See `Dockerfile` and `render.yaml`. Use Postgres (`DATABASE_URL`). Linux Stockfish path via `STOCKFISH_PATH`. Render has no GPU; SONOX may be slow or disabled.

## Naming and compatibility

ChessLab is the application; SONOX is the custom AlphaZero-inspired engine; Arena remains engine-versus-engine mode. The internal `alphazero` engine ID, protocol, Python module/class names and checkpoint format are unchanged for compatibility. Existing game records are preserved. New PGN event labels use ChessLab. `CHESSLAB_DB` is an optional local database path override; the older `CHESS_WEB_DB` setting still works.

If you already deployed the old `chess-web` Render service, review the renamed service/database names in `render.yaml` before applying the blueprint, as this may provision new resources rather than rename existing ones.

## Development preview (separate checkout)

Run `scripts/run-dev.ps1` from the **chesslab-dev** worktree. It binds only to 127.0.0.1:8001, reuses the original local virtual environment and reads installed engine/checkpoint files, and writes to `data/dev-games.sqlite3` in the development checkout only. The original application, original game history, and model weights are untouched. No dependencies are installed automatically.

From PowerShell in the development folder:

```powershell
.\scripts\run-dev.ps1 -Check
.\scripts\run-dev.ps1
```

For regression tests:

```powershell
..\chesslab\venv\Scripts\python.exe -B -m pytest tests -q -p no:cacheprovider
node --test tests/test_frontend.cjs
..\chesslab\venv\Scripts\python.exe -B scripts/smoke-browser.py
```

The smoke script uses Chrome in an isolated headless profile and runs a short CPU-only Stockfish benchmark in a temporary database. Set CHESSLAB_CHROME if Chrome is installed elsewhere. All test databases are disposable. View the product roadmap in PROJECT_ROADMAP.md.

## Local benchmark lab

Open **Benchmarks**, independently choose A and B (including SONOX checkpoints), choose an even game count and a maximum ply limit, and start the run. Current release alternates colors from the initial position and uses each selected strength preset; it is not an equal-compute or Elo experiment. An unfinished game at the limit is excluded, not scored as a draw. Runs use one local background worker and are saved under the active database's parent \`benchmarks/\` folder. Export PGN and JSON manifests. Cancel takes effect after the current search or model load completes. Benchmarks and live games cannot run concurrently in the same local server. The public multi-user platform, arbitrary uploads, opening suites, full hardware/auxiliary resource metadata, and automated model training are not yet implemented.

## Local position diagnostics
Open Diagnostics and choose two installed engines/checkpoints with separate presets. Mate-in-one v1 tests eight legal positions across four mirrored tactical motifs, with every mating move calculated by chess rules. View solved/missed/illegal/error counts, inspect each original or selected move on the board, and download recorded JSON evidence. Diagnostics share the local resource gate with games and benchmark runs. This tests only the exact suite, not overall playing strength. Runs save under the active database parent diagnostics folder. Cancel stops after the current search. Full neural checkpoint diagnostics, broader tactics/endgames, and reference-engine evaluation are not yet verified.


## Development documentation
- [Release history and versions](CHANGELOG.md)
- [Development journal and design decisions](docs/DEVELOPMENT_JOURNAL.md)
- [Architecture and contributor guide](docs/ARCHITECTURE.md)
- [Product roadmap](PROJECT_ROADMAP.md)

### Version Lab
From chesslab-dev, run `.\scripts\run-version-lab.ps1` and open http://127.0.0.1:8002 to compare tagged releases in one browser window. Each release keeps independent test data; active games or experiments must finish before switching. See the [contributor guide](docs/ARCHITECTURE.md#compare-released-versions-version-lab-v21).

- [Visual design direction and references](docs/DESIGN_DIRECTION.md)

### Training design (v3.0)
Open Training to arrange learning stages and export an .ipynb; the generated notebook requires explicit manual enablement and runs outside the site. Import a chosen local Jupyter notebook to reorder or edit cells and export the edited copy without executing it. See the contributor guide for adapter and import limitations.

Version Lab also shows **Notes** beside each tagged version. Read the change rationale, verification and previous-release diff without switching the running version.
