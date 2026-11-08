"""Unit tests for Prixy settings and configuration management."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from prixy.config.settings import Settings, _read_env_file, get_settings


class TestSettings(unittest.TestCase):
    """Test suite for configuration loading, typing, and precedence."""

    def test_default_settings(self) -> None:
        with patch("prixy.config.settings._read_env_file", return_value={}):
            settings = Settings()
            self.assertEqual(settings.openai_model_chat, "gpt-4o-mini")
            self.assertEqual(settings.openai_model_reasoning, "gpt-4o")
            self.assertEqual(settings.voice_name, "nova")
            self.assertFalse(settings.wake_word_enabled)
            self.assertTrue(settings.data_dir.exists())
            self.assertTrue(settings.logs_dir.exists())
        self.assertEqual(settings.data_dir, settings.base_dir / "data")
        self.assertEqual(settings.logs_dir, settings.base_dir / "logs")

    def test_env_file_parsing(self) -> None:
        with tempfile.NamedTemporaryFile("w+", delete=False) as tf:
            tf.write("# Comment line\n")
            tf.write("OPENAI_API_KEY=sk-test-secret-key-123456\n")
            tf.write("PRIXY_LOG_LEVEL=DEBUG\n")
            tf.write("PRIXY_DEVELOPER_MODE=true\n")
            tf.write("PRIXY_WAKE_WORD_THRESHOLD=0.85\n")
            temp_path = Path(tf.name)

        try:
            parsed = _read_env_file(temp_path)
            self.assertEqual(parsed["OPENAI_API_KEY"], "sk-test-secret-key-123456")
            self.assertEqual(parsed["PRIXY_LOG_LEVEL"], "DEBUG")
            self.assertEqual(parsed["PRIXY_DEVELOPER_MODE"], "true")
            self.assertEqual(parsed["PRIXY_WAKE_WORD_THRESHOLD"], "0.85")
        finally:
            temp_path.unlink()

    def test_environment_override(self) -> None:
        with patch.dict(os.environ, {"PRIXY_VOICE": "alloy", "PRIXY_LOG_LEVEL": "WARNING"}):
            settings = Settings()
            self.assertEqual(settings.voice_name, "alloy")
            self.assertEqual(settings.log_level, "WARNING")


if __name__ == "__main__":
    unittest.main()
