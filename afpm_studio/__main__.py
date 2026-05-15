"""Allow `python -m afpm_studio` to launch the GUI."""

from __future__ import annotations

from .app import main

if __name__ == "__main__":
    raise SystemExit(main())
