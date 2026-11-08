"""Unit tests for Prixy LLM Clients."""

import unittest

from prixy.brain.llm_client import LLMResponse, MockLLMClient


class TestLLMClient(unittest.IsolatedAsyncioTestCase):
    """Test suite for LLM message dispatch and mock responses."""

    async def test_mock_llm_text_generation(self) -> None:
        client = MockLLMClient(default_response="Prixy is ready to help.")
        messages = [{"role": "user", "content": "Hello Prixy"}]

        resp = await client.generate_response(messages)
        self.assertIsNotNone(resp.content)
        self.assertIn("Prixy is ready to help.", resp.content)
        self.assertFalse(resp.has_tool_calls)

    async def test_mock_llm_queued_tool_call(self) -> None:
        client = MockLLMClient()
        client.queue_tool_call("mock_tool", {"param1": "test_val"}, call_id="call_999")

        resp = await client.generate_response([{"role": "user", "content": "Run tool"}])
        self.assertTrue(resp.has_tool_calls)
        self.assertEqual(len(resp.tool_calls), 1)
        self.assertEqual(resp.tool_calls[0]["id"], "call_999")
        self.assertEqual(resp.tool_calls[0]["function"]["name"], "mock_tool")


if __name__ == "__main__":
    unittest.main()

