"""Structured and privacy-preserving logging for Prixy.

Provides:
- Colored console logging for development
- Rotating file logs in the user application data directory
- Automatic redaction of sensitive credentials and tokens
"""

from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

from prixy.config.settings import get_settings

# Regular expressions for scrubbing confidential data
TOKEN_REGEX = re.compile(r"(sk-[A-Za-z0-9_-]{20,})")
AUTH_HEADER_REGEX = re.compile(r"(Bearer\s+[A-Za-z0-9._-]+)", re.IGNORECASE)


class PrivacyRedactionFilter(logging.Filter):
    """Log filter that redacts API keys, bearer tokens, and secrets from log messages."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            scrubbed = TOKEN_REGEX.sub("sk-***[REDACTED]***", record.msg)
            scrubbed = AUTH_HEADER_REGEX.sub("Bearer ***[REDACTED]***", scrubbed)
            record.msg = scrubbed
        return True


class ColoredConsoleFormatter(logging.Formatter):
    """Console formatter with subtle ANSI colors for log levels."""

    COLORS = {
        logging.DEBUG: "\033[36m",     # Cyan
        logging.INFO: "\033[32m",      # Green
        logging.WARNING: "\033[33m",   # Yellow
        logging.ERROR: "\033[31m",     # Red
        logging.CRITICAL: "\033[1;31m", # Bold Red
    }
    RESET = "\033[0m"

    def format(self, record: logging.LogRecord) -> str:
        color = self.COLORS.get(record.levelno, self.RESET)
        level_name = f"{color}{record.levelname:<8}{self.RESET}"
        timestamp = self.formatTime(record, "%H:%M:%S")
        name = f"\033[90m{record.name}\033[0m"
        return f"{timestamp} | {level_name} | {name} - {record.getMessage()}"


_configured = False


def setup_logging(log_level: Optional[str] = None) -> logging.Logger:
    """Initialize root Prixy logging handlers once."""
    global _configured
    settings = get_settings()
    level_str = (log_level or settings.log_level).upper()
    level = getattr(logging, level_str, logging.INFO)

    root_logger = logging.getLogger("prixy")
    root_logger.setLevel(level)

    if not _configured:
        # Avoid duplicate handlers if called multiple times
        root_logger.handlers.clear()

        # 1. Console Handler
        console_handler = logging.StreamHandler()
        console_handler.setLevel(level)
        console_handler.setFormatter(ColoredConsoleFormatter())
        console_handler.addFilter(PrivacyRedactionFilter())
        root_logger.addHandler(console_handler)

        # 2. Rotating File Handler
        try:
            log_dir = settings.logs_dir
            log_dir.mkdir(parents=True, exist_ok=True)
            log_file = log_dir / "prixy.log"

            file_handler = RotatingFileHandler(
                filename=log_file,
                maxBytes=5 * 1024 * 1024,  # 5 MB
                backupCount=3,
                encoding="utf-8",
            )
            file_handler.setLevel(level)
            file_formatter = logging.Formatter(
                "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
            )
            file_handler.setFormatter(file_formatter)
            file_handler.addFilter(PrivacyRedactionFilter())
            root_logger.addHandler(file_handler)
        except Exception as e:
            root_logger.warning(f"Could not initialize rotating file log handler: {e}")

        root_logger.propagate = False
        _configured = True

    return root_logger


def get_logger(name: str) -> logging.Logger:
    """Retrieve a child logger under the 'prixy' namespace."""
    if not _configured:
        setup_logging()
    if name.startswith("prixy."):
        return logging.getLogger(name)
    if name == "prixy":
        return logging.getLogger("prixy")
    return logging.getLogger(f"prixy.{name}")

