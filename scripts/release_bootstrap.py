"""Launch a pinned release without editing its source; historical asset-path compatibility."""
import os
from pathlib import Path
import sys

release, original, version, port = sys.argv[1:]
release = Path(release).resolve()
original = Path(original).resolve()
sys.path.insert(0, str(release))
# New releases use pinned, isolated extra dependencies from the development
# checkout. Historical tags never see these new packages. No install at launch.
runtime_deps = Path(__file__).resolve().parents[1] / "data" / "runtime-deps"
if tuple(map(int, version.lstrip("v").split("."))) >= (5, 0) and runtime_deps.is_dir():
    sys.path.append(str(runtime_deps))

os.chdir(release)
if version == "v1.0":
    # 1.0 predates external asset-root settings. Only local registry paths are
    # redirected; all application and static source remains the tagged release.
    from core import config
    config.ENGINES_DIR = original / "engines"
    config.MODEL_DIRS = (original / "model",)
    config.STOCKFISH_PATH = str(config.ENGINES_DIR / "stockfish" / "stockfish-windows-x86-64-universal.exe")
    from server import registry
    registry.WEB_DIR = original
from server.main import app
import uvicorn
uvicorn.run(app, host="127.0.0.1", port=int(port), log_level="warning")
