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
        """Validate input parameters before execution against the JSON Schema.

        Validates:
        - Required keys exist and are not None (unless schema explicitly permits null)
        - Parameter types match schema (string, integer, number, boolean, array, object)
        - Allowed values (enum constraints)
        - Numeric limits (minimum, maximum)
        - String length constraints (minLength, maxLength)
        - Disallows undeclared parameters if additionalProperties is False
        """
        schema = self.get_parameters_schema() or {}
        properties: dict[str, Any] = schema.get("properties", {})
        required_keys: list[str] = schema.get("required", [])

        # 1. Required keys
        for req in required_keys:
            if req not in params:
                raise ValueError(f"Missing required parameter '{req}' for tool '{self.name}'.")
            if params[req] is None and properties.get(req, {}).get("type") != "null":
                raise ValueError(f"Required parameter '{req}' cannot be null for tool '{self.name}'.")

        # 2. Check additional properties
        if schema.get("additionalProperties") is False:
            unknown = set(params.keys()) - set(properties.keys())
            if unknown:
                raise ValueError(
                    f"Unexpected parameters for tool '{self.name}': {', '.join(sorted(unknown))}."
                )

        # 3. Property constraints
        for key, val in params.items():
            if key not in properties:
                continue
            prop_schema = properties[key]
            expected_type = prop_schema.get("type")

            if val is None:
                if expected_type != "null":
                    raise ValueError(f"Parameter '{key}' cannot be null for tool '{self.name}'.")
                continue

            # Type checks
            if expected_type == "string":
                if not isinstance(val, str):
                    raise ValueError(
                        f"Parameter '{key}' for tool '{self.name}' must be a string, got {type(val).__name__}."
                    )
                if "minLength" in prop_schema and len(val) < prop_schema["minLength"]:
                    raise ValueError(
                        f"Parameter '{key}' must have at least {prop_schema['minLength']} characters."
                    )
                if "maxLength" in prop_schema and len(val) > prop_schema["maxLength"]:
                    raise ValueError(
                        f"Parameter '{key}' must have at most {prop_schema['maxLength']} characters."
                    )
            elif expected_type == "integer":
                if not isinstance(val, int) or isinstance(val, bool):
                    raise ValueError(
                        f"Parameter '{key}' for tool '{self.name}' must be an integer, got {type(val).__name__}."
                    )
                if "minimum" in prop_schema and val < prop_schema["minimum"]:
                    raise ValueError(
                        f"Parameter '{key}' must be at least {prop_schema['minimum']}, got {val}."
                    )
                if "maximum" in prop_schema and val > prop_schema["maximum"]:
                    raise ValueError(
                        f"Parameter '{key}' must be at most {prop_schema['maximum']}, got {val}."
                    )
            elif expected_type == "number":
                if not isinstance(val, (int, float)) or isinstance(val, bool):
                    raise ValueError(
                        f"Parameter '{key}' for tool '{self.name}' must be a number, got {type(val).__name__}."
                    )
                if "minimum" in prop_schema and val < prop_schema["minimum"]:
                    raise ValueError(
                        f"Parameter '{key}' must be at least {prop_schema['minimum']}, got {val}."
                    )
                if "maximum" in prop_schema and val > prop_schema["maximum"]:
                    raise ValueError(
                        f"Parameter '{key}' must be at most {prop_schema['maximum']}, got {val}."
                    )
            elif expected_type == "boolean":
                if not isinstance(val, bool):
                    raise ValueError(
                        f"Parameter '{key}' for tool '{self.name}' must be a boolean, got {type(val).__name__}."
                    )
            elif expected_type == "array":
                if not isinstance(val, list):
                    raise ValueError(
                        f"Parameter '{key}' for tool '{self.name}' must be a list/array, got {type(val).__name__}."
                    )
            elif expected_type == "object":
                if not isinstance(val, dict):
                    raise ValueError(
                        f"Parameter '{key}' for tool '{self.name}' must be an object/dict, got {type(val).__name__}."
                    )

            # Enum checks
            if "enum" in prop_schema and val not in prop_schema["enum"]:
                allowed = prop_schema["enum"]
                raise ValueError(
                    f"Invalid value {val!r} for parameter '{key}' in tool '{self.name}'. "
                    f"Allowed values are: {allowed}."
                )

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

