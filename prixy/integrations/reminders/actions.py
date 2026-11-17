"""Apple Reminders integration for Prixy on macOS.

Integrates directly with macOS Reminders.app via AppleScript automation.
Provides voice-controlled task management like Siri.
"""

from __future__ import annotations

import asyncio
import datetime
import platform
import re
import subprocess
from typing import Any, Optional

from prixy.actions.base import ActionContext, ActionResult, BaseAction, RiskLevel
from prixy.core.logging import get_logger

logger = get_logger("integrations.reminders")


def _escape_applescript_string(value: str) -> str:
    """Escape user text before embedding it in an AppleScript string literal."""
    return (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", "\\r")
        .replace("\n", "\\n")
        .replace("\t", "\\t")
    )


WEEKDAYS = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}


def parse_reminder_due_date(raw: str, now: Optional[datetime.datetime] = None) -> Optional[datetime.datetime]:
    """Parse reminder due date and time expressions into a datetime object.

    Handles:
      • ISO formats: '2026-11-17 17:00:00', '2026-11-18'
      • Natural days: 'tomorrow', 'today', 'tomorrow morning', 'tonight'
      • Specific times: '5pm', '17:30', '9:15 am'
      • Combinations: 'tomorrow at 5pm', 'today at 6:30 pm'
      • Weekdays: 'on Monday at 10am', 'Friday at 3pm', 'Saturday'
    """
    if not raw or not raw.strip():
        return None
    raw = raw.strip()
    now = now or datetime.datetime.now()

    # 1. Try ISO formats
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M",
        "%Y-%m-%d",
    ):
        try:
            dt = datetime.datetime.strptime(raw, fmt)
            if fmt == "%Y-%m-%d":
                dt = dt.replace(hour=9, minute=0, second=0)
            return dt
        except ValueError:
            pass

    lower = raw.lower().strip()
    is_tomorrow = "tomorrow" in lower
    is_today = "today" in lower

    # Check for weekday expressions
    target_weekday: Optional[int] = None
    for day_name, day_num in WEEKDAYS.items():
        if re.search(rf"\b{day_name}\b", lower):
            target_weekday = day_num
            lower = re.sub(rf"\b(on|next)?\s*{day_name}\b", "", lower).strip()
            break

    # Strip day & connector keywords to isolate time part
    time_part = (
        lower.replace("tomorrow", "")
        .replace("today", "")
        .replace("at", "")
        .strip()
    )

    # Default times for named dayparts
    hour = 9
    minute = 0
    second = 0
    has_time = False

    if not time_part:
        # Bare day e.g. "tomorrow", "Friday" -> default to 9:00 AM
        has_time = True
        hour = 9
        minute = 0
    elif time_part in ("morning", "in the morning"):
        has_time = True
        hour = 9
    elif time_part in ("afternoon", "in the afternoon", "noon", "midday"):
        has_time = True
        hour = 12 if "noon" in time_part or "midday" in time_part else 14
    elif time_part in ("evening", "in the evening", "tonight"):
        has_time = True
        hour = 18
    else:
        m = re.match(r"^(\d{1,2})(?::(\d{1,2}))?(?::(\d{1,2}))?\s*(am|pm)?$", time_part)
        if not m:
            return None

        has_time = True
        raw_hour = int(m.group(1))
        minute = int(m.group(2) or 0)
        second = int(m.group(3) or 0)
        meridiem = m.group(4)

        # Range validation
        if meridiem in ("am", "pm"):
            if not 1 <= raw_hour <= 12:
                raise ValueError(f"Invalid hour '{raw_hour}'. With AM/PM, hours must be between 1 and 12.")
            hour = 0 if (meridiem == "am" and raw_hour == 12) else (raw_hour + 12 if (meridiem == "pm" and raw_hour < 12) else raw_hour)
        else:
            if not 0 <= raw_hour <= 23:
                raise ValueError(f"Invalid hour '{raw_hour}'. Hours must be between 0 and 23.")
            hour = raw_hour

        if not 0 <= minute <= 59:
            raise ValueError(f"Invalid minute '{minute}'. Minutes must be between 0 and 59.")
        if not 0 <= second <= 59:
            raise ValueError(f"Invalid second '{second}'. Seconds must be between 0 and 59.")

    if not has_time:
        return None

    # Calculate target date
    target_date = now.date()
    if is_tomorrow:
        target_date += datetime.timedelta(days=1)
    elif target_weekday is not None:
        days_ahead = (target_weekday - now.weekday()) % 7
        if days_ahead == 0:
            cand = datetime.datetime(target_date.year, target_date.month, target_date.day, hour, minute, second)
            if cand <= now:
                days_ahead = 7
        target_date += datetime.timedelta(days=days_ahead)
    elif not is_today:
        cand = datetime.datetime(target_date.year, target_date.month, target_date.day, hour, minute, second)
        if cand <= now:
            target_date += datetime.timedelta(days=1)

    return datetime.datetime(target_date.year, target_date.month, target_date.day, hour, minute, second)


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
        proc = None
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
                output = stdout.decode("utf-8").strip()
                if output.startswith("ERROR:"):
                    raise RuntimeError(output.removeprefix("ERROR:").strip())
                return output
            err_msg = stderr.decode("utf-8").strip()
            logger.warning(f"Reminders AppleScript error: {err_msg}")
            raise RuntimeError(err_msg or f"osascript exited with status {proc.returncode}")
        except asyncio.TimeoutError as e:
            if proc is not None and proc.returncode is None:
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
                await proc.communicate()
            logger.warning("Reminders AppleScript timed out after 8 seconds.")
            raise RuntimeError("Reminders automation timed out.") from e
        except Exception as e:
            logger.warning(f"Failed to execute Reminders AppleScript: {e}")
            raise

    async def create_reminder(
        self,
        title: str,
        notes: Optional[str] = None,
        due_date: Optional[datetime.datetime | str] = None,
    ) -> bool:
        if isinstance(due_date, str):
            due_date = parse_reminder_due_date(due_date)

        if self.mock_mode:
            self._mock_reminders.append({
                "id": f"rem_{len(self._mock_reminders)+1}",
                "title": title,
                "notes": notes,
                "due_date": due_date.isoformat() if due_date else None,
                "completed": False,
            })
            return True

        safe_title = _escape_applescript_string(title)
        safe_notes = _escape_applescript_string(notes or "")

        if due_date:
            script = f"""
            tell application "Reminders"
                try
                    set targetList to default list
                    set d to current date
                    set year of d to {due_date.year}
                    set month of d to {due_date.month}
                    set day of d to {due_date.day}
                    set hours of d to {due_date.hour}
                    set minutes of d to {due_date.minute}
                    set seconds of d to {due_date.second}
                    make new reminder at end of targetList with properties {{name:"{safe_title}", body:"{safe_notes}", due date:d}}
                    return "ok"
                on error errText
                    return "error: " & errText
                end try
            end tell
            """
        else:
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
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 50:
            raise ValueError("Reminder limit must be an integer between 1 and 50.")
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
            on error errText
                return "ERROR:" & errText
            end try
        end tell
        """
        output = await self._run_applescript(script)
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
                "due_date": {
                    "type": "string",
                    "description": "Optional due date or time for the reminder (e.g. '5pm', 'tomorrow at 9am', '2026-11-17 17:00:00').",
                },
            },
            "required": ["title"],
        }

    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        title = params.get("title", "").strip()
        notes = params.get("notes", "").strip()
        due_date_str = params.get("due_date", "").strip() if isinstance(params.get("due_date"), str) else None

        if not title:
            return ActionResult.fail(error="Reminder title cannot be empty.")

        due_dt = None
        if due_date_str:
            try:
                due_dt = parse_reminder_due_date(due_date_str)
            except ValueError as ve:
                return ActionResult.fail(
                    error=str(ve),
                    message=f"I couldn't set that reminder time: {ve}. Please specify a valid time like '5pm' or 'tomorrow at 9am'.",
                )
            if not due_dt:
                return ActionResult.fail(
                    error=f"Could not parse due date or time '{due_date_str}'.",
                    message=f"I couldn't understand the time '{due_date_str}'. Please specify a time like '5pm', 'tomorrow', or 'Friday at 3pm'.",
                )

        success = await self.adapter.create_reminder(title, notes=notes or None, due_date=due_dt)
        if success:
            if due_dt:
                time_str = due_dt.strftime("%A at %I:%M %p")
                msg = f"I've added '{title}' for {time_str} to your Reminders."
            else:
                msg = f"I've added '{title}' to your Reminders."
            return ActionResult.ok(
                data={
                    "title": title,
                    "notes": notes,
                    "due_date": due_dt.isoformat() if due_dt else None,
                },
                message=msg,
            )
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
                    "minimum": 1,
                    "maximum": 50,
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
