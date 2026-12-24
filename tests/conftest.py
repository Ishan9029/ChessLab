from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Always use a disposable database, even when a production DATABASE_URL is set.
_TEST_DATA = tempfile.TemporaryDirectory(prefix="chesslab-tests-")
os.environ["CHESSLAB_DB"] = str(Path(_TEST_DATA.name) / "games.sqlite3")
os.environ.pop("DATABASE_URL", None)

from server import db  # noqa: E402

db.init_db()
