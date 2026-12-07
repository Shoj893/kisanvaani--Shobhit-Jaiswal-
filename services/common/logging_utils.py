"""PII-safe logging utilities that mask farmer names and phone numbers."""
from __future__ import annotations

import logging
import re

PHONE_RE = re.compile(r"(\+91[\s-]?\d{2})\d{6}(\d{2})")
GENERIC_PHONE_RE = re.compile(r"\b(\d{2})\d{6}(\d{2})\b")


def mask_pii(text: str, known_names: list[str] | None = None) -> str:
    """Mask phone numbers and optional farmer names in log messages."""
    if not text:
        return text
    masked = PHONE_RE.sub(r"\1******\2", text)
    masked = GENERIC_PHONE_RE.sub(r"\1******\2", masked)
    if known_names:
        for name in known_names:
            if name and len(name) > 2:
                parts = name.split()
                redacted = " ".join(p[0] + "***" for p in parts if p)
                masked = re.sub(re.escape(name), redacted, masked, flags=re.IGNORECASE)
    return masked


def get_logger(name: str) -> logging.Logger:
    """Create a standard logger with consistent formatting."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
        )
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return logger
