"""Unit tests for Prixy logging and privacy redaction."""

import logging
import unittest

from prixy.core.logging import PrivacyRedactionFilter, get_logger, setup_logging


class TestLogging(unittest.TestCase):
    """Test suite for logging configuration and data scrubbing."""

    def test_privacy_redaction_filter(self) -> None:
        redaction_filter = PrivacyRedactionFilter()
        record = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname=__file__,
            lineno=10,
            msg="User initialized with key sk-abcdef12345678901234567890 and Bearer eyJhbGciOiJIUzI1NiJ9",
            args=(),
            exc_info=None,
        )

        redaction_filter.filter(record)
        self.assertNotIn("sk-abcdef12345678901234567890", record.msg)
        self.assertIn("sk-***[REDACTED]***", record.msg)
        self.assertIn("Bearer ***[REDACTED]***", record.msg)

    def test_logger_retrieval(self) -> None:
        logger = get_logger("test_module")
        self.assertEqual(logger.name, "prixy.test_module")


if __name__ == "__main__":
    unittest.main()

