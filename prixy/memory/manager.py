"""High-level memory controller and prompt context generator for Prixy."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from prixy.config.settings import get_settings
from prixy.core.logging import get_logger
from prixy.memory.storage import MemoryStorage

logger = get_logger("memory.manager")


class CallableBool(int):
    """Boolean-compatible integer that is also callable to prevent TypeError if called as a method."""

    def __call__(self) -> bool:
        return bool(self != 0)

    def __bool__(self) -> bool:
        return self != 0


class MemoryManager:
    """Manages personal user preferences, persistent facts, and task history with privacy controls."""

    def __init__(
        self,
        storage: Optional[MemoryStorage] = None,
        is_enabled: Optional[bool] = None,
    ) -> None:
        settings = get_settings()
        self.storage = storage or MemoryStorage()
        raw_enabled = is_enabled if is_enabled is not None else settings.memory_enabled
        self.is_enabled: CallableBool = CallableBool(1 if raw_enabled else 0)

    def set_enabled(self, enabled: bool) -> None:
        """Globally enable or disable long-term memory."""
        self.is_enabled = CallableBool(1 if enabled else 0)
        logger.info(f"Memory system enabled: {bool(enabled)}")

    # --- Facts & Knowledge ---
    def remember_fact(self, text: str, category: str = "general") -> int:
        """Store an approved fact in long-term memory."""
        if not self.is_enabled:
            logger.info("Memory disabled: fact not stored.")
            return 0
        mem_id = self.storage.add_memory(text, category)
        logger.info(f"Stored long-term memory #{mem_id}: \"{text}\"")
        return mem_id

    def recall_memories(self) -> list[dict[str, Any]]:
        """Retrieve all stored user facts."""
        if not self.is_enabled:
            return []
        return self.storage.get_all_memories()

    def delete_memory(self, memory_id: int) -> bool:
        """Delete a specific memory by ID."""
        return self.storage.delete_memory(memory_id)

    def clear_all_memories(self) -> None:
        """Erase all remembered facts."""
        self.storage.clear_all_memories()
        logger.info("Erased all stored long-term memories.")

    # --- Preferences ---
    def set_preference(self, key: str, value: str, category: str = "general") -> None:
        """Save a user preference (e.g., preferred music genre)."""
        if not self.is_enabled:
            return
        self.storage.set_preference(key, value, category)
        logger.info(f"Saved preference: {key} = {value} ({category})")

    def get_preference(self, key: str, default: Optional[str] = None) -> Optional[str]:
        """Fetch a specific preference."""
        if not self.is_enabled:
            return default
        return self.storage.get_preference(key, default)

    def list_preferences(self) -> list[dict[str, Any]]:
        """Retrieve all preferences."""
        if not self.is_enabled:
            return []
        return self.storage.list_preferences()

    def delete_preference(self, key: str) -> bool:
        """Remove a preference."""
        return self.storage.delete_preference(key)

    # --- Task History ---
    def log_task(self, action_name: str, params: dict[str, Any], status: str) -> None:
        """Record completed task for diagnostics and recall."""
        if not self.is_enabled:
            return
        params_str = json.dumps(params)
        self.storage.log_task(action_name, params_str, status)

    def get_task_history(self, limit: int = 10) -> list[dict[str, Any]]:
        if not self.is_enabled:
            return []
        return self.storage.get_recent_tasks(limit)

    # --- AI Context Injection ---
    def get_prompt_context(self) -> str:
        """Format stored preferences and facts for injection into the AI Brain."""
        if not self.is_enabled:
            return ""

        parts = []

        # 1. Preferences
        prefs = self.list_preferences()
        if prefs:
            pref_lines = [f"- {p['key']}: {p['value']}" for p in prefs]
            parts.append("User Preferences:\n" + "\n".join(pref_lines))

        # 2. Long-term Memories
        memories = self.recall_memories()
        if memories:
            mem_lines = [f"- {m['memory_text']}" for m in memories[:15]]
            parts.append("Remembered Personal Context:\n" + "\n".join(mem_lines))

        return "\n\n".join(parts)

