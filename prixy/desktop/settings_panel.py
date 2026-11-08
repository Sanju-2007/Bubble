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
        QPushButton,
        QVBoxLayout,
        QWidget,
    )

    HAS_PYSIDE = True
except ImportError:  # pragma: no cover
    HAS_PYSIDE = False

    class QDialog:  # type: ignore
        pass


from prixy.config.settings import get_settings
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

        self._wake_word_check = QCheckBox("Enable \"Hey Prixy\" wake word")
        self._wake_word_check.setStyleSheet(
            f"color: {TEXT_PRIMARY}; font-size: 13px; padding: 2px 0;"
        )

        voice_form.addRow("TTS Voice:", self._voice_combo)
        voice_form.addRow("", self._wake_word_check)
        root.addWidget(voice_group)

        # ── Memory Settings ────────────────────────────────────────────────
        mem_group = QGroupBox("Memory Settings")
        mem_layout = QVBoxLayout(mem_group)

        self._memory_check = QCheckBox("Enable long-term memory (stores preferences & facts)")
        mem_layout.addWidget(self._memory_check)

        mem_note = QLabel("ℹ️  Memories are stored locally in an SQLite database. No data leaves your device.")
        mem_note.setWordWrap(True)
        mem_note.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px; margin-top: 2px;")
        mem_layout.addWidget(mem_note)
        root.addWidget(mem_group)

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
            api_key = keyring.get_password("prixy", "openai_api_key") or ""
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

    def _save(self) -> None:
        """Persist settings and close."""
        api_key = self._api_key_input.text().strip()
        if api_key:
            try:
                import keyring
                keyring.set_password("prixy", "openai_api_key", api_key)
                logger.info("OpenAI API key saved to keyring.")
            except Exception as exc:
                logger.warning(f"Keyring unavailable, key not persisted: {exc}")

        # Update in-memory settings (takes effect until next restart for other values)
        base_url = self._base_url_input.text().strip()
        self._settings.openai_base_url = base_url if base_url else None
        self._settings.openai_model_chat = self._model_combo.currentText()
        self._settings.voice_name = self._voice_combo.currentText()

        logger.info(
            f"Settings saved — provider={self._provider_combo.currentText()}, "
            f"base_url={self._settings.openai_base_url}, "
            f"model={self._settings.openai_model_chat}, "
            f"voice={self._settings.voice_name}"
        )

        self.accept()

