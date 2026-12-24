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
