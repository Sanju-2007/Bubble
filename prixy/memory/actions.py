"""Memory tools allowing Prixy to store, recall, and forget personal context."""

from __future__ import annotations

from typing import Any, Optional

from prixy.actions.base import ActionContext, ActionResult, BaseAction, RiskLevel
from prixy.memory.manager import MemoryManager


class RememberFactAction(BaseAction):
    """Store a personal fact or preference in long-term memory."""

    name = "remember_fact"
    description = "Remember a personal fact, preference, or instruction explicitly shared by the user."
    risk_level = RiskLevel.MEDIUM
    requires_confirmation = False

    def __init__(self, memory_manager: Optional[MemoryManager] = None) -> None:
        self.memory_manager = memory_manager or MemoryManager()

    def get_parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "fact": {
                    "type": "string",
                    "description": "The fact or preference to remember (e.g., 'User prefers instrumental music when studying').",
                },
                "category": {
                    "type": "string",
                    "enum": ["music", "work", "routine", "general"],
                    "description": "Category for the memory.",
                },
            },
            "required": ["fact"],
        }

    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        fact = params["fact"]
        cat = params.get("category", "general")
        mem_id = self.memory_manager.remember_fact(fact, cat)
        return ActionResult.ok(
            data={"memory_id": mem_id, "fact": fact},
            message=f"I will remember that: \"{fact}\".",
        )


class RecallMemoriesAction(BaseAction):
    """Retrieve stored facts and preferences."""

    name = "recall_memories"
    description = "Review remembered personal facts, instructions, and user preferences."
    risk_level = RiskLevel.LOW
    requires_confirmation = False

    def __init__(self, memory_manager: Optional[MemoryManager] = None) -> None:
        self.memory_manager = memory_manager or MemoryManager()

    def get_parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {},
            "required": [],
        }

    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        memories = self.memory_manager.recall_memories()
        prefs = self.memory_manager.list_preferences()
        return ActionResult.ok(
            data={"memories": memories, "preferences": prefs},
            message=f"Retrieved {len(memories)} remembered facts and {len(prefs)} preferences.",
        )


class ForgetMemoryAction(BaseAction):
    """Delete a fact or preference from memory."""

    name = "forget_memory"
    description = "Delete or forget a specific fact or preference from personal memory."
    risk_level = RiskLevel.MEDIUM
    requires_confirmation = False

    def __init__(self, memory_manager: Optional[MemoryManager] = None) -> None:
        self.memory_manager = memory_manager or MemoryManager()

    def get_parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "memory_id": {
                    "type": "integer",
                    "description": "ID of the memory to delete.",
                },
                "preference_key": {
                    "type": "string",
                    "description": "Key of the preference to delete.",
                },
            },
            "required": [],
        }

    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        mem_id = params.get("memory_id")
        pref_key = params.get("preference_key")

        deleted = False
        if mem_id is not None:
            deleted = self.memory_manager.delete_memory(mem_id)
        elif pref_key is not None:
            deleted = self.memory_manager.delete_preference(pref_key)

        if deleted:
            return ActionResult.ok(message="Memory removed successfully.")
        return ActionResult.fail(error="Memory not found or not specified.")

