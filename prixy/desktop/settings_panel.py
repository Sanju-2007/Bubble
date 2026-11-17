"""Settings Panel dialog for Prixy.

Allows the user to configure:
  ┌─ AI Settings ───────────────────────────────────────────────────────┐
  │  OpenAI API Key  (stored in macOS Keychain via keyring)             │
  │  Chat model      (gpt-4o / gpt-4o-mini)                            │
  └─────────────────────────────────────────────────────────────────────┘
  ┌─ Voice Settings ────────────────────────────────────────────────────┐
  │  TTS Voice       (alloy / echo / fable / onyx / nova / shimmer)    │
  │  Speech Rate     (slow / normal / fast)                             │
  │  Wake Word       (Enable / Disable toggle)                          │
  └─────────────────────────────────────────────────────────────────────┘
  ┌─ Memory Settings ───────────────────────────────────────────────────┐
  │  Enable long-term memory  (toggle)                                  │
  └─────────────────────────────────────────────────────────────────────┘

Changes are applied immediately on "Save" and persisted to .env / keyring.
"""

from __future__ import annotations

from typing import Optional

try:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (
        QCheckBox,
        QComboBox,
        QDialog,
        QFormLayout,
        QGroupBox,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QMessageBox,
        QPushButton,
        QScrollArea,
        QVBoxLayout,
        QWidget,
    )

    HAS_PYSIDE = True
except ImportError:  # pragma: no cover
    HAS_PYSIDE = False

    class QDialog:  # type: ignore
        pass


from prixy.config.settings import SERVICE_NAME, get_settings
from prixy.core.logging import get_logger
from prixy.desktop.styles.theme import (
    ACCENT_CYAN,
    BG_CARD,
    BG_DARK,
    BORDER_SUBTLE,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
)

logger = get_logger("desktop.settings_panel")

_DIALOG_QSS = f"""
QDialog {{
    background-color: {BG_DARK};
}}
QGroupBox {{
    color: {TEXT_SECONDARY};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 10px;
    margin-top: 14px;
    padding-top: 10px;
    font-weight: 600;
    font-size: 12px;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
}}
QLabel {{
    color: {TEXT_PRIMARY};
    font-size: 13px;
}}
QLineEdit, QComboBox {{
    background-color: {BG_CARD};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 8px;
    padding: 6px 10px;
    font-size: 13px;
    min-width: 220px;
}}
QLineEdit:focus, QComboBox:focus {{
    border: 1px solid {ACCENT_CYAN};
}}
QCheckBox {{
    color: {TEXT_PRIMARY};
    font-size: 13px;
    spacing: 8px;
}}
QCheckBox::indicator {{
    width: 18px;
    height: 18px;
    border-radius: 4px;
    border: 1px solid {BORDER_SUBTLE};
    background-color: {BG_CARD};
}}
QCheckBox::indicator:checked {{
    background-color: {ACCENT_CYAN};
    border-color: {ACCENT_CYAN};
}}
"""


