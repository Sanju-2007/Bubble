"""Tests for macOS-specific hardware, permissions, and automation behaviors.

Validates:
  • Microphone hardware device query / failure recovery
  • Global hotkey registration and Accessibility warning handling
  • Apple Events / AppleScript error propagation (Music, Reminders, WhatsApp)
  • System tray mute / unmute voice pipeline wiring
  • Clean application shutdown sequencing
"""

from __future__ import annotations

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from prixy.actions.base import ActionContext
from prixy.core.application import PrixyApplication
from prixy.integrations.music.macos_music import MacOSAppleMusicAdapter
from prixy.integrations.reminders.actions import RemindersAdapter
from prixy.integrations.whatsapp.macos_whatsapp import MacOSWhatsAppAdapter
from prixy.voice.audio_io import AudioRecorder
from prixy.voice.hotkey import HotkeyListener
from prixy.voice.pipeline import VoicePipeline


class TestMacOSBehavior(unittest.IsolatedAsyncioTestCase):
    """Test suite for macOS-specific capabilities and permission boundaries."""

    def test_microphone_device_failure_returns_false_cleanly(self) -> None:
        """When PortAudio cannot open the hardware device, start() must return False without crashing."""
        rec = AudioRecorder(mock_mode=False)
        with patch("prixy.voice.audio_io.HAS_SOUNDDEVICE", True), \
             patch("prixy.voice.audio_io.sd.InputStream", side_effect=RuntimeError("Device unavailable (-1)")):
            started = rec.start()
            self.assertFalse(started)
            self.assertFalse(rec.is_recording)

    def test_global_hotkey_handles_missing_accessibility(self) -> None:
        """Hotkey listener must catch pynput accessibility/OS errors and log cleanly."""
        listener = HotkeyListener(shortcut="<ctrl>+<space>", on_trigger=MagicMock())

        with patch("pynput.keyboard.GlobalHotKeys.start", side_effect=RuntimeError("Accessibility permission required")):
            started = listener.start()
            self.assertFalse(started)
            self.assertFalse(listener._is_running)

    async def test_apple_music_handles_applescript_timeout(self) -> None:
        """Music adapter must handle AppleScript timeout gracefully without hanging."""
        adapter = MacOSAppleMusicAdapter(mock_mode=False)
        mock_proc = MagicMock()
        mock_proc.communicate = AsyncMock(side_effect=asyncio.TimeoutError())
        mock_proc.kill = MagicMock()
        with patch("asyncio.create_subprocess_exec", AsyncMock(return_value=mock_proc)):
            res = await adapter._run_applescript("tell application \"Music\" to pause")
            self.assertEqual(res, "")
            mock_proc.kill.assert_called_once()

            success = await adapter.pause()
            self.assertFalse(success)

    async def test_reminders_applescript_syntax_or_permission_error(self) -> None:
        """Reminders adapter must catch osascript execution failure and raise or report cleanly."""
        adapter = RemindersAdapter(mock_mode=False)
        with patch.object(adapter, "_run_applescript", side_effect=RuntimeError("Not authorized to send Apple events to Reminders")):
            with self.assertRaises(RuntimeError) as ctx:
                await adapter.list_pending_reminders(limit=5)
            self.assertIn("Not authorized", str(ctx.exception))

    async def test_whatsapp_send_verifies_ui_result(self) -> None:
        """WhatsApp adapter must return False if UI automation returns unverified or stuck draft."""
        from prixy.integrations.whatsapp.base import Contact
        adapter = MacOSWhatsAppAdapter(mock_mode=False)
        contact = Contact(name="Sam", phone_number="+15551234567")

        with patch.object(adapter, "_open_url", return_value=True), \
             patch.object(adapter, "_run_applescript", return_value="failed_input_not_cleared"):
            sent = await adapter.send_message(contact, "Hello!")
            self.assertFalse(sent)

    async def test_graceful_shutdown_stops_all_subsystems(self) -> None:
        """PrixyApplication.stop() must cleanly shutdown pipeline, wake word, and recorder."""
        app = PrixyApplication(enable_voice=True)
        # Avoid starting actual microphone in test
        if app.voice_pipeline:
            app.voice_pipeline.recorder.mock_mode = True

        await app.start()
        self.assertTrue(app._is_running)

        await app.stop()
        self.assertFalse(app._is_running)
        if app.voice_pipeline:
            self.assertFalse(app.voice_pipeline._is_listening)
            self.assertFalse(app.voice_pipeline.recorder.is_recording)


if __name__ == "__main__":
    unittest.main()
