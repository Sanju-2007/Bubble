"""Central registry and executor for Prixy tools and actions."""

from __future__ import annotations

from typing import Any, Optional

from prixy.actions.base import ActionContext, ActionResult, BaseAction, RiskLevel
from prixy.core.event_bus import Event, EventType, get_event_bus
from prixy.core.logging import get_logger

logger = get_logger("action_registry")


class ActionRegistry:
    """Manages available actions and securely governs their execution."""

    def __init__(self, enforce_confirmation: Optional[bool] = None) -> None:
        self._actions: dict[str, BaseAction] = {}
        self._event_bus = get_event_bus()
        self.enforce_confirmation = enforce_confirmation

    def register(self, action: BaseAction) -> None:
        """Register a new action with the assistant."""
        if not action.name:
            raise ValueError("Action must define a valid name.")
        self._actions[action.name] = action
        logger.info(f"Registered action: '{action.name}' (Risk: {action.risk_level.value})")

    def unregister(self, action_name: str) -> None:
        """Remove an action from the registry."""
        if action_name in self._actions:
            del self._actions[action_name]
            logger.info(f"Unregistered action: '{action_name}'")

    def get(self, action_name: str) -> Optional[BaseAction]:
        """Look up an action by name."""
        return self._actions.get(action_name)

    def list_actions(self) -> list[BaseAction]:
        """Retrieve all currently registered actions."""
        return list(self._actions.values())

    def get_openai_tools(self) -> list[dict[str, Any]]:
        """Export all registered actions in OpenAI Tools JSON schema format."""
        return [action.to_openai_tool() for action in self._actions.values()]

    async def execute(
        self,
        action_name: str,
        params: dict[str, Any],
        context: Optional[ActionContext] = None,
    ) -> ActionResult:
        """Execute a tool request safely through validation and permission checks."""
        ctx = context or ActionContext()
        action = self.get(action_name)

        if not action:
            error_msg = f"Unknown action: '{action_name}' is not registered."
            logger.error(error_msg)
            return ActionResult.fail(error=error_msg)

        logger.info(f"Evaluating action '{action_name}' with risk level '{action.risk_level.value}'")

        # 1. Emit action requested event
        self._event_bus.publish(
            Event(
                event_type=EventType.ACTION_REQUESTED,
                payload={"action": action_name, "params": params, "risk": action.risk_level.value},
            )
        )

        # 2. Validate before confirmation so the approval prompt can show the
        # exact action details and malformed calls never reach a user prompt.
        try:
            validated_params = action.validate_inputs(params)
        except Exception as ve:
            error_msg = f"Validation failed for action '{action_name}': {ve}"
            logger.error(error_msg)
            self._event_bus.publish(
                Event(
                    event_type=EventType.ACTION_FAILED,
                    payload={"action": action_name, "error": str(ve)},
                )
            )
            return ActionResult.fail(error=str(ve), message=error_msg)

        # 3. Check if confirmation is required and not yet granted
        # Outbound actions always require explicit approval. The legacy global
        # auto-approve preference must not bypass a safety gate.
        should_enforce = self.enforce_confirmation if self.enforce_confirmation is not None else True
        needs_confirm = (action.requires_confirmation or action.risk_level == RiskLevel.HIGH) and should_enforce
        if needs_confirm and not ctx.confirmed_by_user:
            try:
                prepared = await action.prepare_confirmation(validated_params)
            except Exception as exc:
                return ActionResult.fail(error=f"Could not prepare confirmation for '{action_name}': {exc}")
            if not prepared.requires_confirmation:
                return prepared
            prompt = prepared.confirmation_prompt or action.confirmation_prompt(validated_params)
            bound_params = prepared.data if isinstance(prepared.data, dict) else validated_params
            logger.warning(f"Action '{action_name}' intercepted: confirmation required.")

            self._event_bus.publish(
                Event(
                    event_type=EventType.ACTION_CONFIRMATION_REQUIRED,
                payload={"action": action_name, "params": bound_params, "prompt": prompt},
                )
            )

            return ActionResult.needs_confirmation(
                prompt=prompt,
                data={"action": action_name, "params": bound_params},
                metadata={"risk_level": action.risk_level.value},
            )

        # 4. Controlled Execution
        try:
            result = await action.execute(validated_params, ctx)
            if result.success:
                self._event_bus.publish(
                    Event(
                        event_type=EventType.ACTION_EXECUTED,
                        payload={"action": action_name, "result": result.data},
                    )
                )
            else:
                self._event_bus.publish(
                    Event(
                        event_type=EventType.ACTION_FAILED,
                        payload={"action": action_name, "error": result.error},
                    )
                )
            return result
        except Exception as e:
            error_msg = f"Unhandled exception during execution of '{action_name}': {e}"
            logger.critical(error_msg, exc_info=True)
            self._event_bus.publish(
                Event(
                    event_type=EventType.ACTION_FAILED,
                    payload={"action": action_name, "error": str(e)},
                )
            )
            return ActionResult.fail(error=str(e), message=error_msg)


_global_registry: ActionRegistry | None = None


def get_action_registry() -> ActionRegistry:
    """Retrieve the singleton ActionRegistry instance."""
    global _global_registry
    if _global_registry is None:
        _global_registry = ActionRegistry()
    return _global_registry