class DiagnosticsDialog(QDialog if HAS_PYSIDE else object):  # type: ignore
    """Live system diagnostics modal for permissions and integrations."""

    def __init__(self, parent=None) -> None:
        if not HAS_PYSIDE:  # pragma: no cover
            return
        super().__init__(parent)
        self.setWindowTitle("Prixy — System Diagnostics & Status")
        self.setModal(True)
        self.setMinimumWidth(440)
        self.setStyleSheet(_DIALOG_QSS)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        title = QLabel("🛡️  System & Integration Status")
        title.setStyleSheet("font-size: 16px; font-weight: 700; color: #F0F6FC;")
        layout.addWidget(title)

        status_box = QGroupBox("Live Component Health")
        status_layout = QVBoxLayout(status_box)
        status_layout.setSpacing(8)

        # 1. Microphone
        try:
            import sounddevice as sd
            dev = sd.query_devices(kind="input")
            name = dev.get("name", "Default") if isinstance(dev, dict) else "Available"
            mic_text = f"✅  Microphone: {name}"
        except Exception:
            mic_text = "⚠️  Microphone: Permission or device check needed"
        status_layout.addWidget(QLabel(mic_text))

        # 2. Hotkey
        status_layout.addWidget(QLabel("✅  Activation Hotkey: ⌘ + Shift + Space"))

        # 3. Speech Engine
        from prixy.voice.stt import MacOSSpeech_STT
        settings = get_settings()
        if MacOSSpeech_STT().is_available():
            speech_info = "✅  Speech Recognition: macOS On-Device Neural (100% Private)"
        elif settings.openai_api_key:
            speech_info = f"✅  Speech Recognition: Cloud Whisper ({settings.stt_model})"
        else:
            speech_info = "⚠️  Speech Recognition: Needs provider key or on-device compiler"
        status_layout.addWidget(QLabel(speech_info))

        # 4. AI Provider
        if settings.openai_api_key:
            provider_info = f"✅  AI Intelligence: Configured ({settings.openai_model_chat})"
        else:
            provider_info = "⚠️  AI Intelligence: No API Key configured (Set in Settings)"
        status_layout.addWidget(QLabel(provider_info))

        # 5. Apple Music
        import platform
        from pathlib import Path
        music_ready = platform.system() == "Darwin" and any(
            Path(p).exists() for p in ("/System/Applications/Music.app", "/Applications/Music.app")
        )
        status_layout.addWidget(QLabel(
            "✅  Apple Music: Installed & Automation Ready" if music_ready else "❌  Apple Music: Not detected"
        ))

        # 6. WhatsApp Desktop & Contacts
        wa_installed = platform.system() == "Darwin" and Path("/Applications/WhatsApp.app").exists()
        from prixy.integrations.whatsapp.contacts import ContactBookManager
        cb_mgr = ContactBookManager()
        contacts_count = len(cb_mgr.list_contacts())

        wa_row = QHBoxLayout()
        wa_label = QLabel(
            f"✅  WhatsApp Desktop: Installed ({contacts_count} contacts configured)"
            if wa_installed
            else "❌  WhatsApp Desktop: Not detected"
        )
        wa_row.addWidget(wa_label, stretch=1)

        sync_btn = QPushButton("Sync Contacts")
        sync_btn.setStyleSheet(f"background-color: {BG_CARD}; color: {ACCENT_CYAN}; border: 1px solid {BORDER_SUBTLE}; border-radius: 4px; padding: 3px 8px; font-size: 11px;")
        def _do_sync():
            added, total, msg = cb_mgr.sync_macos_contacts()
            wa_label.setText(f"✅  WhatsApp Desktop: Installed ({total} contacts configured)")
            QMessageBox.information(self, "Contacts Sync", msg)
        sync_btn.clicked.connect(_do_sync)
        wa_row.addWidget(sync_btn)
        status_layout.addLayout(wa_row)

        # 7. Reminders
        rem_ready = platform.system() == "Darwin" and any(
            Path(p).exists() for p in ("/System/Applications/Reminders.app", "/Applications/Reminders.app")
        )
        status_layout.addWidget(QLabel("✅  Apple Reminders: Ready" if rem_ready else "❌  Apple Reminders: Not detected"))

        layout.addWidget(status_box)

        ok_btn = QPushButton("Done")
        ok_btn.setStyleSheet(f"background-color: {ACCENT_CYAN}; color: #000; font-weight: 700; border-radius: 8px; padding: 8px;")
        ok_btn.clicked.connect(self.accept)
        layout.addWidget(ok_btn)


