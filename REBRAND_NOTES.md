# ChessLab rebranding update

- Root folder: chesslab (previously chess_web).
- Application display name: ChessLab; custom AlphaZero-inspired engine display name: SONOX; Arena mode unchanged.
- Legacy alphazero engine ID, protocol, Python class and module names, neural architecture and checkpoint filenames remain compatible. Existing database records are unchanged.
- New game PGN event labels use ChessLab; engine seat labels use the SONOX display name and selected checkpoint filename.
- Stockfish discovery uses a project-relative path instead of the former hard-coded Windows location.
- CHESSLAB_DB is supported as an optional override; CHESS_WEB_DB remains supported.
- Render resource names were updated; existing hosted projects should review resource names before redeploying.
- Removed generated __pycache__ files. No engine binaries or model checkpoints were present in the uploaded archive. Restore your licensed/local executables and trained model files from your original installation.

## Verification

Python AST syntax checks, JavaScript syntax check, YAML/JSON parsing, branding assertions, unchanged engine IDs and database bytes passed. Full pytest and live gameplay could not be run because python-chess is missing and package installation was unavailable in the editing environment.

## Files modified

- `README.md`
- `__init__.py`
- `core/config.py`
- `core/engine/alphazero/mcts.py`
- `core/engine/alphazero/model.py`
- `core/engine/alphazero/player.py`
- `engines/README.txt`
- `engines/registry.yaml`
- `model/README.txt`
- `render.yaml`
- `requirements.txt`
- `scripts/run-lan.ps1`
- `server/__init__.py`
- `server/db.py`
- `server/main.py`
- `server/registry.py`
- `server/sessions.py`
- `static/app.js`
- `static/index.html`
- `tests/test_api.py`
- `web/package.json`
- `web/src/README.txt`
