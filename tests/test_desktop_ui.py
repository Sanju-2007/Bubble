"""Tests for Phase 8 — Desktop UI components.

These tests run completely headless (no real display needed).
PySide6 presence is detected at import time:
  • If installed  → tests run against real widget classes
  • If missing    → tests are skipped automatically

We NEVER open a real window or launch a QApplication in CI.
Instead we use QApplication(sys.argv + ['--platform', 'offscreen'])
which runs the entire Qt event loop without any display.
"""

from __future__ import annotations

import sys
import unittest

HAS_PYSIDE = False
try:
    from PySide6.QtWidgets import QApplication
    HAS_PYSIDE = True
except ImportError:
    pass


def _get_or_create_app():
    """Return existing QApplication or create a headless offscreen one."""
    app = QApplication.instance()
    if app is None:
        app = QApplication([sys.argv[0], "-platform", "offscreen"])
    return app


@unittest.skipUnless(HAS_PYSIDE, "PySide6 not installed — skipping desktop UI tests")
class TestVoiceOrbWidget(unittest.TestCase):
    """VoiceOrbWidget state transitions and paint guard."""

    def setUp(self):
        self.app = _get_or_create_app()
        self.orbs = []

    def tearDown(self):
        for orb in self.orbs:
            if hasattr(orb, "_timer") and orb._timer.isActive():
                orb._timer.stop()
        self.orbs.clear()
        if self.app:
            self.app.processEvents()

    def _create_orb(self):
        from prixy.desktop.widgets.orb import VoiceOrbWidget
        orb = VoiceOrbWidget()
        self.orbs.append(orb)
        return orb

    def test_import(self):
        from prixy.desktop.widgets.orb import VoiceOrbWidget
        self.assertTrue(callable(VoiceOrbWidget))

    def test_initial_state_is_idle(self):
        orb = self._create_orb()
        self.assertEqual(orb.state, "idle")

    def test_set_state_listening(self):
        orb = self._create_orb()
        orb.set_state("listening")
        self.assertEqual(orb.state, "listening")

    def test_set_state_thinking(self):
        orb = self._create_orb()
        orb.set_state("thinking")
        self.assertEqual(orb.state, "thinking")

    def test_set_state_speaking(self):
        orb = self._create_orb()
        orb.set_state("speaking")
        self.assertEqual(orb.state, "speaking")

    def test_set_state_error(self):
        orb = self._create_orb()
        orb.set_state("error")
        self.assertEqual(orb.state, "error")


@unittest.skipUnless(HAS_PYSIDE, "PySide6 not installed — skipping desktop UI tests")
class TestTheme(unittest.TestCase):
    """Verify theme module exports expected color constants."""

    def test_colors_are_strings(self):
        from prixy.desktop.styles.theme import (
            ACCENT_CYAN,
            ACCENT_GREEN,
            ACCENT_PURPLE,
            ACCENT_RED,
            BG_DARK,
            TEXT_PRIMARY,
        )
        for name, val in [
            ("ACCENT_CYAN", ACCENT_CYAN),
            ("ACCENT_GREEN", ACCENT_GREEN),
            ("ACCENT_PURPLE", ACCENT_PURPLE),
            ("ACCENT_RED", ACCENT_RED),
            ("BG_DARK", BG_DARK),
            ("TEXT_PRIMARY", TEXT_PRIMARY),
        ]:
            self.assertIsInstance(val, str, msg=f"{name} should be a string")
            self.assertTrue(val.startswith("#"), msg=f"{name} should be a hex colour")

    def test_qss_string_exists(self):
        from prixy.desktop.styles.theme import QSS_MAIN_WINDOW
        self.assertIsInstance(QSS_MAIN_WINDOW, str)
        self.assertIn("QMainWindow", QSS_MAIN_WINDOW)


@unittest.skipUnless(HAS_PYSIDE, "PySide6 not installed — skipping desktop UI tests")
class TestConfirmationDialog(unittest.TestCase):
    """ConfirmationDialog cancellation via public API (no real user click)."""

    def setUp(self):
        self.app = _get_or_create_app()
        self.dialogs = []

    def tearDown(self):
        for dlg in self.dialogs:
            dlg._stop_timer()
        self.dialogs.clear()
        if self.app:
            self.app.processEvents()

    def _create_dialog(self, action_id: str, contact_name: str, description: str):
        from prixy.desktop.widgets.confirmation_dialog import ConfirmationDialog
        dlg = ConfirmationDialog(
            action_id=action_id,
            contact_name=contact_name,
            description=description,
        )
        self.dialogs.append(dlg)
        return dlg

    def test_dialog_instantiates(self):
        dlg = self._create_dialog(
            action_id="initiate_whatsapp_call",
            contact_name="Test Contact",
            description="Call Test Contact on WhatsApp?",
        )
        self.assertIsNotNone(dlg)
        # Window title should be set
        self.assertIn("Prixy", dlg.windowTitle())

    def test_cancel_emits_event(self):
        """Calling _on_cancel() should publish ACTION_CANCELLED on the event bus."""
        from prixy.core.event_bus import EventType, get_event_bus

        received = []
        bus = get_event_bus()
        bus.subscribe(EventType.ACTION_CANCELLED, lambda e: received.append(e))

        dlg = self._create_dialog(
            action_id="test_action",
            contact_name="Alice",
            description="Call Alice?",
        )
        # Directly invoke cancel handler (simulates user clicking Cancel)
        dlg._on_cancel()

        self.assertEqual(len(received), 1)
        self.assertEqual(received[0].payload["action_id"], "test_action")

    def test_confirm_emits_event(self):
        """Calling _on_confirm() should publish ACTION_CONFIRMED on the event bus."""
        from prixy.core.event_bus import EventType, get_event_bus

        received = []
        bus = get_event_bus()
        bus.subscribe(EventType.ACTION_CONFIRMED, lambda e: received.append(e))

        dlg = self._create_dialog(
            action_id="initiate_whatsapp_call",
            contact_name="Bob",
            description="Call Bob on WhatsApp?",
        )
        dlg._on_confirm()

        self.assertEqual(len(received), 1)
        self.assertEqual(received[0].payload["contact"], "Bob")


