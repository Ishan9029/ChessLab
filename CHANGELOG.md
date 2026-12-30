# Changelog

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
