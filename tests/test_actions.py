"""Unit tests for Prixy Action System and Safety Interception."""

import unittest
from typing import Any

from prixy.actions.base import ActionContext, ActionResult, BaseAction, RiskLevel
from prixy.actions.registry import ActionRegistry


class MockLowRiskAction(BaseAction):
    """Safe read-only mock action."""

    name = "mock_low_risk"
    description = "Mock query action that runs safely without confirmation."
    risk_level = RiskLevel.LOW
    requires_confirmation = False

    def get_parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query."}
            },
            "required": ["query"],
        }

    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        return ActionResult.ok(data=f"Found results for: {params['query']}")


class MockHighRiskAction(BaseAction):
    """High risk mock action (e.g., initiating a call)."""

    name = "mock_call"
    description = "Mock calling action that requires user confirmation."
    risk_level = RiskLevel.HIGH
    requires_confirmation = True

    def get_parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "contact_name": {"type": "string", "description": "Contact to call."}
            },
            "required": ["contact_name"],
        }

    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        return ActionResult.ok(data=f"Call connected to {params['contact_name']}")


class TestActionRegistry(unittest.IsolatedAsyncioTestCase):
    """Test suite for tool registry, OpenAI schema exports, and risk validation."""

    def setUp(self) -> None:
        self.registry = ActionRegistry(enforce_confirmation=True)
        self.registry.register(MockLowRiskAction())
        self.registry.register(MockHighRiskAction())

    def test_openai_tool_schema_export(self) -> None:
        tools = self.registry.get_openai_tools()
        self.assertEqual(len(tools), 2)
        tool_names = [t["function"]["name"] for t in tools]
        self.assertIn("mock_low_risk", tool_names)
        self.assertIn("mock_call", tool_names)

        # Verify JSON schema structure
        low_risk = next(t for t in tools if t["function"]["name"] == "mock_low_risk")
        self.assertEqual(low_risk["type"], "function")
        self.assertEqual(low_risk["function"]["parameters"]["required"], ["query"])

    async def test_low_risk_action_executes_without_confirmation(self) -> None:
        res = await self.registry.execute("mock_low_risk", {"query": "weather in Tokyo"})
        self.assertTrue(res.success)
        self.assertFalse(res.requires_confirmation)
        self.assertEqual(res.data, "Found results for: weather in Tokyo")

    async def test_high_risk_action_intercepted_without_confirmation(self) -> None:
        # Context without user confirmation
        ctx = ActionContext(confirmed_by_user=False)
        res = await self.registry.execute("mock_call", {"contact_name": "Rahul"}, ctx)

        self.assertFalse(res.success)
        self.assertTrue(res.requires_confirmation)
        self.assertIn("confirmation", res.confirmation_prompt.lower())

    async def test_high_risk_action_executes_when_confirmed(self) -> None:
        # Context with explicit user confirmation
        ctx = ActionContext(confirmed_by_user=True)
        res = await self.registry.execute("mock_call", {"contact_name": "Rahul"}, ctx)

        self.assertTrue(res.success)
        self.assertFalse(res.requires_confirmation)
        self.assertEqual(res.data, "Call connected to Rahul")

    async def test_parameter_validation_failure(self) -> None:
        # Missing required parameter 'query'
        res = await self.registry.execute("mock_low_risk", {})
        self.assertFalse(res.success)
        self.assertIn("Missing required parameter 'query'", res.error)

    async def test_parameter_type_validation_failure(self) -> None:
        # String parameter given an integer
        res = await self.registry.execute("mock_low_risk", {"query": 12345})
        self.assertFalse(res.success)
        self.assertIn("must be a string", res.error)

    async def test_parameter_null_rejection(self) -> None:
        # Required parameter passed as None
        res = await self.registry.execute("mock_low_risk", {"query": None})
        self.assertFalse(res.success)
        self.assertIn("cannot be null", res.error)

    async def test_enum_and_numeric_validation(self) -> None:
        class MockConfigAction(BaseAction):
            name = "mock_config"
            description = "Config with enums and numbers."
            def get_parameters_schema(self):
                return {
                    "type": "object",
                    "properties": {
                        "mode": {"type": "string", "enum": ["fast", "slow"]},
                        "level": {"type": "integer", "minimum": 1, "maximum": 10},
                    },
                    "required": ["mode", "level"],
                }
            async def execute(self, params, ctx):
                return ActionResult.ok()

        self.registry.register(MockConfigAction())

        # Invalid enum value
        res_enum = await self.registry.execute("mock_config", {"mode": "turbo", "level": 5})
        self.assertFalse(res_enum.success)
        self.assertIn("Allowed values are: ['fast', 'slow']", res_enum.error)

        # Level too high (above maximum 10)
        res_max = await self.registry.execute("mock_config", {"mode": "fast", "level": 15})
        self.assertFalse(res_max.success)
        self.assertIn("must be at most 10", res_max.error)

        # Level too low (below minimum 1)
        res_min = await self.registry.execute("mock_config", {"mode": "fast", "level": 0})
        self.assertFalse(res_min.success)
        self.assertIn("must be at least 1", res_min.error)

        # Valid input passes
        res_ok = await self.registry.execute("mock_config", {"mode": "fast", "level": 5})
        self.assertTrue(res_ok.success)

    async def test_unknown_action(self) -> None:
        res = await self.registry.execute("non_existent_tool", {})
        self.assertFalse(res.success)
        self.assertIn("is not registered", res.error)


if __name__ == "__main__":
    unittest.main()

