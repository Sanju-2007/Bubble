"""Unit and safety tests for WhatsApp Calling and Confirmation Flow."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from prixy.actions.base import ActionContext
from prixy.integrations.whatsapp.actions import (
    EndWhatsAppCallAction,
    InitiateWhatsAppCallAction,
    OpenWhatsAppChatAction,
    SearchContactsAction,
    SendWhatsAppMessageAction,
    SyncContactsAction,
)
from prixy.integrations.whatsapp.base import Contact
from prixy.integrations.whatsapp.contacts import ContactBookManager
from prixy.integrations.whatsapp.macos_whatsapp import MacOSWhatsAppAdapter


class TestWhatsAppSafety(unittest.IsolatedAsyncioTestCase):
    """Test suite for WhatsApp calling safety barriers, contact disambiguation, and confirmations."""

    async def asyncSetUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        contacts_file = Path(self.temp_dir.name) / "test_contacts.json"
        self.contact_book = ContactBookManager(filepath=contacts_file)

        # Populate controlled test contacts
        self.contact_book._contacts = [
            Contact(name="Rahul Sharma", phone_number="+14155551111", contact_id="c_1"),
            Contact(name="Rahul Verma", phone_number="+14155552222", contact_id="c_2"),
            Contact(name="Alice Wonderland", phone_number="+14155553333", contact_id="c_3"),
        ]
        self.contact_book._save()

        self.adapter = MacOSWhatsAppAdapter(contact_book=self.contact_book, mock_mode=True)
        self.call_action = InitiateWhatsAppCallAction(self.adapter, enforce_confirmation=True)
        self.end_action = EndWhatsAppCallAction(self.adapter)
        self.search_action = SearchContactsAction(self.adapter)
        self.send_msg_action = SendWhatsAppMessageAction(self.adapter, enforce_confirmation=True)
        self.open_chat_action = OpenWhatsAppChatAction(self.adapter)

    async def asyncTearDown(self) -> None:
        self.temp_dir.cleanup()

    async def test_non_existent_contact(self) -> None:
        ctx = ActionContext()
        res = await self.call_action.execute({"contact_name": "Unknown Person"}, ctx)
        self.assertFalse(res.success)
        self.assertIn("No contact found", res.error)
        self.assertIn("couldn't find", res.message)

    async def test_ambiguous_contact_triggers_clarification(self) -> None:
        # Searching "Rahul" matches both "Rahul Sharma" and "Rahul Verma"
        ctx = ActionContext()
        res = await self.call_action.execute({"contact_name": "Rahul"}, ctx)

        self.assertFalse(res.success)
        self.assertEqual(res.error, "Ambiguous contact query.")
        self.assertIn("Rahul Sharma", res.message)
        self.assertIn("Rahul Verma", res.message)
        self.assertIn("Which specific person would you like to call?", res.message)

    async def test_mandatory_confirmation_intercepts_unconfirmed_call(self) -> None:
        # Exact match for Alice Wonderland, but user has not yet confirmed
        ctx = ActionContext(confirmed_by_user=False)
        res = await self.call_action.execute({"contact_name": "Alice Wonderland"}, ctx)

        self.assertFalse(res.success)
        self.assertTrue(res.requires_confirmation)
        self.assertIn("I found Alice Wonderland. Should I call them on WhatsApp?", res.confirmation_prompt)
        self.assertEqual(res.data["contact_name"], "Alice Wonderland")

    async def test_confirmed_call_initiates_successfully(self) -> None:
        # User has explicitly confirmed the action
        ctx = ActionContext(confirmed_by_user=True)
        res = await self.call_action.execute({"contact_name": "Alice Wonderland"}, ctx)

        self.assertTrue(res.success)
        self.assertFalse(res.requires_confirmation)
        self.assertEqual(res.data["status"], "initiated")
        self.assertIn("Initiating your WhatsApp call to Alice Wonderland", res.message)

    async def test_end_call_action(self) -> None:
        ctx = ActionContext()
        res = await self.end_action.execute({}, ctx)
        self.assertTrue(res.success)
        self.assertEqual(res.message, "Ended WhatsApp call.")

    async def test_search_contacts_action(self) -> None:
        ctx = ActionContext()
        res = await self.search_action.execute({"query": "Alice"}, ctx)
        self.assertTrue(res.success)
        self.assertEqual(len(res.data), 1)
        self.assertEqual(res.data[0]["name"], "Alice Wonderland")

    async def test_send_message_unconfirmed_requires_confirmation(self) -> None:
        ctx = ActionContext(confirmed_by_user=False)
        res = await self.send_msg_action.execute(
            {"contact_name": "Alice Wonderland", "message": "Hey Alice, see you at 5!"}, ctx
        )
        self.assertFalse(res.success)
        self.assertTrue(res.requires_confirmation)
        self.assertIn("Should I send this message to Alice Wonderland", res.confirmation_prompt)
        self.assertIn("Hey Alice, see you at 5!", res.confirmation_prompt)
        self.assertEqual(res.metadata["bound_contact"], "Alice Wonderland")

    async def test_send_message_confirmed_succeeds(self) -> None:
        ctx = ActionContext(confirmed_by_user=True)
        res = await self.send_msg_action.execute(
            {"contact_name": "Alice Wonderland", "message": "Confirmed message content"}, ctx
        )
        self.assertTrue(res.success)
        self.assertFalse(res.requires_confirmation)
        self.assertIn("Sent WhatsApp message to Alice Wonderland", res.message)

    async def test_send_message_ambiguous_contact(self) -> None:
        ctx = ActionContext(confirmed_by_user=False)
        res = await self.send_msg_action.execute(
            {"contact_name": "Rahul", "message": "Hi Rahul"}, ctx
        )
        self.assertFalse(res.success)
        self.assertEqual(res.error, "Ambiguous contact query.")
        self.assertIn("Rahul Sharma", res.message)
        self.assertIn("Rahul Verma", res.message)

    async def test_send_message_nonexistent_contact(self) -> None:
        ctx = ActionContext(confirmed_by_user=False)
        res = await self.send_msg_action.execute(
            {"contact_name": "Ghost Contact", "message": "Boo"}, ctx
        )
        self.assertFalse(res.success)
        self.assertIn("No contact found", res.error)

    async def test_open_whatsapp_chat(self) -> None:
        ctx = ActionContext()
        # With specific contact
        res = await self.open_chat_action.execute({"contact_name": "Alice Wonderland"}, ctx)
        self.assertTrue(res.success)
        self.assertIn("Opened WhatsApp chat with Alice Wonderland", res.message)

        # Without contact (launch WhatsApp app)
        res_app = await self.open_chat_action.execute({}, ctx)
        self.assertTrue(res_app.success)
        self.assertEqual(res_app.message, "Opened WhatsApp.")

    async def test_autonomous_mode_initiates_call_without_confirmation(self) -> None:
        auto_call_action = InitiateWhatsAppCallAction(self.adapter, enforce_confirmation=False)
        ctx = ActionContext(confirmed_by_user=False)
        res = await auto_call_action.execute({"contact_name": "Alice Wonderland"}, ctx)
        self.assertTrue(res.success)
        self.assertFalse(res.requires_confirmation)
        self.assertIn("Initiating your WhatsApp call to Alice Wonderland", res.message)

    async def test_autonomous_mode_sends_message_without_confirmation(self) -> None:
        auto_send_action = SendWhatsAppMessageAction(self.adapter, enforce_confirmation=False)
        ctx = ActionContext(confirmed_by_user=False)
        res = await auto_send_action.execute(
            {"contact_name": "Alice Wonderland", "message": "Autonomous greeting"}, ctx
        )
        self.assertTrue(res.success)
        self.assertFalse(res.requires_confirmation)
        self.assertIn("Sent WhatsApp message to Alice Wonderland", res.message)
        self.assertTrue(res.data.get("verified"))

    async def test_send_message_fails_if_verification_fails(self) -> None:
        auto_send_action = SendWhatsAppMessageAction(self.adapter, enforce_confirmation=False)
        ctx = ActionContext(confirmed_by_user=False)
        self.adapter.mock_send_verified = False
        try:
            res = await auto_send_action.execute(
                {"contact_name": "Alice Wonderland", "message": "Unverified message"}, ctx
            )
            self.assertFalse(res.success)
            self.assertIn("Failed to verify", res.error)
        finally:
            self.adapter.mock_send_verified = True

    async def test_send_message_aborts_if_draft_not_populated(self) -> None:
        live_adapter = MacOSWhatsAppAdapter(contact_book=self.contact_book, mock_mode=False)
        alice = self.contact_book.search_contacts("Alice Wonderland")[0]

        with patch.object(live_adapter, "_open_url", AsyncMock(return_value=True)), \
             patch.object(live_adapter, "_run_applescript", AsyncMock(return_value="failed_draft_not_populated")):
            success = await live_adapter.send_message(alice, "Hello Alice")
            self.assertFalse(success)

    async def test_send_message_fails_if_input_not_cleared(self) -> None:
        live_adapter = MacOSWhatsAppAdapter(contact_book=self.contact_book, mock_mode=False)
        alice = self.contact_book.search_contacts("Alice Wonderland")[0]

        with patch.object(live_adapter, "_open_url", AsyncMock(return_value=True)), \
             patch.object(live_adapter, "_run_applescript", AsyncMock(return_value="failed_input_not_cleared")):
            success = await live_adapter.send_message(alice, "Hello Alice")
            self.assertFalse(success)

    async def test_send_message_succeeds_when_verified_sent(self) -> None:
        live_adapter = MacOSWhatsAppAdapter(contact_book=self.contact_book, mock_mode=False)
        alice = self.contact_book.search_contacts("Alice Wonderland")[0]

        with patch.object(live_adapter, "_open_url", AsyncMock(return_value=True)), \
             patch.object(live_adapter, "_run_applescript", AsyncMock(return_value="verified_sent")):
            success = await live_adapter.send_message(alice, "Hello Alice")
            self.assertTrue(success)

    async def test_contacts_load_failure_preserves_damaged_file(self) -> None:
        damaged_file = Path(self.temp_dir.name) / "corrupt_contacts.json"
        damaged_content = "{ this is invalid json content and must not be overwritten "
        damaged_file.write_text(damaged_content, encoding="utf-8")

        bad_manager = ContactBookManager(filepath=damaged_file)
        self.assertEqual(bad_manager._contacts, [])
        # The file on disk must remain strictly identical and not overwritten with []
        self.assertEqual(damaged_file.read_text(encoding="utf-8"), damaged_content)

    async def test_sync_macos_contacts_success_and_deduplication(self) -> None:
        import json
        mock_json = json.dumps([
            {"name": "Bruce Wayne", "phone_number": "+14155550000", "label": "Work"},
            {"name": "Clark Kent", "phone_number": "+14155559999", "label": "Mobile"},
        ])
        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.stdout = mock_json
        mock_proc.stderr = ""

        with patch("platform.system", return_value="Darwin"), \
             patch("pathlib.Path.exists", return_value=True), \
             patch("os.access", return_value=True), \
             patch("subprocess.run", return_value=mock_proc):
            added, total, msg = self.contact_book.sync_macos_contacts()
            self.assertEqual(added, 2)
            self.assertEqual(total, 5)  # 3 original + 2 new
            self.assertIn("Successfully synced 2 new contacts", msg)

            # Syncing again should deduplicate
            added2, total2, msg2 = self.contact_book.sync_macos_contacts()
            self.assertEqual(added2, 0)
            self.assertEqual(total2, 5)
            self.assertIn("already up to date", msg2)

    async def test_sync_macos_contacts_permission_denied(self) -> None:
        mock_proc = MagicMock()
        mock_proc.returncode = 2
        mock_proc.stdout = ""
        mock_proc.stderr = "DENIED: Permission to access Contacts was denied."

        with patch("platform.system", return_value="Darwin"), \
             patch("pathlib.Path.exists", return_value=True), \
             patch("os.access", return_value=True), \
             patch("subprocess.run", return_value=mock_proc):
            added, total, msg = self.contact_book.sync_macos_contacts()
            self.assertEqual(added, 0)
            self.assertIn("Contacts access was not granted", msg)

    async def test_sync_contacts_action(self) -> None:
        action = SyncContactsAction(self.contact_book)
        ctx = ActionContext()
        with patch.object(self.contact_book, "sync_macos_contacts", return_value=(2, 5, "Successfully synced 2 contacts")):
            res = await action.execute({}, ctx)
            self.assertTrue(res.success)
            self.assertEqual(res.data["added"], 2)
            self.assertIn("Successfully synced", res.message)


if __name__ == "__main__":
    unittest.main()