class MemoriesDialog(QDialog if HAS_PYSIDE else object):  # type: ignore
    """Inspect and manage stored memories and preferences."""

    def __init__(self, parent=None) -> None:
        if not HAS_PYSIDE:  # pragma: no cover
            return
        super().__init__(parent)
        self.setWindowTitle("Prixy — Manage Personal Memories")
        self.setModal(True)
        self.setMinimumWidth(440)
        self.setMinimumHeight(350)
        self.setStyleSheet(_DIALOG_QSS)

        from prixy.memory.storage import MemoryStorage
        self.storage = MemoryStorage()

        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        title = QLabel("💾  Stored Facts & Preferences")
        title.setStyleSheet("font-size: 16px; font-weight: 700; color: #F0F6FC;")
        layout.addWidget(title)

        subtitle = QLabel("Prixy remembers details you share in conversation. You can inspect or delete them anytime.")
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet(f"font-size: 12px; color: {TEXT_MUTED};")
        layout.addWidget(subtitle)

        # Scroll Area for memories
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet(f"background-color: {BG_CARD}; border: 1px solid {BORDER_SUBTLE}; border-radius: 8px;")
        self.scroll_widget = QWidget()
        self.scroll_layout = QVBoxLayout(self.scroll_widget)
        self.scroll_layout.setSpacing(6)
        scroll.setWidget(self.scroll_widget)
        layout.addWidget(scroll)

        self._populate_memories()

        # Bottom row: Clear All and Close
        btn_row = QHBoxLayout()
        clear_btn = QPushButton("Clear All Memories")
        clear_btn.setStyleSheet("background-color: rgba(239, 68, 68, 0.2); color: #EF4444; border: 1px solid rgba(239, 68, 68, 0.4); border-radius: 6px; padding: 6px 12px;")
        clear_btn.clicked.connect(self._clear_all)

        close_btn = QPushButton("Done")
        close_btn.setStyleSheet(f"background-color: {ACCENT_CYAN}; color: #000; font-weight: 700; border-radius: 6px; padding: 6px 16px;")
        close_btn.clicked.connect(self.accept)

        btn_row.addWidget(clear_btn)
        btn_row.addStretch()
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

    def _populate_memories(self) -> None:
        # Clear existing rows
        while self.scroll_layout.count():
            item = self.scroll_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        memories = self.storage.get_all_memories()
        if not memories:
            empty_lbl = QLabel("No memories stored yet. Prixy saves facts when you say 'Remember that…'")
            empty_lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px; padding: 12px;")
            empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.scroll_layout.addWidget(empty_lbl)
            return

        for m in memories:
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(6, 4, 6, 4)

            text_lbl = QLabel(f"• {m['memory_text']}")
            text_lbl.setWordWrap(True)
            text_lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 12px;")

            del_btn = QPushButton("Delete")
            del_btn.setFixedSize(55, 24)
            del_btn.setStyleSheet("background-color: rgba(255, 255, 255, 0.08); color: #EF4444; border: none; border-radius: 4px; font-size: 11px;")
            mem_id = m["id"]
            del_btn.clicked.connect(lambda _, mid=mem_id: self._delete_item(mid))

            row_layout.addWidget(text_lbl, stretch=1)
            row_layout.addWidget(del_btn)
            self.scroll_layout.addWidget(row)

    def _delete_item(self, mem_id: int) -> None:
        self.storage.delete_memory(mem_id)
        self._populate_memories()

    def _clear_all(self) -> None:
        self.storage.clear_all_memories()
        self._populate_memories()


