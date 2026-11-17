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

    def __init__(self, db_path: Optional[Path | str] = None) -> None:
        settings = get_settings()
        if db_path is None:
            self.db_path: Path | str = settings.data_dir / "memory.db"
        elif str(db_path) == ":memory:":
            self.db_path = ":memory:"
        else:
            self.db_path = Path(db_path)

        self._in_memory_conn: Optional[sqlite3.Connection] = None
        if self.db_path == ":memory:":
            # Maintain a single persistent connection for in-memory SQLite so tables persist across operations
            self._in_memory_conn = sqlite3.connect(":memory:", check_same_thread=False)
            self._in_memory_conn.row_factory = sqlite3.Row

        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        if self._in_memory_conn is not None:
            return self._in_memory_conn
        if isinstance(self.db_path, Path):
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(self.db_path)
        else:
            conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def close(self) -> None:
        """Close persistent connection if open."""
        if self._in_memory_conn is not None:
            try:
                self._in_memory_conn.close()
            except Exception:
                pass
            self._in_memory_conn = None

    def _init_db(self) -> None:
        """Create database tables if they do not exist."""
        try:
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
        except sqlite3.Error as e:
            logger.error(f"Failed to initialize memory database at {self.db_path}: {e}")

    # --- Preferences ---
    def set_preference(self, key: str, value: str, category: str = "general") -> None:
        try:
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
        except sqlite3.Error as e:
            logger.error(f"Error setting preference {key}: {e}")

    def get_preference(self, key: str, default: Optional[str] = None) -> Optional[str]:
        try:
            with self._get_connection() as conn:
                row = conn.execute("SELECT value FROM preferences WHERE key = ?", (key,)).fetchone()
                return row["value"] if row else default
        except sqlite3.Error as e:
            logger.error(f"Error fetching preference {key}: {e}")
            return default

    def list_preferences(self) -> list[dict[str, Any]]:
        try:
            with self._get_connection() as conn:
                rows = conn.execute("SELECT key, value, category, updated_at FROM preferences").fetchall()
                return [dict(r) for r in rows]
        except sqlite3.Error as e:
            logger.error(f"Error listing preferences: {e}")
            return []

    def get_all_preferences(self) -> dict[str, str]:
        """Convenience dictionary of key -> value preferences."""
        return {p["key"]: p["value"] for p in self.list_preferences()}

    def delete_preference(self, key: str) -> bool:
        try:
            with self._get_connection() as conn:
                cursor = conn.execute("DELETE FROM preferences WHERE key = ?", (key,))
                conn.commit()
                return cursor.rowcount > 0
        except sqlite3.Error as e:
            logger.error(f"Error deleting preference {key}: {e}")
            return False

    # --- Long Term Memories ---
    def add_memory(self, memory_text: str, category: str = "general") -> int:
        try:
            with self._get_connection() as conn:
                cursor = conn.execute(
                    "INSERT INTO long_term_memories (memory_text, category, created_at) VALUES (?, ?, ?)",
                    (memory_text, category, time.time()),
                )
                conn.commit()
                return cursor.lastrowid or 0
        except sqlite3.Error as e:
            logger.error(f"Error adding memory: {e}")
            return 0

    def get_all_memories(self) -> list[dict[str, Any]]:
        try:
            with self._get_connection() as conn:
                rows = conn.execute(
                    "SELECT id, memory_text, category, created_at FROM long_term_memories ORDER BY created_at DESC"
                ).fetchall()
                return [dict(r) for r in rows]
        except sqlite3.Error as e:
            logger.error(f"Error getting memories: {e}")
            return []

    def delete_memory(self, memory_id: int) -> bool:
        try:
            with self._get_connection() as conn:
                cursor = conn.execute("DELETE FROM long_term_memories WHERE id = ?", (memory_id,))
                conn.commit()
                return cursor.rowcount > 0
        except sqlite3.Error as e:
            logger.error(f"Error deleting memory {memory_id}: {e}")
            return False

    def clear_all_memories(self) -> None:
        try:
            with self._get_connection() as conn:
                conn.execute("DELETE FROM long_term_memories")
                conn.commit()
        except sqlite3.Error as e:
            logger.error(f"Error clearing memories: {e}")

    # --- Task History ---
    def log_task(self, action_name: str, params_json: str, status: str) -> None:
        try:
            with self._get_connection() as conn:
                conn.execute(
                    "INSERT INTO task_history (action_name, parameters_json, status, executed_at) VALUES (?, ?, ?, ?)",
                    (action_name, params_json, status, time.time()),
                )
                conn.commit()
        except sqlite3.Error as e:
            logger.error(f"Error logging task {action_name}: {e}")

    def get_recent_tasks(self, limit: int = 10) -> list[dict[str, Any]]:
        try:
            with self._get_connection() as conn:
                rows = conn.execute(
                    "SELECT id, action_name, parameters_json, status, executed_at FROM task_history ORDER BY executed_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
                return [dict(r) for r in rows]
        except sqlite3.Error as e:
            logger.error(f"Error getting recent tasks: {e}")
            return []

