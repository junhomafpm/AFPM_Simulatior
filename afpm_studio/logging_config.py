"""Centralised logging setup using loguru.

Two sinks:

* **stderr** (color, INFO+) for developer feedback.
* **rotating file** under platform-appropriate user data dir, DEBUG+.

A Qt status-bar adapter can be attached at runtime via :func:`attach_qt_sink`.
"""

from __future__ import annotations

import contextlib
import sys
from collections.abc import Callable
from pathlib import Path

from loguru import logger
from platformdirs import user_log_dir

_QT_SINK_ID: int | None = None


def _log_dir() -> Path:
    p = Path(user_log_dir("AFPM-Studio", "afpm-studio"))
    p.mkdir(parents=True, exist_ok=True)
    return p


def configure(level: str = "INFO") -> None:
    """Configure default sinks. Idempotent: safe to call multiple times.

    Notes
    -----
    PyInstaller's ``--windowed`` mode sets ``sys.stderr`` (and stdout)
    to ``None`` so there is no console to write to. loguru rejects a
    ``None`` sink with ``TypeError: Cannot log to objects of type
    'NoneType'``, so we skip the stderr sink in that case and rely on
    the rotating-file sink + the Qt status-bar adapter for log output.
    """
    logger.remove()
    if sys.stderr is not None:
        logger.add(
            sys.stderr,
            level=level,
            colorize=True,
            format=(
                "<green>{time:HH:mm:ss.SSS}</green> "
                "<level>{level: <8}</level> "
                "<cyan>{name}</cyan>:<cyan>{line}</cyan> - {message}"
            ),
        )
    logger.add(
        _log_dir() / "afpm-studio.log",
        level="DEBUG",
        rotation="10 MB",
        retention=10,
        encoding="utf-8",
        enqueue=True,
        backtrace=True,
        diagnose=False,
    )
    logger.debug("Logging configured. Log dir: {}", _log_dir())


def attach_qt_sink(emit_to_statusbar: Callable[[str], None], level: str = "INFO") -> None:
    """Forward INFO+ messages to a Qt status-bar callable.

    The callable receives a plain string (already formatted). Reattaching
    replaces the previous Qt sink.
    """
    global _QT_SINK_ID
    if _QT_SINK_ID is not None:
        with contextlib.suppress(ValueError):
            logger.remove(_QT_SINK_ID)
    _QT_SINK_ID = logger.add(
        lambda msg: emit_to_statusbar(msg.record["message"]),
        level=level,
        format="{message}",
    )
