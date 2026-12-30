"""Game history: SQLite locally, Postgres when DATABASE_URL is set."""

from __future__ import annotations

import json
import contextvars
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from core.config import WEB_DIR

DB_PATH = Path(os.environ.get("CHESSLAB_DB") or os.environ.get("CHESS_WEB_DB") or WEB_DIR / "data" / "games.sqlite3")


WORKSPACE_DB: contextvars.ContextVar[Path | None] = contextvars.ContextVar("workspace_db", default=None)

def _connect() -> sqlite3.Connection:
    path = WORKSPACE_DB.get() or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    url = None if WORKSPACE_DB.get() is not None else os.environ.get("DATABASE_URL")
    if url and url.startswith("postgres"):
        _init_postgres(url)
        return
    with _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS games (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                mode TEXT NOT NULL,
                white_name TEXT NOT NULL,
                black_name TEXT NOT NULL,
                white_engine TEXT,
                black_engine TEXT,
                white_level TEXT,
                black_level TEXT,
                result TEXT,
                end_reason TEXT,
                pgn TEXT NOT NULL,
                time_control INTEGER,
                extra TEXT
            )
            """
        )
        conn.commit()


def _init_postgres(url: str) -> None:
    import psycopg

    with psycopg.connect(url) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS games (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                mode TEXT NOT NULL,
                white_name TEXT NOT NULL,
                black_name TEXT NOT NULL,
                white_engine TEXT,
                black_engine TEXT,
                white_level TEXT,
                black_level TEXT,
                result TEXT,
                end_reason TEXT,
                pgn TEXT NOT NULL,
                time_control INTEGER,
                extra TEXT
            )
            """
        )
        conn.commit()


def save_game(row: dict[str, Any]) -> None:
    init_db()
    url = None if WORKSPACE_DB.get() is not None else os.environ.get("DATABASE_URL")
    cols = (
        "id", "created_at", "mode", "white_name", "black_name",
        "white_engine", "black_engine", "white_level", "black_level",
        "result", "end_reason", "pgn", "time_control", "extra",
    )
    extra = row.get("extra")
    if isinstance(extra, dict):
        row = {**row, "extra": json.dumps(extra)}
    values = tuple(row.get(c) for c in cols)
    if url and url.startswith("postgres"):
        import psycopg

        placeholders = ",".join(["%s"] * len(cols))
        sql = f"INSERT INTO games ({','.join(cols)}) VALUES ({placeholders}) ON CONFLICT (id) DO NOTHING"
        with psycopg.connect(url) as conn:
            conn.execute(sql, values)
            conn.commit()
        return
    placeholders = ",".join(["?"] * len(cols))
    sql = f"INSERT OR IGNORE INTO games ({','.join(cols)}) VALUES ({placeholders})"
    with _connect() as conn:
        conn.execute(sql, values)
        conn.commit()


def list_games(limit: int = 80) -> list[dict[str, Any]]:
    url = None if WORKSPACE_DB.get() is not None else os.environ.get("DATABASE_URL")
    if url and url.startswith("postgres"):
        import psycopg

        with psycopg.connect(url) as conn:
            rows = conn.execute(
                "SELECT id, created_at, mode, white_name, black_name, white_engine, black_engine, result, end_reason "
                "FROM games ORDER BY created_at DESC LIMIT %s",
                (limit,),
            ).fetchall()
            names = ["id", "created_at", "mode", "white_name", "black_name", "white_engine", "black_engine", "result", "end_reason"]
            return [dict(zip(names, r)) for r in rows]
    with _connect() as conn:
        cur = conn.execute(
            "SELECT id, created_at, mode, white_name, black_name, white_engine, black_engine, result, end_reason "
            "FROM games ORDER BY created_at DESC LIMIT ?",
            (limit,),
        )
        return [dict(r) for r in cur.fetchall()]


def get_game(game_id: str) -> Optional[dict[str, Any]]:
    url = None if WORKSPACE_DB.get() is not None else os.environ.get("DATABASE_URL")
    if url and url.startswith("postgres"):
        import psycopg

        with psycopg.connect(url) as conn:
            row = conn.execute("SELECT * FROM games WHERE id = %s", (game_id,)).fetchone()
            if row is None:
                return None
            cols = [
                "id", "created_at", "mode", "white_name", "black_name",
                "white_engine", "black_engine", "white_level", "black_level",
                "result", "end_reason", "pgn", "time_control", "extra",
            ]
            return dict(zip(cols, row))
    with _connect() as conn:
        cur = conn.execute("SELECT * FROM games WHERE id = ?", (game_id,))
        r = cur.fetchone()
        return dict(r) if r else None
