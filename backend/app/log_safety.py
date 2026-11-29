"""Keeps keys and user text out of logs and diagnostics.

The AI SDK and the HTTP libraries can log whole requests at DEBUG level (ANTHROPIC_LOG=debug turns
this on when the SDK is imported), and their error messages can repeat header values. Their loggers
are therefore switched off, and this application logs exception types and code locations only.
"""

import logging
import traceback
from pathlib import Path

NOISY_LOGGERS = ("anthropic", "httpx", "httpx2", "httpcore", "httpcore2")


def silence_transport_loggers() -> None:
    """Safe to call repeatedly. Child loggers stop here because propagation is switched off."""
    for name in NOISY_LOGGERS:
        logger = logging.getLogger(name)
        logger.handlers = [logging.NullHandler()]
        logger.setLevel(logging.CRITICAL + 1)
        logger.propagate = False
    # a child may have been given its own level or handler before this ran
    for name, logger in list(logging.Logger.manager.loggerDict.items()):
        if isinstance(logger, logging.Logger) and name.startswith(tuple(f"{n}." for n in NOISY_LOGGERS)):
            logger.handlers = []
            logger.setLevel(logging.NOTSET)
            logger.propagate = True


def describe_exception(exc: BaseException) -> str:
    """Type names and file:line locations. Never the message, local values or source lines."""
    parts, seen = [], set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        frames = traceback.extract_tb(current.__traceback__)[-6:]
        where = " <- ".join(f"{Path(f.filename).name}:{f.lineno} in {f.name}" for f in reversed(frames))
        parts.append(f"{type(current).__name__} ({where})" if where else type(current).__name__)
        current = current.__cause__ or current.__context__
    return "; caused by ".join(parts)
