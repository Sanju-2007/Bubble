"""macOS WhatsApp automation adapter using UI Automation and URL schemes."""

from __future__ import annotations

import asyncio
import os
import platform
import re
import urllib.parse
from typing import Optional

from prixy.core.logging import get_logger
from prixy.integrations.whatsapp.base import CallStatus, Contact, WhatsAppAdapter
from prixy.integrations.whatsapp.contacts import ContactBookManager

logger = get_logger("integrations.whatsapp.macos")


class MacOSWhatsAppAdapter(WhatsAppAdapter):
    """Controls WhatsApp Desktop on macOS with UI Automation and URI schemes."""

    def __init__(
        self,
        contact_book: Optional[ContactBookManager] = None,
        mock_mode: bool = False,
    ) -> None:
        self.mock_mode = mock_mode or platform.system() != "Darwin"
        self.contact_book = contact_book or ContactBookManager()
        self._current_call_status: CallStatus = CallStatus.IDLE
        self._active_contact: Optional[Contact] = None
        self.mock_send_verified: bool = True

        if self.mock_mode:
            logger.info("MacOSWhatsAppAdapter operating in safe mock mode (no real calls placed).")

    async def is_app_installed(self) -> bool:
        """Check for presence of WhatsApp.app on macOS."""
        if self.mock_mode:
            return True

        standard_paths = [
            "/Applications/WhatsApp.app",
            os.path.expanduser("~/Applications/WhatsApp.app"),
        ]
        return any(os.path.exists(p) for p in standard_paths)

    async def resolve_contact(self, query: str) -> list[Contact]:
        """Resolve spoken name to one or more matched contacts."""
        return self.contact_book.search_contacts(query)

    async def _run_applescript(self, script: str) -> str:
        """Execute an AppleScript string asynchronously."""
        try:
            proc = await asyncio.create_subprocess_exec(
                "osascript",
                "-e",
                script,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=8.0)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.communicate()
                logger.warning("WhatsApp AppleScript timed out after 8 seconds.")
                return ""
            if proc.returncode != 0:
                logger.warning(f"AppleScript WhatsApp warning: {stderr.decode('utf-8').strip()}")
                return ""
            return stdout.decode("utf-8").strip()
        except Exception as e:
            logger.error(f"Failed to execute WhatsApp AppleScript: {e}")
            return ""

    async def _open_url(self, *args: str) -> bool:
        """Run macOS `open` with a deadline and reap the child on timeout."""
        proc = await asyncio.create_subprocess_exec("open", *args)
        try:
            await asyncio.wait_for(proc.wait(), timeout=8.0)
        except asyncio.TimeoutError:
            if proc.returncode is None:
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
                await proc.wait()
            logger.warning("macOS open command timed out after 8 seconds.")
            return False
        return proc.returncode == 0

    async def initiate_call(self, contact: Contact) -> bool:
        """Initiate WhatsApp voice call to a verified contact."""
        logger.info(f"Initiating WhatsApp call to: {contact.display_name()}")
        self._current_call_status = CallStatus.INITIATING
        self._active_contact = contact

        if self.mock_mode:
            # Safe mock execution for development and automated testing
            await asyncio.sleep(0.05)
            self._current_call_status = CallStatus.IN_CALL
            logger.info(f"[MOCK] WhatsApp call successfully initiated to {contact.name}.")
            return True

        phone = re.sub(r"\D", "", contact.phone_number or "")
        if not 7 <= len(phone) <= 15:
            self._current_call_status = CallStatus.FAILED
            logger.warning("Cannot place WhatsApp call: contact has no valid phone number.")
            return False

        # Open only the resolved contact's chat before attempting the call.
        url = f"whatsapp://send?phone={phone}"
        try:
            if not await self._open_url(url):
                self._current_call_status = CallStatus.FAILED
                return False
            await asyncio.sleep(1.0)  # Allow UI to open and render chat
        except Exception as e:
            logger.error(f"Failed to launch WhatsApp URL scheme: {e}")
            self._current_call_status = CallStatus.FAILED
            return False

        # 2. Trigger voice call button via macOS Accessibility UI automation
        applescript = """
        tell application "System Events"
            tell process "WhatsApp"
                set frontmost to true
                delay 0.5
                try
                    -- Search for audio call button in chat header
                    set callButton to (first button whose description contains "Audio Call" or description contains "Voice Call" or name contains "Audio Call")
                    click callButton
                    return "ok"
                on error
                    -- Fallback: Attempt menu bar shortcut
                    try
                        click menu item "Voice Call" of menu "Chat" of menu bar 1
                        return "ok"
                    on error
                        return "button_not_found"
                    end try
                end try
            end tell
        end tell
        """
        result = await self._run_applescript(applescript)
        if result == "ok":
            self._current_call_status = CallStatus.IN_CALL
            logger.info("WhatsApp voice call initiated via UI automation.")
            return True
        logger.warning("Could not verify that WhatsApp started the voice call.")
        self._current_call_status = CallStatus.FAILED
        return False

    async def end_call(self) -> bool:
        """Terminate the active voice call."""
        logger.info("Terminating WhatsApp voice call.")

        if self.mock_mode:
            self._current_call_status = CallStatus.ENDED
            self._active_contact = None
            return True

        applescript = """
        tell application "System Events"
            tell process "WhatsApp"
                try
                    set endButton to (first button whose description contains "End Call" or name contains "End Call")
                    click endButton
                    return "ok"
                on error
                    return "fail"
                end try
            end tell
        end tell
        """
        success = await self._run_applescript(applescript) == "ok"
        self._current_call_status = CallStatus.ENDED if success else CallStatus.FAILED
        if success:
            self._active_contact = None
        return success

    async def open_chat(self, contact: Contact) -> bool:
        """Open WhatsApp chat with a contact."""
        logger.info(f"Opening WhatsApp chat with: {contact.display_name()}")
        if self.mock_mode:
            logger.info(f"[MOCK] WhatsApp chat opened for {contact.name}.")
            return True

        phone = re.sub(r"\D", "", contact.phone_number or "")
        if not 7 <= len(phone) <= 15:
            return False

        url = f"whatsapp://send?phone={phone}"
        try:
            return await self._open_url(url)
        except Exception as e:
            logger.error(f"Failed to open WhatsApp chat: {e}")
            return False

    async def send_message(self, contact: Contact, message: str) -> bool:
        """Send a WhatsApp text message to a contact and verify delivery in UI."""
        logger.info(f"Sending WhatsApp message to {contact.display_name()} ({len(message)} characters).")
        if self.mock_mode:
            if not getattr(self, "mock_send_verified", True):
                logger.warning(f"[MOCK] WhatsApp send verification failed for {contact.name}.")
                return False
            logger.info(f"[MOCK] WhatsApp message verified and sent to {contact.name}.")
            return True

        phone = re.sub(r"\D", "", contact.phone_number or "")
        if not 7 <= len(phone) <= 15:
            return False

        encoded_text = urllib.parse.quote(message)
        url = f"whatsapp://send?phone={phone}&text={encoded_text}"
        safe_msg_sample = (
            message.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").strip()[:40]
        )

        try:
            # 1. Open WhatsApp chat with pre-populated text
            if not await self._open_url(url):
                return False
            await asyncio.sleep(0.8)  # Allow UI to open and populate message

            # 2. Press Return to send the message and verify the chat state
            applescript = f"""
            tell application "System Events"
                tell process "WhatsApp"
                    set frontmost to true
                    delay 0.3
                    key code 36 -- Return key
                    delay 0.5

                    -- Verification: Check that message appears in chat or input field was affirmatively cleared
                    try
                        set currentDraft to ""
                        set foundActiveField to false
                        try
                            set activeField to (first text area whose focused is true)
                            set currentDraft to value of activeField as text
                            set foundActiveField to true
                        on error
                            try
                                set activeField to (first text field whose focused is true)
                                set currentDraft to value of activeField as text
                                set foundActiveField to true
                            end try
                        end try

                        -- If draft is still in the active input box, Return failed to dispatch
                        if foundActiveField and currentDraft is not "" and currentDraft is not "missing value" and currentDraft contains "{safe_msg_sample}" then
                            return "failed_input_not_cleared"
                        end if

                        -- Check if the message appears in window UI elements
                        set matchingElements to (every UI element of window 1 whose value contains "{safe_msg_sample}" or description contains "{safe_msg_sample}" or name contains "{safe_msg_sample}")
                        if (count of matchingElements) > 0 then
                            return "verified_sent"
                        end if

                        -- If we found an active input field and it was affirmatively cleared
                        if foundActiveField and (currentDraft is "" or currentDraft is "missing value") then
                            return "verified_sent"
                        end if

                        return "unverified"
                    on error
                        -- Treat inaccessible or ambiguous UI state as unverified (fail closed)
                        return "unverified"
                    end try
                    return "unverified"
                end tell
            end tell
            """
            result = await self._run_applescript(applescript)
            if result == "verified_sent":
                logger.info(f"Verified WhatsApp message dispatched to {contact.name}.")
                return True
            logger.warning(
                f"WhatsApp message send could not be verified (result={result!r}). Not reporting success."
            )
            return False
        except Exception as e:
            logger.error(f"Failed to send WhatsApp message: {e}")
            return False

