"""Unit tests for Prixy Dialogue Context Manager."""

import unittest

from prixy.brain.context import ChatMessage, DialogueContext, MessageRole


class TestDialogueContext(unittest.TestCase):
    """Test suite for conversation history tracking, message formatting, and pruning."""

    def test_system_prompt_present(self) -> None:
        ctx = DialogueContext(system_prompt="Custom System Prompt")
        msgs = ctx.get_messages_for_api()
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0]["role"], "system")
        self.assertEqual(msgs[0]["content"], "Custom System Prompt")

    def test_message_flow(self) -> None:
        ctx = DialogueContext()
        ctx.add_user_message("What is the time?")
        ctx.add_assistant_message("It is 10:30 AM.")

        msgs = ctx.get_messages_for_api()
        self.assertEqual(len(msgs), 3)  # system + user + assistant
        self.assertEqual(msgs[1]["role"], "user")
        self.assertEqual(msgs[1]["content"], "What is the time?")
        self.assertEqual(msgs[2]["role"], "assistant")
        self.assertEqual(msgs[2]["content"], "It is 10:30 AM.")
        self.assertEqual(ctx.turn_count, 1)

    def test_tool_calling_messages(self) -> None:
        ctx = DialogueContext()
        ctx.add_user_message("Check system status")
        tool_calls = [
            {"id": "call_1", "type": "function", "function": {"name": "get_status", "arguments": "{}"}}
        ]
        ctx.add_assistant_message(content=None, tool_calls=tool_calls)
        ctx.add_tool_result("call_1", "get_status", '{"status": "online"}')

        msgs = ctx.get_messages_for_api()
        self.assertEqual(len(msgs), 4)
        self.assertEqual(msgs[2]["tool_calls"], tool_calls)
        self.assertEqual(msgs[3]["role"], "tool")
        self.assertEqual(msgs[3]["name"], "get_status")
        self.assertEqual(msgs[3]["tool_call_id"], "call_1")

    def test_sliding_window_pruning(self) -> None:
        # Set max_turns to 2 (so max 6 messages retained in history)
        ctx = DialogueContext(max_turns=2)
        for i in range(10):
            ctx.add_user_message(f"User message {i}")
            ctx.add_assistant_message(f"Assistant reply {i}")

        msgs = ctx.get_messages_for_api()
        # 1 system message + at most 6 history messages = 7 total
        self.assertLessEqual(len(msgs), 7)
        # Should retain the most recent message
        self.assertIn("Assistant reply 9", msgs[-1]["content"])

    def test_clear_history(self) -> None:
        ctx = DialogueContext()
        ctx.add_user_message("Hello")
        ctx.add_assistant_message("Hi")
        self.assertEqual(len(ctx.get_messages_for_api()), 3)

        ctx.clear()
        self.assertEqual(len(ctx.get_messages_for_api()), 1)
        self.assertEqual(ctx.turn_count, 0)

    def test_pruning_preserves_atomic_tool_call_groups(self) -> None:
        ctx = DialogueContext(max_turns=2)
        # Turn 1: user + assistant tool call + tool result + assistant final
        ctx.add_user_message("Query 1")
        ctx.add_assistant_message(
            content=None,
            tool_calls=[{"id": "c1", "type": "function", "function": {"name": "f1", "arguments": "{}"}}],
        )
        ctx.add_tool_result("c1", "f1", '{"res": 1}')
        ctx.add_assistant_message("Result 1")

        # Turn 2: user + assistant tool call + tool result + assistant final
        ctx.add_user_message("Query 2")
        ctx.add_assistant_message(
            content=None,
            tool_calls=[{"id": "c2", "type": "function", "function": {"name": "f2", "arguments": "{}"}}],
        )
        ctx.add_tool_result("c2", "f2", '{"res": 2}')
        ctx.add_assistant_message("Result 2")

        # Turn 3: simple user + assistant
        ctx.add_user_message("Query 3")
        ctx.add_assistant_message("Result 3")

        msgs = ctx.get_messages_for_api()
        # First message after system prompt must be a User message
        self.assertEqual(msgs[1]["role"], "user")
        # Ensure no tool message exists without preceding assistant tool_calls
        for i, m in enumerate(msgs[1:], start=1):
            if m["role"] == "tool":
                self.assertEqual(msgs[i-1]["role"], "assistant")
                self.assertIsNotNone(msgs[i-1].get("tool_calls"))


if __name__ == "__main__":
    unittest.main()

