"""AFPM-Studio application entrypoint.

Launches the Qt main window. Wraps argument parsing, logging configuration,
high-DPI setup, and dark-theme application.

Run with::

    python -m afpm_studio
    afpm-studio          # console-script
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from typing import TYPE_CHECKING

from loguru import logger

from . import __version__
from .logging_config import configure as configure_logging

if TYPE_CHECKING:
    from PySide6.QtWidgets import QApplication


def _build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="afpm-studio", description="AFPM-Studio GUI.")
    p.add_argument("--version", action="version", version=f"AFPM-Studio {__version__}")
    p.add_argument(
        "--log-level",
        default="INFO",
        choices=["TRACE", "DEBUG", "INFO", "SUCCESS", "WARNING", "ERROR", "CRITICAL"],
    )
    p.add_argument(
        "--preset",
        type=str,
        default=None,
        help="Optional preset JSON file to load on startup.",
    )
    p.add_argument(
        "--no-gpu",
        action="store_true",
        help="Disable GPU acceleration paths (forces NumPy / CPU fallback).",
    )
    return p


def _configure_hi_dpi() -> None:
    """Set environment flags before any Qt import for crisp 4K rendering."""
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    os.environ.setdefault("QT_AUTO_SCREEN_SCALE_FACTOR", "1")
    os.environ.setdefault("QT_SCALE_FACTOR_ROUNDING_POLICY", "PassThrough")
    # PyVista off-screen guard for headless test runs.
    if os.environ.get("AFPM_HEADLESS") == "1":
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _apply_dark_palette(app: QApplication) -> None:
    """Apply a dark Fusion palette to the QApplication."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QPalette

    app.setStyle("Fusion")
    pal = QPalette()
    bg = QColor(37, 37, 38)
    bg_alt = QColor(45, 45, 48)
    text = QColor(220, 220, 220)
    disabled = QColor(127, 127, 127)
    accent = QColor(0, 122, 204)

    pal.setColor(QPalette.ColorRole.Window, bg)
    pal.setColor(QPalette.ColorRole.WindowText, text)
    pal.setColor(QPalette.ColorRole.Base, QColor(30, 30, 30))
    pal.setColor(QPalette.ColorRole.AlternateBase, bg_alt)
    pal.setColor(QPalette.ColorRole.ToolTipBase, bg)
    pal.setColor(QPalette.ColorRole.ToolTipText, text)
    pal.setColor(QPalette.ColorRole.Text, text)
    pal.setColor(QPalette.ColorRole.Button, bg_alt)
    pal.setColor(QPalette.ColorRole.ButtonText, text)
    pal.setColor(QPalette.ColorRole.Highlight, accent)
    pal.setColor(QPalette.ColorRole.HighlightedText, Qt.GlobalColor.white)
    pal.setColor(QPalette.ColorRole.Link, accent)
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, disabled)
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, disabled)
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, disabled)
    app.setPalette(pal)


def main(argv: Sequence[str] | None = None) -> int:
    """Application entrypoint. Returns the Qt event-loop exit code."""
    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    configure_logging(level=args.log_level)
    logger.info("AFPM-Studio {} starting...", __version__)

    if args.no_gpu:
        os.environ["AFPM_DISABLE_GPU"] = "1"
        logger.info("GPU acceleration disabled by --no-gpu flag.")

    _configure_hi_dpi()

    # Import Qt only after env flags are set.
    from PySide6.QtWidgets import QApplication

    qt_app = QApplication.instance() or QApplication(sys.argv)
    qt_app.setApplicationName("AFPM-Studio")
    qt_app.setOrganizationName("afpm-studio")
    qt_app.setApplicationVersion(__version__)
    _apply_dark_palette(qt_app)

    # Defer heavy imports (pyvista, vtk) until QApplication exists.
    from .ui.main_window import MainWindow

    win = MainWindow(preset_path=args.preset)
    win.show()
    logger.success("UI ready.")

    return qt_app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
