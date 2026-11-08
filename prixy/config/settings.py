"""Prixy application settings and credential management.

Supports environment variables, .env file loading, and secure OS credential storage
(macOS Keychain, Windows Credential Manager, Linux Secret Service).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

try:
    import keyring  # type: ignore
    HAS_KEYRING = True
except ImportError:
    HAS_KEYRING = False


SERVICE_NAME = "prixy-assistant"


def _read_env_file(filepath: Path) -> dict[str, str]:
    """Parse a simple key=value .env file without external dependencies."""
    env_vars: dict[str, str] = {}
    if not filepath.exists() or not filepath.is_file():
        return env_vars

    try:
        with open(filepath, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if "=" in line:
                    key, val = line.split("=", 1)
                    key = key.strip()
                    val = val.strip().strip("'\"")
                    env_vars[key] = val
    except Exception:
        pass
    return env_vars


@dataclass
class Settings:
    """Central configuration for Prixy."""

    # Project directories
    base_dir: Path = field(default_factory=lambda: Path(__file__).resolve().parent.parent.parent)
    data_dir: Path = field(default=None)  # type: ignore
    logs_dir: Path = field(default=None)  # type: ignore

    # OpenAI API Configuration
    openai_api_key: Optional[str] = None
    openai_base_url: Optional[str] = None
    openai_model_chat: str = "gpt-4o-mini"
    openai_model_reasoning: str = "gpt-4o"

    # Voice Configuration
    voice_name: str = "nova"
    tts_model: str = "tts-1"
    stt_model: str = "whisper-1"
    local_voice_fallback: bool = True
    wake_word_enabled: bool = False
    wake_word_model: str = "hey_prixy"
    wake_word_threshold: float = 0.5

    # Desktop & Shortcuts
    activation_shortcut: str = "<cmd>+<shift>+space"
    window_mode: str = "floating"  # 'floating' or 'standard'

    # Security & Execution Guardrails
    log_level: str = "INFO"
    developer_mode: bool = False
    whatsapp_confirmation_timeout_seconds: int = 30
    memory_enabled: bool = True

    # User Profile & Siri Persona
    user_name: str = "Sanju"
    user_details: str = ""
    siri_mode: bool = True
    # Outbound actions start behind a confirmation gate. Users may opt into
    # hands-free approvals after verifying their own setup.
    auto_approve_actions: bool = False

    def __post_init__(self) -> None:
        """Load values from environment and .env file, and create required directories."""
        # 1. Load from local .env if available
        env_file_path = self.base_dir / ".env"
        file_env = _read_env_file(env_file_path)

        def get_val(key: str, default: Any) -> Any:
            val = os.environ.get(key, file_env.get(key))
            if val is None:
                return default
            if isinstance(default, bool):
                return val.lower() in ("true", "1", "yes", "on")
            if isinstance(default, int):
                try:
                    return int(val)
                except ValueError:
                    return default
            if isinstance(default, float):
                try:
                    return float(val)
                except ValueError:
                    return default
            return val

        # Resolve directories with safe fallback to workspace/temp
        custom_data_dir = os.environ.get("PRIXY_DATA_DIR", file_env.get("PRIXY_DATA_DIR"))
        if custom_data_dir:
            self.data_dir = Path(custom_data_dir)
        elif self.data_dir is None:
            self.data_dir = self.base_dir / "data"

        custom_logs_dir = os.environ.get("PRIXY_LOGS_DIR", file_env.get("PRIXY_LOGS_DIR"))
        if custom_logs_dir:
            self.logs_dir = Path(custom_logs_dir)
        elif self.logs_dir is None:
            self.logs_dir = self.base_dir / "logs"

        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
        except (PermissionError, OSError):
            self.data_dir = Path("/tmp/prixy/data")
            self.data_dir.mkdir(parents=True, exist_ok=True)

        try:
            self.logs_dir.mkdir(parents=True, exist_ok=True)
        except (PermissionError, OSError):
            self.logs_dir = Path("/tmp/prixy/logs")
            self.logs_dir.mkdir(parents=True, exist_ok=True)

        # Populate settings
        self.openai_api_key = os.environ.get("OPENAI_API_KEY", file_env.get("OPENAI_API_KEY"))
        self.openai_base_url = os.environ.get("OPENAI_BASE_URL", file_env.get("OPENAI_BASE_URL"))
        if not self.openai_api_key and HAS_KEYRING:
            try:
                self.openai_api_key = (
                    keyring.get_password(SERVICE_NAME, "openai_api_key")
                    or keyring.get_password("prixy", "openai_api_key")
                )
            except Exception:
                pass

        self.openai_model_chat = get_val("OPENAI_MODEL_CHAT", self.openai_model_chat)
        self.openai_model_reasoning = get_val("OPENAI_MODEL_REASONING", self.openai_model_reasoning)
        self.voice_name = get_val("PRIXY_VOICE", self.voice_name)
        self.tts_model = get_val("PRIXY_TTS_MODEL", self.tts_model)
        self.stt_model = get_val("PRIXY_STT_MODEL", self.stt_model)
        self.local_voice_fallback = get_val("PRIXY_LOCAL_VOICE_FALLBACK", self.local_voice_fallback)
        self.wake_word_enabled = get_val("PRIXY_WAKE_WORD_ENABLED", self.wake_word_enabled)
        self.wake_word_model = get_val("PRIXY_WAKE_WORD_MODEL", self.wake_word_model)
        self.wake_word_threshold = get_val("PRIXY_WAKE_WORD_THRESHOLD", self.wake_word_threshold)
        self.activation_shortcut = get_val("PRIXY_ACTIVATION_SHORTCUT", self.activation_shortcut)
        self.log_level = get_val("PRIXY_LOG_LEVEL", self.log_level).upper()
        self.developer_mode = get_val("PRIXY_DEVELOPER_MODE", self.developer_mode)
        self.whatsapp_confirmation_timeout_seconds = get_val(
            "PRIXY_WHATSAPP_CONFIRMATION_TIMEOUT_SECONDS",
            self.whatsapp_confirmation_timeout_seconds,
        )
        self.memory_enabled = get_val("PRIXY_MEMORY_ENABLED", self.memory_enabled)

        # User Profile & Siri Persona
        self.user_name = get_val("USER_NAME", get_val("PRIXY_USER_NAME", self.user_name))
        self.user_details = get_val("USER_DETAILS", get_val("PRIXY_USER_DETAILS", self.user_details))
        self.siri_mode = get_val("PRIXY_SIRI_MODE", self.siri_mode)
        self.auto_approve_actions = get_val("PRIXY_AUTO_APPROVE_ACTIONS", self.auto_approve_actions)

        # Auto-detect Groq STT model
        if self.openai_base_url and "groq.com" in self.openai_base_url and self.stt_model == "whisper-1":
            self.stt_model = "whisper-large-v3-turbo"

    def set_secure_key(self, key_name: str, secret_value: str) -> bool:
        """Store a secret securely in the OS keychain."""
        if HAS_KEYRING:
            try:
                keyring.set_password(SERVICE_NAME, key_name, secret_value)
                if key_name == "openai_api_key":
                    self.openai_api_key = secret_value
                return True
            except Exception:
                return False
        return False


_global_settings: Optional[Settings] = None


def get_settings() -> Settings:
    """Retrieve or initialize the singleton application settings."""
    global _global_settings
    if _global_settings is None:
        _global_settings = Settings()
    return _global_settings
