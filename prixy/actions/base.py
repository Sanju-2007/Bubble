"""Base specifications for Prixy tools and executable actions.

Every action executable by the AI brain must inherit from BaseAction, define its
JSON Schema inputs, specify its risk level, and declare confirmation requirements.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


class RiskLevel(str, Enum):
    """Safety and risk classification for assistant capabilities."""

    LOW = "low"          # Read-only queries, music playback/pause, status checks
    MEDIUM = "medium"    # Changing settings, switching apps, altering local preferences
    HIGH = "high"        # Outbound calls (WhatsApp), sending messages, deleting data


@dataclass
class ActionContext:
    """Runtime context passed into action execution."""

    user_id: str = "primary_user"
    session_id: str = "default_session"
    confirmed_by_user: bool = False
    timestamp: float = field(default_factory=time.time)


@dataclass
class ActionResult:
    """Standardized result returned by any Prixy action."""

    success: bool
    data: Optional[Any] = None
    message: str = ""
    error: Optional[str] = None
    requires_confirmation: bool = False
    confirmation_prompt: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def ok(cls, data: Any = None, message: str = "Action completed successfully.") -> ActionResult:
        """Helper to construct a successful result."""
        return cls(success=True, data=data, message=message)

    @classmethod
    def fail(cls, error: str, message: str = "Action failed to execute.") -> ActionResult:
        """Helper to construct a failure result."""
        return cls(success=False, error=error, message=message)

    @classmethod
    def needs_confirmation(
        cls,
        prompt: str,
        data: Optional[Any] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> ActionResult:
        """Helper to construct an action interception requesting explicit user approval."""
        return cls(
            success=False,
            requires_confirmation=True,
            confirmation_prompt=prompt,
            data=data,
            message="User confirmation required before execution.",
            metadata=metadata or {},
        )


class BaseAction(ABC):
    """Abstract base class for all tools available to the Prixy assistant."""

    name: str
    description: str
    risk_level: RiskLevel = RiskLevel.LOW
    requires_confirmation: bool = False

    @abstractmethod
    def get_parameters_schema(self) -> dict[str, Any]:
        """Return the JSON Schema object describing the tool parameters."""
        pass

    def validate_inputs(self, params: dict[str, Any]) -> dict[str, Any]:
        """Validate input parameters before execution.

        Subclasses may override this to perform deep type or constraint checks.
        """
        schema = self.get_parameters_schema()
        required_keys = schema.get("required", [])
        for req in required_keys:
            if req not in params:
                raise ValueError(f"Missing required parameter '{req}' for tool '{self.name}'.")
        return params

    def confirmation_prompt(self, params: dict[str, Any]) -> str:
        """Return the user-facing details for a gated action."""
        return f"Prixy requires your confirmation to execute '{self.name}'."

    async def prepare_confirmation(self, params: dict[str, Any]) -> ActionResult:
        """Prepare a confirmation result; outbound actions can resolve/bind targets here."""
        return ActionResult.needs_confirmation(
            prompt=self.confirmation_prompt(params),
            data=params,
        )

    @abstractmethod
    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        """Execute the action asynchronously within a controlled context."""
        pass

    def to_openai_tool(self) -> dict[str, Any]:
        """Format this action as an OpenAI Tool definition."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.get_parameters_schema(),
            },
        }

