"""Unit tests for Prixy Memory System and Personal Context Storage."""

import tempfile
import unittest
from pathlib import Path

from prixy.actions.base import ActionContext
from prixy.memory.actions import (
    ForgetMemoryAction,
    RecallMemoriesAction,
    RememberFactAction,
)
from prixy.memory.manager import MemoryManager
from prixy.memory.storage import MemoryStorage


class TestMemorySystem(unittest.IsolatedAsyncioTestCase):
    """Test suite for user preferences, long-term memory, privacy controls, and prompt injection."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        db_path = Path(self.temp_dir.name) / "test_memory.db"
        self.storage = MemoryStorage(db_path=db_path)
        self.manager = MemoryManager(storage=self.storage, is_enabled=True)

        self.remember_action = RememberFactAction(self.manager)
        self.recall_action = RecallMemoriesAction(self.manager)
        self.forget_action = ForgetMemoryAction(self.manager)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_preferences_crud(self) -> None:
        # 1. Set
        self.manager.set_preference("music_genre", "instrumental lo-fi", category="music")
        # 2. Get
        val = self.manager.get_preference("music_genre")
        self.assertEqual(val, "instrumental lo-fi")

        # 3. List
        prefs = self.manager.list_preferences()
        self.assertEqual(len(prefs), 1)
        self.assertEqual(prefs[0]["key"], "music_genre")

        # 4. Delete
        deleted = self.manager.delete_preference("music_genre")
        self.assertTrue(deleted)
        self.assertIsNone(self.manager.get_preference("music_genre"))

    def test_long_term_memories_crud(self) -> None:
        mem_id = self.manager.remember_fact("User prefers dark mode interfaces", category="ui")
        self.assertGreater(mem_id, 0)

        memories = self.manager.recall_memories()
        self.assertEqual(len(memories), 1)
        self.assertEqual(memories[0]["memory_text"], "User prefers dark mode interfaces")

        deleted = self.manager.delete_memory(mem_id)
        self.assertTrue(deleted)
        self.assertEqual(len(self.manager.recall_memories()), 0)

    def test_privacy_disabled_toggle(self) -> None:
        # Disable memory
        self.manager.set_enabled(False)

        mem_id = self.manager.remember_fact("Secret information")
        self.assertEqual(mem_id, 0)
        self.assertEqual(len(self.manager.recall_memories()), 0)

        self.manager.set_preference("key", "val")
        self.assertIsNone(self.manager.get_preference("key"))

    def test_prompt_context_generation(self) -> None:
        self.manager.set_preference("preferred_voice", "nova")
        self.manager.remember_fact("User studies computer science")

        context_str = self.manager.get_prompt_context()
        self.assertIn("preferred_voice: nova", context_str)
        self.assertIn("User studies computer science", context_str)

    async def test_remember_fact_action(self) -> None:
        ctx = ActionContext()
        res = await self.remember_action.execute({"fact": "I prefer instrumental music when studying"}, ctx)
        self.assertTrue(res.success)
        self.assertIn("I will remember that", res.message)

        memories = self.manager.recall_memories()
        self.assertEqual(len(memories), 1)
        self.assertIn("instrumental music", memories[0]["memory_text"])

    async def test_recall_and_forget_actions(self) -> None:
        ctx = ActionContext()
        # Remember first
        await self.remember_action.execute({"fact": "Meeting at 3 PM"}, ctx)

        # Recall
        recall_res = await self.recall_action.execute({}, ctx)
        self.assertTrue(recall_res.success)
        mem_id = recall_res.data["memories"][0]["id"]

        # Forget
        forget_res = await self.forget_action.execute({"memory_id": mem_id}, ctx)
        self.assertTrue(forget_res.success)
        self.assertEqual(len(self.manager.recall_memories()), 0)

    def test_in_memory_sqlite_persists_schema_across_operations(self) -> None:
        mem_storage = MemoryStorage(db_path=":memory:")
        try:
            # Operation 1: Save preference
            mem_storage.set_preference("dark_mode", "true", "ui")
            # Operation 2: Read preference (in previous implementation, this opened a new connection and failed)
            val = mem_storage.get_preference("dark_mode")
            self.assertEqual(val, "true")

            # Operation 3: Insert memory
            m_id = mem_storage.add_memory("Remember to buy milk", category="notes")
            self.assertGreater(m_id, 0)

            # Operation 4: Retrieve memory
            memories = mem_storage.get_all_memories()
            self.assertEqual(len(memories), 1)
            self.assertEqual(memories[0]["memory_text"], "Remember to buy milk")
        finally:
            mem_storage.close()


if __name__ == "__main__":
    unittest.main()