class SettingsPanel(QDialog):  # type: ignore
    """Modal settings dialog.

    Usage::

        panel = SettingsPanel(parent=main_window)
        panel.exec()
    """

    def __init__(self, parent=None) -> None:
        if not HAS_PYSIDE:  # pragma: no cover
            return
        super().__init__(parent)

        self._settings = get_settings()

        self.setWindowTitle("Prixy — Settings")
        self.setModal(True)
        self.setMinimumWidth(460)
        self.setStyleSheet(_DIALOG_QSS)

        self._build_ui()
        self._load_values()

    # ── Build ──────────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 16)
        root.setSpacing(14)

        # Title
        title = QLabel("⚙️   Settings")
        title.setStyleSheet("font-size: 18px; font-weight: 700; color: #F0F6FC;")
        root.addWidget(title)

        # ── AI Settings ────────────────────────────────────────────────────
        ai_group = QGroupBox("AI Provider & Model Settings")
        ai_form = QFormLayout(ai_group)
        ai_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        ai_form.setSpacing(10)

        self._provider_combo = QComboBox()
        self._provider_combo.addItems([
            "OpenAI (Official)",
            "Groq (Free Cloud - Llama 3.3)",
            "Ollama (Local Mac M2 - Free)",
            "Custom Base URL",
        ])
        self._provider_combo.currentIndexChanged.connect(self._on_provider_changed)

        self._base_url_input = QLineEdit()
        self._base_url_input.setPlaceholderText("https://api.openai.com/v1")

        self._api_key_input = QLineEdit()
        self._api_key_input.setPlaceholderText("sk-… or gsk_…")
        self._api_key_input.setEchoMode(QLineEdit.EchoMode.Password)

        show_key_btn = QPushButton("👁")
        show_key_btn.setFixedSize(30, 30)
        show_key_btn.setCheckable(True)
        show_key_btn.setStyleSheet(
            f"background: transparent; border: none; color: {TEXT_MUTED};"
        )
        show_key_btn.toggled.connect(
            lambda checked: self._api_key_input.setEchoMode(
                QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
            )
        )

        key_container = QWidget()
        key_row = QHBoxLayout(key_container)
        key_row.setContentsMargins(0, 0, 0, 0)
        key_row.addWidget(self._api_key_input)
        key_row.addWidget(show_key_btn)

        self._model_combo = QComboBox()
        self._model_combo.setEditable(True)
        self._model_combo.addItems(["gpt-4o-mini", "gpt-4o", "llama-3.3-70b-versatile", "llama3.2"])

        ai_form.addRow("AI Provider:", self._provider_combo)
        ai_form.addRow("Base URL:", self._base_url_input)
        ai_form.addRow("API Key:", key_container)
        ai_form.addRow("Model:", self._model_combo)
        root.addWidget(ai_group)

        # ── Voice Settings ─────────────────────────────────────────────────
        voice_group = QGroupBox("Voice Settings")
        voice_form = QFormLayout(voice_group)
        voice_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        voice_form.setSpacing(10)

        self._voice_combo = QComboBox()
        self._voice_combo.addItems(["alloy", "echo", "fable", "onyx", "nova", "shimmer"])

        self._wake_word_check = QCheckBox("Enable experimental ambient wake trigger")
        self._wake_word_check.setStyleSheet(
            f"color: {TEXT_PRIMARY}; font-size: 13px; padding: 2px 0;"
        )

        voice_form.addRow("TTS Voice:", self._voice_combo)
        voice_form.addRow("", self._wake_word_check)
        root.addWidget(voice_group)

        # ── User Profile ───────────────────────────────────────────────────
        profile_group = QGroupBox("User Profile & Personalization")
        profile_form = QFormLayout(profile_group)
        profile_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        profile_form.setSpacing(10)

        self._user_name_input = QLineEdit()
        self._user_name_input.setPlaceholderText("Sanju")

        self._user_details_input = QLineEdit()
        self._user_details_input.setPlaceholderText("Loves pop music, uses WhatsApp and Apple Music")

        profile_form.addRow("Your Name:", self._user_name_input)
        profile_form.addRow("Context/Notes:", self._user_details_input)
        root.addWidget(profile_group)

        # ── Memory Settings ────────────────────────────────────────────────
        mem_group = QGroupBox("Memory Settings")
        mem_layout = QVBoxLayout(mem_group)

        self._memory_check = QCheckBox("Enable long-term memory (stores preferences & facts)")
        mem_layout.addWidget(self._memory_check)

        mem_btn_row = QHBoxLayout()
        view_mem_btn = QPushButton("Manage Stored Memories…")
        view_mem_btn.setStyleSheet(f"background-color: {BG_CARD}; color: {TEXT_PRIMARY}; border: 1px solid {BORDER_SUBTLE}; border-radius: 6px; padding: 6px 12px; font-size: 12px;")
        view_mem_btn.clicked.connect(lambda: MemoriesDialog(self).exec())
        mem_btn_row.addWidget(view_mem_btn)
        mem_btn_row.addStretch()
        mem_layout.addLayout(mem_btn_row)

        mem_note = QLabel("ℹ️  Memories are stored locally in an SQLite database on your Mac. When memory is enabled, active preferences are included in prompts sent to your configured AI provider.")
        mem_note.setWordWrap(True)
        mem_note.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px; margin-top: 2px;")
        mem_layout.addWidget(mem_note)
        root.addWidget(mem_group)

        # ── System Diagnostics ─────────────────────────────────────────────
        diag_group = QGroupBox("System Health & Permissions")
        diag_layout = QHBoxLayout(diag_group)

        diag_desc = QLabel("Check live microphone access, hotkey, and integration status.")
        diag_desc.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px;")

        run_diag_btn = QPushButton("Run Live Diagnostics…")
        run_diag_btn.setStyleSheet(f"background-color: {BG_CARD}; color: {ACCENT_CYAN}; border: 1px solid {BORDER_SUBTLE}; border-radius: 6px; padding: 6px 12px; font-size: 12px; font-weight: 600;")
        run_diag_btn.clicked.connect(lambda: DiagnosticsDialog(self).exec())

        diag_layout.addWidget(diag_desc, stretch=1)
        diag_layout.addWidget(run_diag_btn)
        root.addWidget(diag_group)

        # ── Buttons ────────────────────────────────────────────────────────
        btn_row = QHBoxLayout()
        btn_row.addStretch()

        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        cancel_btn.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {BG_CARD};
                color: {TEXT_PRIMARY};
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 8px;
                padding: 8px 20px;
                font-size: 13px;
            }}
            QPushButton:hover {{ border-color: {ACCENT_CYAN}; }}
            """
        )

        save_btn = QPushButton("Save Settings")
        save_btn.setObjectName("PrimaryButton")
        save_btn.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {ACCENT_CYAN};
                color: #000;
                border: none;
                border-radius: 8px;
                padding: 8px 20px;
                font-size: 13px;
                font-weight: 700;
            }}
            QPushButton:hover {{ background-color: #33ECFF; }}
            """
        )
        save_btn.clicked.connect(self._save)

        btn_row.addWidget(cancel_btn)
        btn_row.addSpacing(8)
        btn_row.addWidget(save_btn)
        root.addLayout(btn_row)

    # ── Provider presets ───────────────────────────────────────────────────

    def _on_provider_changed(self, index: int) -> None:
        """Update Base URL and Model suggestions when the provider changes."""
        text = self._provider_combo.currentText()
        if "Groq" in text:
            self._base_url_input.setText("https://api.groq.com/openai/v1")
            self._base_url_input.setEnabled(False)
            self._api_key_input.setPlaceholderText("gsk_… (Get free from console.groq.com)")
            self._model_combo.clear()
            self._model_combo.addItems(["llama-3.3-70b-versatile", "llama-3.1-8b-instant"])
        elif "Ollama" in text:
            self._base_url_input.setText("http://localhost:11434/v1")
            self._base_url_input.setEnabled(False)
            self._api_key_input.setText("ollama")
            self._model_combo.clear()
            self._model_combo.addItems(["llama3.2", "mistral", "qwen2.5:7b"])
        elif "Custom" in text:
            self._base_url_input.setEnabled(True)
            self._base_url_input.setPlaceholderText("https://your-custom-endpoint/v1")
        else:  # OpenAI
            self._base_url_input.setText("")
            self._base_url_input.setEnabled(False)
            self._api_key_input.setPlaceholderText("sk-…")
            self._model_combo.clear()
            self._model_combo.addItems(["gpt-4o-mini", "gpt-4o", "gpt-4-turbo"])

    # ── Helpers ────────────────────────────────────────────────────────────

    def _load_values(self) -> None:
        """Populate fields from current settings."""
        # Provider & Base URL
        base_url = getattr(self._settings, "openai_base_url", None) or ""
        self._base_url_input.setText(base_url)
        if "groq" in base_url.lower():
            self._provider_combo.setCurrentIndex(1)
        elif "11434" in base_url or "ollama" in base_url.lower():
            self._provider_combo.setCurrentIndex(2)
        elif base_url:
            self._provider_combo.setCurrentIndex(3)
        else:
            self._provider_combo.setCurrentIndex(0)

        # API Key — try keyring first, fall back to env/settings
        try:
            import keyring
            api_key = (
                keyring.get_password(SERVICE_NAME, "openai_api_key")
                or keyring.get_password("prixy", "openai_api_key")
                or ""
            )
        except Exception:
            api_key = self._settings.openai_api_key or ""
        self._api_key_input.setText(api_key)

        # Model
        idx = self._model_combo.findText(self._settings.openai_model_chat)
        if idx >= 0:
            self._model_combo.setCurrentIndex(idx)
        elif self._settings.openai_model_chat:
            self._model_combo.setEditText(self._settings.openai_model_chat)

        # Voice
        idx = self._voice_combo.findText(self._settings.voice_name)
        if idx >= 0:
            self._voice_combo.setCurrentIndex(idx)

        # Wake word
        self._wake_word_check.setChecked(
            getattr(self._settings, "wake_word_enabled", True)
        )

        # Memory
        self._memory_check.setChecked(
            getattr(self._settings, "memory_enabled", True)
        )

        # Profile
        self._user_name_input.setText(getattr(self._settings, "user_name", "Sanju"))
        self._user_details_input.setText(getattr(self._settings, "user_details", ""))

    def _save(self) -> None:
        """Persist settings and close."""
        save_errors: list[str] = []

        api_key = self._api_key_input.text().strip()
        if api_key:
            self._settings.openai_api_key = api_key
            if not self._settings.set_secure_key("openai_api_key", api_key):
                msg = "macOS Keychain is unavailable; AI provider key could not be securely persisted."
                logger.warning(msg)
                save_errors.append(msg)

        # Update in-memory settings (takes effect until next restart for other values)
        base_url = self._base_url_input.text().strip()
        self._settings.openai_base_url = base_url if base_url else None
        self._settings.openai_model_chat = self._model_combo.currentText()
        self._settings.voice_name = self._voice_combo.currentText()
        self._settings.wake_word_enabled = self._wake_word_check.isChecked()
        self._settings.memory_enabled = self._memory_check.isChecked()
        user_name = self._user_name_input.text().strip() or "Sanju"
        user_details = self._user_details_input.text().strip()
        self._settings.user_name = user_name
        self._settings.user_details = user_details

        if self._settings.openai_base_url and "groq.com" in self._settings.openai_base_url.lower() and self._settings.stt_model == "whisper-1":
            self._settings.stt_model = "whisper-large-v3-turbo"

        # Persist non-secret preferences while preserving unrelated .env entries.
        env_file = self._settings.base_dir / ".env"
        updates = {
            "OPENAI_BASE_URL": self._settings.openai_base_url or "",
            "OPENAI_MODEL_CHAT": self._settings.openai_model_chat,
            "PRIXY_VOICE": self._settings.voice_name,
            "PRIXY_STT_MODEL": self._settings.stt_model,
            "USER_NAME": user_name,
            "USER_DETAILS": user_details,
            "PRIXY_WAKE_WORD_ENABLED": str(self._settings.wake_word_enabled).lower(),
            "PRIXY_MEMORY_ENABLED": str(self._settings.memory_enabled).lower(),
        }
        try:
            lines = env_file.read_text(encoding="utf-8").splitlines() if env_file.exists() else []
            written: set[str] = set()
            output: list[str] = []
            for line in lines:
                key = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else ""
                if key in updates:
                    output.append(f"{key}={updates[key]}")
                    written.add(key)
                else:
                    output.append(line)
            output.extend(f"{key}={value}" for key, value in updates.items() if key not in written)
            env_file.write_text("\n".join(output) + "\n", encoding="utf-8")
        except OSError as exc:
            msg = f"Could not persist settings to {env_file.name}: {exc}"
            logger.error(msg)
            save_errors.append(msg)

        if save_errors:
            error_details = "\n• " + "\n• ".join(save_errors)
            QMessageBox.warning(
                self,
                "Settings Save Warning",
                f"Your settings were applied for this session, but could not be saved to disk:\n{error_details}\n\nChanges may not persist after Prixy is restarted.",
            )

        app_core = getattr(self.parent(), "_app_core", None)
        if app_core:
            app_core.memory.set_enabled(self._settings.memory_enabled)
            if app_core.voice_pipeline:
                app_core.voice_pipeline.set_wake_word_enabled(self._settings.wake_word_enabled)
            app_core.reload_ai_clients()

        logger.info(
            f"Settings saved — provider={self._provider_combo.currentText()}, "
            f"base_url={self._settings.openai_base_url}, "
            f"model={self._settings.openai_model_chat}, "
            f"voice={self._settings.voice_name}"
        )

        self.accept()

