"""SQLite storage manager for Prixy's privacy-conscious memory system."""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from typing import Any, Optional

from prixy.config.settings import get_settings
from prixy.core.logging import get_logger

logger = get_logger("memory.storage")


class MemoryStorage:
    """Manages SQLite schema and persistent storage for preferences, facts, and task history."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        settings = get_settings()
        self.db_path = db_path or (settings.data_dir / "memory.db")
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        """Create database tables if they do not exist."""
        with self._get_connection() as conn:
            cursor = conn.cursor()

            # 1. User Preferences
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS preferences (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    category TEXT NOT NULL,
                    updated_at REAL NOT NULL
                )
                """
            )

            # 2. Long-term Memories & Facts
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS long_term_memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    memory_text TEXT NOT NULL,
                    category TEXT DEFAULT 'general',
                    created_at REAL NOT NULL
                )
                """
            )

            # 3. Task History
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS task_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    action_name TEXT NOT NULL,
                    parameters_json TEXT,
                    status TEXT NOT NULL,
                    executed_at REAL NOT NULL
                )
                """
            )
            conn.commit()
            logger.info(f"MemoryStorage initialized at {self.db_path}")

    # --- Preferences ---
    def set_preference(self, key: str, value: str, category: str = "general") -> None:
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO preferences (key, value, category, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value=excluded.value,
                    category=excluded.category,
                    updated_at=excluded.updated_at
                """,
                (key, value, category, time.time()),
            )
            conn.commit()

    def get_preference(self, key: str, default: Optional[str] = None) -> Optional[str]:
        with self._get_connection() as conn:
            row = conn.execute("SELECT value FROM preferences WHERE key = ?", (key,)).fetchone()
            return row["value"] if row else default

    def list_preferences(self) -> list[dict[str, Any]]:
        with self._get_connection() as conn:
            rows = conn.execute("SELECT key, value, category, updated_at FROM preferences").fetchall()
            return [dict(r) for r in rows]

    def delete_preference(self, key: str) -> bool:
        with self._get_connection() as conn:
            cursor = conn.execute("DELETE FROM preferences WHERE key = ?", (key,))
            conn.commit()
            return cursor.rowcount > 0

    # --- Long Term Memories ---
    def add_memory(self, memory_text: str, category: str = "general") -> int:
        with self._get_connection() as conn:
            cursor = conn.execute(
                "INSERT INTO long_term_memories (memory_text, category, created_at) VALUES (?, ?, ?)",
                (memory_text, category, time.time()),
            )
            conn.commit()
            return cursor.lastrowid or 0

    def get_all_memories(self) -> list[dict[str, Any]]:
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT id, memory_text, category, created_at FROM long_term_memories ORDER BY created_at DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    def delete_memory(self, memory_id: int) -> bool:
        with self._get_connection() as conn:
            cursor = conn.execute("DELETE FROM long_term_memories WHERE id = ?", (memory_id,))
            conn.commit()
            return cursor.rowcount > 0

    def clear_all_memories(self) -> None:
        with self._get_connection() as conn:
            conn.execute("DELETE FROM long_term_memories")
            conn.commit()

    # --- Task History ---
    def log_task(self, action_name: str, params_json: str, status: str) -> None:
        with self._get_connection() as conn:
            conn.execute(
                "INSERT INTO task_history (action_name, parameters_json, status, executed_at) VALUES (?, ?, ?, ?)",
                (action_name, params_json, status, time.time()),
            )
            conn.commit()

    def get_recent_tasks(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT id, action_name, parameters_json, status, executed_at FROM task_history ORDER BY executed_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