@unittest.skipUnless(HAS_PYSIDE, "PySide6 not installed — skipping desktop UI tests")
class TestSystemTrayPixmap(unittest.TestCase):
    """Verify the tray icon pixmap can be generated without errors."""

    def setUp(self):
        self.app = _get_or_create_app()

    def test_make_tray_pixmap(self):
        from prixy.desktop.system_tray import _make_tray_pixmap
        from PySide6.QtGui import QPixmap
        pix = _make_tray_pixmap(32)
        self.assertIsInstance(pix, QPixmap)
        self.assertEqual(pix.width(), 32)
        self.assertEqual(pix.height(), 32)


@unittest.skipUnless(HAS_PYSIDE, "PySide6 not installed — skipping desktop UI tests")
class TestSettingsPanel(unittest.TestCase):
    """SettingsPanel smoke test — verify it instantiates without error."""

    def setUp(self):
        self.app = _get_or_create_app()
        self.panels = []

    def tearDown(self):
        self.panels.clear()
        if self.app:
            self.app.processEvents()

    def _create_panel(self):
        from prixy.desktop.settings_panel import SettingsPanel
        panel = SettingsPanel()
        self.panels.append(panel)
        return panel

    def test_panel_instantiates(self):
        panel = self._create_panel()
        self.assertIsNotNone(panel)
        self.assertIn("Settings", panel.windowTitle())

    def test_model_combo_has_options(self):
        panel = self._create_panel()
        self.assertGreater(panel._model_combo.count(), 0)

    def test_voice_combo_has_options(self):
        panel = self._create_panel()
        self.assertGreater(panel._voice_combo.count(), 0)

    def test_settings_save_shows_warning_on_os_error(self):
        from unittest.mock import patch, MagicMock
        from pathlib import Path
        panel = self._create_panel()
        with patch.object(Path, "write_text", side_effect=OSError("Read-only filesystem")), \
             patch("PySide6.QtWidgets.QMessageBox.warning") as mock_warn:
            panel._save()
            mock_warn.assert_called_once()
            args, _ = mock_warn.call_args
            self.assertEqual(args[1], "Settings Save Warning")
            self.assertIn("Read-only filesystem", args[2])


@unittest.skipUnless(HAS_PYSIDE, "PySide6 not installed — skipping desktop UI tests")
class TestSystemTray(unittest.TestCase):
    """Test PrixySystemTray mute, window toggle, and menu behavior."""

    def setUp(self):
        self.app = _get_or_create_app()

    def test_system_tray_toggle_mute_pauses_voice_pipeline(self):
        from unittest.mock import MagicMock
        from prixy.desktop.system_tray import PrixySystemTray
        from PySide6.QtWidgets import QMainWindow

        mock_window = QMainWindow()
        mock_pipeline = MagicMock()
        mock_app_core = MagicMock()
        mock_app_core.voice_pipeline = mock_pipeline

        tray = PrixySystemTray(main_window=mock_window, app_core=mock_app_core)

        # Mute
        tray._toggle_mute(True)
        self.assertTrue(tray._muted)
        mock_pipeline.pause_wake_word.assert_called_once()

        # Unmute
        tray._toggle_mute(False)
        self.assertFalse(tray._muted)
        mock_pipeline.resume_wake_word.assert_called_once()

    def test_system_tray_toggle_window(self):
        from unittest.mock import MagicMock
        from prixy.desktop.system_tray import PrixySystemTray
        from PySide6.QtWidgets import QMainWindow

        mock_window = QMainWindow()
        mock_window.show = MagicMock()
        mock_window.hide = MagicMock()
        mock_window.isVisible = MagicMock(return_value=False)

        tray = PrixySystemTray(main_window=mock_window)
        tray._toggle_window()
        mock_window.show.assert_called_once()

        mock_window.isVisible.return_value = True
        tray._toggle_window()
        mock_window.hide.assert_called_once()


@unittest.skipUnless(HAS_PYSIDE, "PySide6 not installed — skipping desktop UI tests")
class TestMainWindowLifecycle(unittest.TestCase):
    """Test PrixyMainWindow event subscription lifecycle and cleanup."""

    def setUp(self):
        self.app = _get_or_create_app()
        self.windows = []

    def tearDown(self):
        for w in self.windows:
            w.unsubscribe_event_listeners()
            w.close()
        self.windows.clear()
        if self.app:
            self.app.processEvents()

    def test_main_window_unsubscribe_event_listeners_on_close(self):
        from prixy.core.event_bus import get_event_bus
        from prixy.desktop.main_window import PrixyMainWindow

        bus = get_event_bus()
        window = PrixyMainWindow(app_core=None)
        self.windows.append(window)

        # Assert subscriptions were registered
        self.assertGreater(len(window._subscriptions), 0)
        registered_types = [evt_type for evt_type, _ in window._subscriptions]

        # Call unsubscribe
        window.unsubscribe_event_listeners()
        self.assertEqual(len(window._subscriptions), 0)


if __name__ == "__main__":
    unittest.main()

