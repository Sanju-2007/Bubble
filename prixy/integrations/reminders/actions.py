"""Apple Reminders integration for Prixy on macOS.

Integrates directly with macOS Reminders.app via AppleScript automation.
Provides voice-controlled task management like Siri.
"""

from __future__ import annotations

import asyncio
import platform
import subprocess
from typing import Any, Optional

from prixy.actions.base import ActionContext, ActionResult, BaseAction, RiskLevel
from prixy.core.logging import get_logger

logger = get_logger("integrations.reminders")


class RemindersAdapter:
    """Interface to macOS Reminders.app."""

    def __init__(self, mock_mode: bool = False) -> None:
        self.mock_mode = mock_mode or (platform.system() != "Darwin")
        self._mock_reminders: list[dict[str, Any]] = [
            {"id": "rem_1", "title": "Buy groceries", "completed": False},
            {"id": "rem_2", "title": "Check project PR", "completed": False},
        ]

    async def _run_applescript(self, script: str) -> str:
        """Execute an AppleScript snippet asynchronously with a timeout."""
        try:
            proc = await asyncio.create_subprocess_exec(
                "osascript",
                "-e",
                script,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=8.0)
            if proc.returncode == 0:
                return stdout.decode("utf-8").strip()
            err_msg = stderr.decode("utf-8").strip()
            logger.warning(f"Reminders AppleScript error: {err_msg}")
            return ""
        except Exception as e:
            logger.warning(f"Failed to execute Reminders AppleScript: {e}")
            return ""

    async def create_reminder(self, title: str, notes: Optional[str] = None) -> bool:
        if self.mock_mode:
            self._mock_reminders.append({"id": f"rem_{len(self._mock_reminders)+1}", "title": title, "completed": False})
            return True

        safe_title = title.replace('\\', '\\\\').replace('"', '\\"')
        safe_notes = (notes or "").replace('\\', '\\\\').replace('"', '\\"')
        script = f"""
        tell application "Reminders"
            try
                set targetList to default list
                make new reminder at end of targetList with properties {{name:"{safe_title}", body:"{safe_notes}"}}
                return "ok"
            on error errText
                return "error: " & errText
            end try
        end tell
        """
        res = await self._run_applescript(script)
        return res == "ok"

    async def list_pending_reminders(self, limit: int = 5) -> list[str]:
        if self.mock_mode:
            return [r["title"] for r in self._mock_reminders if not r["completed"]][:limit]

        script = f"""
        tell application "Reminders"
            try
                set rNames to {{}}
                set uncompletedItems to (every reminder of default list whose completed is false)
                set maxCount to {limit}
                if (count of uncompletedItems) < maxCount then
                    set maxCount to (count of uncompletedItems)
                end if
                repeat with i from 1 to maxCount
                    set end of rNames to (name of item i of uncompletedItems)
                end repeat
                set AppleScript's text item delimiters to "||"
                return rNames as text
            on error
                return ""
            end try
        end tell
        """
        output = await self._run_applescript(script)
        if not output:
            return []
        return [item.strip() for item in output.split("||") if item.strip()]


class CreateReminderAction(BaseAction):
    """Create a new reminder in Apple Reminders."""

    def __init__(self, adapter: Optional[RemindersAdapter] = None) -> None:
        self.adapter = adapter or RemindersAdapter()

    @property
    def name(self) -> str:
        return "create_reminder"

    @property
    def description(self) -> str:
        return "Add a new reminder or to-do task to Apple Reminders (e.g., 'Remind me to call John at 5pm')."

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.LOW

    def get_parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "title": {
                    "type": "string",
                    "description": "The title or action of the reminder (e.g. 'Buy groceries', 'Call doctor').",
                },
                "notes": {
                    "type": "string",
                    "description": "Optional notes or additional details for the reminder.",
                },
            },
            "required": ["title"],
        }

    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        title = params.get("title", "").strip()
        notes = params.get("notes", "").strip()
        if not title:
            return ActionResult.fail(error="Reminder title cannot be empty.")

        success = await self.adapter.create_reminder(title, notes=notes or None)
        if success:
            msg = f"I've added '{title}' to your Reminders."
            return ActionResult.ok(data={"title": title, "notes": notes}, message=msg)
        else:
            return ActionResult.fail(
                error="Could not create reminder in Reminders.app.",
                message="I couldn't create that reminder. Check that Reminders automation is allowed in System Settings.",
            )


class ListRemindersAction(BaseAction):
    """List pending reminders from Apple Reminders."""

    def __init__(self, adapter: Optional[RemindersAdapter] = None) -> None:
        self.adapter = adapter or RemindersAdapter()

    @property
    def name(self) -> str:
        return "list_reminders"

    @property
    def description(self) -> str:
        return "List your active, uncompleted reminders from Apple Reminders."

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.LOW

    def get_parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "description": "Maximum number of reminders to fetch (default: 5).",
                }
            },
            "required": [],
        }

    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        limit = params.get("limit", 5)
        reminders = await self.adapter.list_pending_reminders(limit=limit)

        if not reminders:
            return ActionResult.ok(data={"reminders": []}, message="You don't have any pending reminders.")

        bullet_list = "\n".join(f"• {r}" for r in reminders)
        spoken_msg = f"You have {len(reminders)} pending reminder{'s' if len(reminders) > 1 else ''}: {', '.join(reminders)}."
        return ActionResult.ok(data={"reminders": reminders}, message=spoken_msg)
